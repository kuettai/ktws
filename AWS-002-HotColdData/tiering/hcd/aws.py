"""Operator commands for the AWS part (run from your laptop with the `workshop` profile).

    uv run python -m hcd.aws --region <region> setup       # mock state, Aurora schema, lake seed
    uv run python -m hcd.aws --region <region> pull        # start the puller (Step Functions), wait
    uv run python -m hcd.aws --region <region> cycle       # advance the provider, then pull
    uv run python -m hcd.aws --region <region> tier-move   # run the Glue job now, wait
    uv run python -m hcd.aws --region <region> reader "SELECT tier, count(*) FROM rpt.sales_txn GROUP BY 1"
    uv run python -m hcd.aws --region <region> check       # reader views vs the expected answer

Every name comes from the stack outputs (stack HcdStack), so no account id or ARN is
written in the code. No secret value is printed: the RDS Data API reads the admin secret
itself, by ARN.
"""
import argparse
import json
import os
import sys
import time
import uuid
from datetime import date, datetime, timezone

import boto3

from .config import settings
from .lake import history_rows, to_arrow
from .local import seed_boundary
from .mockgen import Mock
from .sql import setup_statements, view_statements
from .tables import TABLES

STACK = os.environ.get("HCD_STACK", "HcdStack")


class Aws:
    def __init__(self, region: str):
        self.region = region
        self.cfg = settings()
        self.s = boto3.session.Session(region_name=region)
        st = self.s.client("cloudformation").describe_stacks(StackName=STACK)["Stacks"][0]
        self.out = {o["OutputKey"]: o["OutputValue"] for o in st.get("Outputs", [])}

    def _invoke(self, fn, payload):
        r = self.s.client("lambda").invoke(FunctionName=fn, Payload=json.dumps(payload).encode())
        body = json.loads(r["Payload"].read())
        if r.get("FunctionError"):
            raise RuntimeError(f"{fn}: {body.get('errorType')}: {body.get('errorMessage')}")
        return body

    def provider(self, payload):
        return self._invoke(self.out["ProviderFunction"], payload)

    def reader(self, sql, params=None):
        return self._invoke(self.out["ReaderFunction"], {"sql": sql, "params": params or {}})

    def sql(self, sql, params=None):
        """Writer, through the RDS Data API as the admin user (setup only)."""
        rd = self.s.client("rds-data")
        kw = dict(resourceArn=self.out["ClusterArn"], secretArn=self.out["SecretArn"],
                  database=self.out["DatabaseName"], sql=sql, formatRecordsAs="JSON")
        if params:
            kw["parameters"] = [{"name": k, "value": {"isNull": True} if v is None else
                                 {"longValue": v} if isinstance(v, int) else {"stringValue": str(v)}}
                                for k, v in params.items()]
        for _ in range(12):
            try:
                return json.loads(rd.execute_statement(**kw).get("formattedRecords") or "[]")
            except rd.exceptions.DatabaseResumingException:
                time.sleep(10)          # a stopped or paused cluster is waking up
        raise RuntimeError("database did not resume")

    def lake_catalog(self):
        from pyiceberg.catalog import load_catalog
        return load_catalog("s3tables", **{
            "type": "rest", "uri": f"https://s3tables.{self.region}.amazonaws.com/iceberg",
            "warehouse": self.out["TableBucketArn"], "rest.sigv4-enabled": "true",
            "rest.signing-name": "s3tables", "rest.signing-region": self.region})

    # ---- commands ---------------------------------------------------------
    def setup(self):
        st = self.provider({"action": "init"})["state"]
        m = Mock(self.cfg["mock"], st, self.cfg["hot_days"], self.cfg["tz"])
        boundary = seed_boundary(self.cfg, date.fromisoformat(st["anchor"]))
        arns = {t: self.out[f"LakeTable{t.replace('_', '')}"] for t in TABLES}
        for s in setup_statements(arns, aurora=True):
            self.sql(s)
        have = {r["table_name"] for r in self.sql("SELECT table_name FROM etl.watermark")}
        for t in TABLES:
            if t not in have:
                self.sql("INSERT INTO etl.watermark (table_name, last_version, hot_from) "
                         "VALUES (:t, :w, CAST(:h AS date))",
                         {"t": t, "w": m.max_history_version_before(t, boundary), "h": boundary.isoformat()})
        hf = self.sql("SELECT min(hot_from)::text AS h FROM etl.watermark")[0]["h"]
        for s in view_statements(hf):
            self.sql(s)
        print(f"aurora: schema ready, holds from {hf}")
        cat = self.lake_catalog()
        for t in TABLES:
            tbl = cat.load_table((self.out["Namespace"], t))
            if tbl.current_snapshot() is not None:
                print(f"lake {t}: already has data, skipped")
                continue
            rows = history_rows(m, t, boundary)
            tbl.append(to_arrow(t, rows))      # day-partitioned write: needs pyiceberg-core
            print(f"lake {t}: {len(rows)} history rows before {boundary}")

    def pull(self, advance=False, replay_from=None):
        sf = self.s.client("stepfunctions")
        name = f"run-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"
        arn = sf.start_execution(stateMachineArn=self.out["StateMachineArn"], name=name, input=json.dumps(
            {"advance": advance, "tables": list(TABLES), "replay_from": replay_from}))["executionArn"]
        while True:
            d = sf.describe_execution(executionArn=arn)
            if d["status"] != "RUNNING":
                out = json.loads(d.get("output") or "{}")
                print(json.dumps({"status": d["status"], "results": [
                    (r.get("load") or {}).get("result") or {"table": r.get("table"), "skipped": "locked"}
                    for r in out.get("results", [])]}, indent=1, default=str))
                return d["status"] == "SUCCEEDED"
            time.sleep(5)

    def tier_move(self):
        g = self.s.client("glue")
        job = self.out["GlueJob"]
        rid = g.start_job_run(JobName=job)["JobRunId"]
        while True:
            r = g.get_job_run(JobName=job, RunId=rid)["JobRun"]
            if r["JobRunState"] in ("SUCCEEDED", "FAILED", "STOPPED", "TIMEOUT", "ERROR"):
                break
            time.sleep(15)
        moved = self.sql("SELECT table_name, rows_read, partitions, note FROM etl.run_log "
                         "WHERE run_id = :r ORDER BY table_name", {"r": "glue:" + rid[-24:]})
        print(json.dumps({"state": r["JobRunState"], "error": r.get("ErrorMessage"),
                          "seconds": r.get("ExecutionTime"), "moved": moved}, indent=1))
        return r["JobRunState"] == "SUCCEEDED"

    def check(self):
        st = self.provider({"action": "state"})
        m = Mock(self.cfg["mock"], st, self.cfg["hot_days"], self.cfg["tz"])
        ok = True
        for t, spec in TABLES.items():
            truth = m.truth(t)
            r = self.reader(f"SELECT {spec['bdate']}::text, count(*), sum({spec['measure']} * 100)::bigint "
                            f"FROM rpt.{t} GROUP BY 1")
            got = {d: (n, int(s or 0)) for d, n, s in r["rows"]}
            bad = [d for d, v in truth.items() if got.get(d, (0, 0))[0] != v["live"]]
            print(f"{t}: {len(truth)} days, {'OK' if not bad else 'MISMATCH on ' + ', '.join(sorted(bad)[:5])}")
            ok = ok and not bad
        return ok


def print_table(r):
    cols, rows = r["columns"], [["" if v is None else str(v) for v in row] for row in r["rows"]]
    w = [max([len(c)] + [len(x[i]) for x in rows]) for i, c in enumerate(cols)]
    print(" | ".join(c.ljust(w[i]) for i, c in enumerate(cols)))
    for row in rows:
        print(" | ".join(v.ljust(w[i]) for i, v in enumerate(row)))
    print(f"({len(rows)} rows, {r['ms']} ms, instance {r['instance']}, reader={r['is_reader']})")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--region", default=os.environ.get("AWS_REGION"), help="the region you deployed to")
    ap.add_argument("command", choices=["setup", "pull", "cycle", "tier-move", "reader", "check"])
    ap.add_argument("query", nargs="?")
    a = ap.parse_args(argv)
    if not a.region:
        raise SystemExit("give --region (the region you deployed HcdStack to)")
    aws = Aws(a.region)
    ok = True
    if a.command == "setup":
        aws.setup()
    elif a.command == "pull":
        ok = aws.pull()
    elif a.command == "cycle":
        ok = aws.pull(advance=True)
    elif a.command == "tier-move":
        ok = aws.tier_move()
    elif a.command == "reader":
        print_table(aws.reader(a.query or "SELECT * FROM rpt.data_freshness"))
    elif a.command == "check":
        ok = aws.check()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()

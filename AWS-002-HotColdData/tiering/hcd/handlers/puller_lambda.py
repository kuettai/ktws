"""Puller Lambda (in the VPC, IAM database auth as etl_puller). Step Functions calls it:

  {"action": "begin", "table", "run_id", "replay_from"?}
  {"action": "load",  "table", "run_id", "job": {job_id, pages: [{key, rows}]}}
  {"action": "abort", "table", "run_id", "error"}
"""
import json
import os

import boto3

from hcd import pull
from hcd.handlers.db import connect

S3 = boto3.client("s3")
CFG = json.loads(os.environ["HCD_SETTINGS"])
CFG["margins"] = {t: int(v["margin"]) for t, v in CFG["mock"]["tables"].items()}
HOST = os.environ["DB_WRITER"]
BUCKET = os.environ["DATA_BUCKET"]


def pages(job):
    for p in job["pages"]:
        if not p["key"].startswith(f"mock/results/{job['job_id']}/"):
            raise ValueError("unexpected page key")
        yield S3.get_object(Bucket=BUCKET, Key=p["key"])["Body"]


def handler(event, _ctx):
    c = connect(HOST, "etl_puller")
    try:
        a, t, run = event["action"], event["table"], event["run_id"]
        if a == "begin":
            return pull.begin(c, t, run, CFG, event.get("replay_from"))
        if a == "load":
            c.run("SET statement_timeout = '14min'")
            return pull.load(c, t, run, event["job"], pages(event["job"]), CFG)
        if a == "abort":
            err = (event.get("error") or {}).get("Error", "error")
            out = pull.abort(c, t, run, err)
            print(json.dumps({"step": "abort", "table": t, "error": str(err)[:200]}))
            return out
        raise ValueError("unknown action")
    finally:
        c.close()

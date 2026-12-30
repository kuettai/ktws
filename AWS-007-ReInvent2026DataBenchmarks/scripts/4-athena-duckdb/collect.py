"""Bench 4: add DPU usage to DuckDB rows (Athena publishes it a few minutes after a query), price
every query, and write results.csv (per query) and summary.csv (per scale x engine x round).
Prices (us-east-1, Athena pricing page, 7 Dec 2026): engine v3 $5 per TB scanned, rounded up to
1 MB with a 10 MB minimum; DuckDB $0.35 per DPU-hour, billed per ms with a 100 ms minimum.
usage: python collect.py  (run from anywhere; needs AWS credentials)"""
import csv, math, os
from collections import defaultdict
import boto3

HERE = os.path.dirname(os.path.abspath(__file__))
ath = boto3.client("athena", region_name="us-east-1")
rows = list(csv.DictReader(open(os.path.join(HERE, "raw.csv"))))

ids = [r["query_execution_id"] for r in rows if r["engine"] == "duckdb" and r["state"] == "SUCCEEDED"]
dpu = {}
for i in range(0, len(ids), 50):
    for q in ath.batch_get_query_execution(QueryExecutionIds=ids[i:i + 50])["QueryExecutions"]:
        s = q.get("Statistics", {})
        dpu[q["QueryExecutionId"]] = (s.get("DpuConsumedInMillis"), s.get("DpuCount"))

out = []
for r in rows:
    scanned = int(r["data_scanned_bytes"] or 0)
    dpu_ms, dpu_peak = dpu.get(r["query_execution_id"], (None, None))
    if r["state"] != "SUCCEEDED":
        usd = 0.0
    elif r["engine"] == "v3":
        mb = max(10, math.ceil(scanned / 2**20))
        usd = mb / 2**20 * 5.0          # $5 per TB (2^20 MB)
    else:
        usd = None if dpu_ms is None else max(int(dpu_ms), 100) / 3.6e6 * 0.35
    out.append({**{k: r[k] for k in ("run_utc", "round", "scale_gb", "engine", "query", "state", "query_execution_id", "total_ms", "data_scanned_bytes")},
                "dpu_ms": dpu_ms if dpu_ms is not None else "", "dpu_peak": dpu_peak if dpu_peak is not None else "",
                "usd": "" if usd is None else round(usd, 6)})

with open(os.path.join(HERE, "results.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=out[0].keys()); w.writeheader(); w.writerows(out)

agg = defaultdict(lambda: {"n": 0, "ok": 0, "ms": 0, "scanned": 0, "usd": 0.0, "usd_missing": 0})
for r in out:
    a = agg[(r["scale_gb"], r["engine"], r["round"])]
    a["n"] += 1
    if r["state"] == "SUCCEEDED":
        a["ok"] += 1; a["ms"] += int(r["total_ms"]); a["scanned"] += int(r["data_scanned_bytes"] or 0)
        if r["usd"] == "": a["usd_missing"] += 1
        else: a["usd"] += float(r["usd"])
with open(os.path.join(HERE, "summary.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["scale_gb", "engine", "round", "queries", "succeeded", "total_runtime_s", "data_scanned_gb", "usd", "usd_rows_missing_dpu"])
    for (sf, eng, rnd), a in sorted(agg.items(), key=lambda x: (int(x[0][0]), x[0][2], x[0][1])):
        w.writerow([sf, eng, rnd, a["n"], a["ok"], round(a["ms"] / 1000, 1), round(a["scanned"] / 1e9, 2), round(a["usd"], 4), a["usd_missing"]])
print(open(os.path.join(HERE, "summary.csv")).read())

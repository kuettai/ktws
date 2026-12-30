"""Read-only SQL on the Aurora READER endpoint, as rpt_reader (IAM database auth).

It stands in for a BI tool on the reader. Only IAM principals allowed to invoke this
function can use it, and every statement runs in a READ ONLY transaction.
Event: {"sql": "...", "params": {...}?} -> {"columns", "rows", "ms", "instance", "is_reader"}
Logs hold the row count and the time only, never the SQL text or the results.
"""
import json
import os
import time
from datetime import date, datetime
from decimal import Decimal

from hcd.handlers.db import connect

MAX_ROWS = 5000


def _j(v):
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return str(v)
    return v


def handler(event, _ctx):
    c = connect(os.environ["DB_READER"], "rpt_reader")
    try:
        c.run("SET statement_timeout = '120s'")
        c.run("START TRANSACTION READ ONLY")
        t0 = time.time()
        rows = c.run(event["sql"], **(event.get("params") or {})) or []
        ms = round((time.time() - t0) * 1000)
        cols = [x["name"] for x in (c.columns or [])]
        inst = c.run("SELECT aurora_db_instance_identifier(), pg_is_in_recovery()")[0]
        c.run("ROLLBACK")
    finally:
        c.close()
    print(json.dumps({"rows": len(rows), "ms": ms}))
    return {"columns": cols, "rows": [[_j(v) for v in r] for r in rows[:MAX_ROWS]],
            "truncated": len(rows) > MAX_ROWS, "ms": ms, "instance": inst[0], "is_reader": inst[1]}

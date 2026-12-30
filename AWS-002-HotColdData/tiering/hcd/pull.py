"""The puller's database steps. Same code in Lambda (handlers/puller_lambda.py) and in the
local lab (local.py). `conn` is a pg8000.native.Connection.

  begin  take the run lock, read the watermark, return from_version = watermark - margin
  load   COPY the result pages into staging, MERGE, move the watermark and free the lock,
         all in ONE transaction: either everything lands or nothing does
  abort  free the lock (if it is still ours) and log the failure

Logs hold counts and ids only: no rows, no tokens.
"""
import gzip
import json
from datetime import timedelta

from .plan import local_today, pull_from
from .sql import merge_sql
from .tables import TABLES, check_table, key_cols, source_cols


def begin(conn, table: str, run_id: str, cfg: dict, replay_from: int | None = None) -> dict:
    t = check_table(table)
    got = conn.run("""UPDATE etl.watermark
                      SET locked_by = :run, locked_until = now() + make_interval(mins => :m)
                      WHERE table_name = :t AND (locked_by IS NULL OR locked_until < now())
                      RETURNING last_version""", run=run_id, t=t, m=int(cfg["lock_minutes"]))
    if not got:
        conn.run("""INSERT INTO etl.run_log (run_id, kind, table_name, started_at, finished_at, status, note)
                    VALUES (:run, 'pull', :t, now(), now(), 'skipped_locked', 'another run holds the lock')
                    ON CONFLICT DO NOTHING""", run=run_id, t=t)
        return {"acquired": False, "from_version": None}
    w = got[0][0]
    frm = int(replay_from) if replay_from is not None else pull_from(w, cfg["margins"][t])
    conn.run("""INSERT INTO etl.run_log (run_id, kind, table_name, started_at, status, from_version, watermark_before)
                VALUES (:run, 'pull', :t, now(), 'running', :f, :w)""", run=run_id, t=t, f=frm, w=w)
    return {"acquired": True, "from_version": frm, "watermark": w}


def load(conn, table: str, run_id: str, job: dict, pages, cfg: dict) -> dict:
    """pages: an iterable of binary file objects, each a gzip CSV page of the job."""
    t = check_table(table)
    spec = TABLES[t]
    keys = key_cols(t)
    cols = [c for c, _ in source_cols(t)]
    b = spec["bdate"]
    conn.run("START TRANSACTION")
    try:
        lock = conn.run("""SELECT last_version, hot_from FROM etl.watermark
                           WHERE table_name = :t AND locked_by = :run FOR UPDATE""", t=t, run=run_id)
        if not lock:
            raise RuntimeError("run lock lost (lease expired and taken by another run)")
        w_before, hot_from = lock[0]
        conn.run(f"CREATE TEMP TABLE stg ({', '.join(f'{n} {ty}' for n, ty in source_cols(t))}) ON COMMIT DROP")
        for page in pages:
            with gzip.GzipFile(fileobj=page) as f:
                conn.run(f"COPY stg ({', '.join(cols)}) FROM STDIN WITH (FORMAT csv)", stream=f)
        # A page can hold an insert and its update: keep the latest version of each key.
        order = ", ".join(keys)
        conn.run(f"CREATE TEMP TABLE src ON COMMIT DROP AS SELECT DISTINCT ON ({order}) * FROM stg "
                 f"ORDER BY {order}, version DESC")
        # Rows older than the tier boundary belong to the lake: park them in etl.<t>_late.
        conn.run(f"CREATE TEMP TABLE src_hot ON COMMIT DROP AS SELECT * FROM src WHERE {b} >= :h", h=hot_from)
        conn.run(f"CREATE TEMP TABLE src_late ON COMMIT DROP AS SELECT * FROM src WHERE {b} < :h", h=hot_from)
        rows_read, max_v, max_day = conn.run(f"SELECT count(*), max(version), max({b}) FROM stg")[0]
        today = local_today(cfg["tz"])
        upto = max(today + timedelta(days=int(cfg["future_partitions"])), max_day or today)
        made = conn.run("SELECT etl.ensure_partitions(:t, :f, :u)", t=t, f=hot_from, u=upto)[0][0]
        res = {}
        for target, source in ((f"hot.{t}", "src_hot"), (f"etl.{t}_late", "src_late")):
            res[target] = conn.run(f"""WITH m AS ({merge_sql(t, target, source)})
                SELECT count(*) FILTER (WHERE action = 'INSERT' AND NOT is_delete),
                       count(*) FILTER (WHERE action = 'UPDATE' AND NOT is_delete),
                       count(*) FILTER (WHERE is_delete), count(*) FROM m""")[0]
        ins, upd, dels, changed = res[f"hot.{t}"]
        late = res[f"etl.{t}_late"][3]
        w_after = conn.run("""UPDATE etl.watermark
                              SET last_version = GREATEST(last_version, COALESCE(:v, last_version)),
                                  last_run = now(), locked_by = NULL, locked_until = NULL
                              WHERE table_name = :t RETURNING last_version""", v=max_v, t=t)[0][0]
        out = {"table": t, "rows_read": rows_read, "inserted": ins, "updated": upd, "deleted": dels,
               "unchanged": rows_read - changed - late, "late_rows": late, "partitions_created": made,
               "watermark_before": w_before, "watermark_after": w_after}
        conn.run("""UPDATE etl.run_log SET finished_at = now(), status = 'ok', job_id = :j, rows_read = :r,
                      inserted = :i, updated = :u, deleted = :d, unchanged = :n, late_rows = :l,
                      watermark_after = :w, partitions = :p
                    WHERE run_id = :run AND table_name = :t""",
                 j=job["job_id"], r=rows_read, i=ins, u=upd, d=dels, n=out["unchanged"], l=late,
                 w=w_after, p=f"created {made}", run=run_id, t=t)
        conn.run("COMMIT")
    except Exception:
        conn.run("ROLLBACK")
        raise
    print(json.dumps({"step": "load", **out}, default=str))
    return out


def abort(conn, table: str, run_id: str, error: str = "error") -> dict:
    t = check_table(table)
    conn.run("""UPDATE etl.watermark SET locked_by = NULL, locked_until = NULL
                WHERE table_name = :t AND locked_by = :run""", t=t, run=run_id)
    conn.run("""UPDATE etl.run_log SET finished_at = now(), status = 'failed', note = :n
                WHERE run_id = :run AND table_name = :t""", n=str(error)[:200], run=run_id, t=t)
    return {"aborted": True}

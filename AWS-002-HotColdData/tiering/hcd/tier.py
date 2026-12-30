"""The nightly tier move, local version: lake.<t> is a plain PostgreSQL table.

It follows the same steps, in the same order, as the Glue job (glue/tier_move.py),
so you can watch the logic on your laptop before you run it on AWS:

  1. take the table's run lock (the same lock the puller uses: one run per table)
  2. list day partitions older than the hot window, oldest first
  3. for each: MERGE its rows into the lake (higher version wins), verify that every row
     is there, and only then, in ONE transaction: detach + drop the partition, move
     etl.watermark.hot_from to the next day, and recreate rpt.<t> with the new boundary
  4. apply etl.<t>_late (late changes to rows already in the lake) the same way, then empty it
  5. free the lock

A crash between the MERGE and the drop leaves the rows in both places, but rpt.<t> still
reads that day from Aurora only (the boundary did not move), and the re-run's MERGE changes
nothing. So no row is lost or counted twice.
"""
from datetime import date, timedelta

from .plan import partition_day, partitions_to_move
from .sql import lake_merge_sql, lake_verify_sql, view_sql
from .tables import TABLES, check_table


def take_lock(conn, t, run_id, minutes):
    got = conn.run("""UPDATE etl.watermark SET locked_by = :r, locked_until = now() + make_interval(mins => :m)
                      WHERE table_name = :t AND (locked_by IS NULL OR locked_until < now())
                      RETURNING hot_from""", r=run_id, m=int(minutes), t=t)
    return got[0][0] if got else None


def release(conn, t, run_id):
    conn.run("UPDATE etl.watermark SET locked_by = NULL, locked_until = NULL WHERE table_name = :t AND locked_by = :r",
             t=t, r=run_id)


def day_partitions(conn, t) -> list[str]:
    rows = conn.run("""SELECT c.relname FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid
                       WHERE i.inhparent = CAST(:p AS regclass) ORDER BY c.relname""", p=f"hot.{t}")
    return [r[0] for r in rows]


def merge_verify(conn, t, source_sql) -> tuple[int, int]:
    conn.run(f"CREATE TEMP TABLE src ON COMMIT DROP AS {source_sql}")
    n = conn.run("SELECT count(*) FROM src")[0][0]
    if n:
        conn.run(lake_merge_sql(t, f"lake.{t}", "src", spark=False))
    ok = conn.run(lake_verify_sql(t, f"lake.{t}", "src"))[0][0]
    return n, ok


def move_table(conn, table: str, today: date, hot_days: int, run_id: str, lock_minutes: int = 60) -> dict:
    t = check_table(table)
    hot_from = take_lock(conn, t, run_id, lock_minutes)
    if hot_from is None:
        return {"table": t, "status": "skipped_locked"}
    moved, late_n = [], 0
    try:
        for name in partitions_to_move(day_partitions(conn, t), today, hot_days):
            d = partition_day(name)
            new_from = max(hot_from, d + timedelta(days=1))
            conn.run("START TRANSACTION")
            try:
                # (the Glue job does the MERGE in Spark, outside this transaction)
                n, ok = merge_verify(conn, t, f"SELECT * FROM hot.{name}")
                if ok != n:
                    raise RuntimeError(f"{t} {d}: verify failed {ok}/{n}; partition kept")
                conn.run(f"ALTER TABLE hot.{t} DETACH PARTITION hot.{name}")
                conn.run(f"DROP TABLE hot.{name}")
                conn.run("UPDATE etl.watermark SET hot_from = :h WHERE table_name = :t", h=new_from, t=t)
                conn.run(view_sql(t, new_from))
                conn.run("""INSERT INTO etl.run_log (run_id, kind, table_name, started_at, finished_at, status,
                              rows_read, partitions, note)
                            VALUES (:r, 'tier', :t, now(), now(), 'ok', :n, :p, :note)
                            ON CONFLICT (run_id, table_name) DO UPDATE
                            SET rows_read = etl.run_log.rows_read + EXCLUDED.rows_read,
                                partitions = etl.run_log.partitions || ',' || EXCLUDED.partitions,
                                finished_at = now()""",
                         r=run_id, t=t, n=n, p=name, note=f"lake verified {ok}/{n}")
                conn.run("COMMIT")
            except Exception:
                conn.run("ROLLBACK")
                raise
            hot_from = new_from
            moved.append({"partition": name, "rows": n, "verified": ok})
        b = TABLES[t]["bdate"]
        conn.run("START TRANSACTION")
        try:
            n, ok = merge_verify(conn, t, f"SELECT * FROM etl.{t}_late WHERE {b} < DATE '{hot_from.isoformat()}'")
            if ok != n:
                raise RuntimeError(f"{t} late rows: verify failed {ok}/{n}")
            conn.run(f"DELETE FROM etl.{t}_late WHERE {b} < :h", h=hot_from)
            conn.run("COMMIT")
        except Exception:
            conn.run("ROLLBACK")
            raise
        late_n = n
        return {"table": t, "status": "ok", "moved": moved, "late_applied": late_n, "hot_from": hot_from.isoformat()}
    finally:
        release(conn, t, run_id)

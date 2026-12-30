"""Glue (Spark) job: move Aurora day partitions older than the hot window into the
S3 Tables Iceberg tables, then drop them from Aurora. SYNTHETIC data only.

The same steps as hcd/tier.py (the local version), table by table, under the same run
lock the puller uses (etl.watermark.locked_by): one run per table at a time.

  1. list hot.<t>_pYYYYMMDD partitions older than today - (hot_days - 1), oldest first
  2. for each one:
       a. read the partition (soft deletes included) over JDBC
       b. Iceberg MERGE into the lake on key + business date: only a HIGHER version
          replaces a row, so a re-run changes nothing
       c. verify: every Aurora row is in the lake with an equal or higher version
       d. only then, in ONE Aurora transaction: detach + drop the partition, move
          etl.watermark.hot_from to the next day, recreate rpt.<t>, write etl.run_log
  3. apply etl.<t>_late (late changes to rows already in the lake), then empty it

The hcd package comes in through --extra-py-files (built by scripts/build.py), so the
SQL and the date rules are the same code the unit tests check.
Aurora access: IAM database authentication as tier_mover (token signed locally).
"""
import json
import sys
import time
from datetime import date, timedelta

import boto3
from awsglue.context import GlueContext
from awsglue.utils import getResolvedOptions
from pyspark.context import SparkContext

from hcd.plan import local_today, partition_day, partitions_to_move
from hcd.sql import lake_merge_sql, lake_verify_sql, view_sql
from hcd.tables import TABLES, all_cols

args = getResolvedOptions(sys.argv, ["JOB_NAME", "DB_HOST", "DB_NAME", "DB_USER", "NAMESPACE",
                                     "HOT_DAYS", "TZ_OFFSET", "LOCK_MINUTES"])
RUN = "glue:" + args["JOB_RUN_ID"][-24:]      # JOB_RUN_ID is always added by Glue
NS = args["NAMESPACE"]
sc = SparkContext.getOrCreate()
spark = GlueContext(sc).spark_session
jvm = sc._jvm
REGION = boto3.session.Session().region_name
URL = f"jdbc:postgresql://{args['DB_HOST']}:5432/{args['DB_NAME']}?sslmode=require"


def log(**kw):
    print(json.dumps({"run": RUN, **kw}, default=str))


def token():
    return boto3.client("rds", region_name=REGION).generate_db_auth_token(
        DBHostname=args["DB_HOST"], Port=5432, DBUsername=args["DB_USER"], Region=REGION)


def connect():
    jvm.java.lang.Class.forName("org.postgresql.Driver")
    p = jvm.java.util.Properties()
    p.setProperty("user", args["DB_USER"])
    p.setProperty("password", token())
    conn = jvm.java.sql.DriverManager.getConnection(URL, p)
    conn.setAutoCommit(True)
    return conn


def query(conn, sql, params=()):
    st = conn.prepareStatement(sql)
    for i, v in enumerate(params, 1):
        st.setObject(i, v)
    out = []
    if st.execute():
        rs = st.getResultSet()
        n = rs.getMetaData().getColumnCount()
        while rs.next():
            out.append([rs.getString(i + 1) for i in range(n)])
    st.close()
    return out


def read_aurora(sql_table):
    return (spark.read.format("jdbc").option("url", URL).option("driver", "org.postgresql.Driver")
            .option("dbtable", sql_table).option("user", args["DB_USER"]).option("password", token())
            .option("fetchsize", "20000").load())


def merge_and_verify(t, df):
    """MERGE df into the lake table, then count the rows that landed. Returns (rows, verified)."""
    df = df.select(*[c for c, _ in all_cols(t)]).cache()
    n = df.count()
    if n == 0:
        return 0, 0
    df.createOrReplaceTempView("src")
    lake = f"lake.{NS}.{t}"
    spark.sql(lake_merge_sql(t, lake, "src", spark=True))
    ok = spark.sql(lake_verify_sql(t, lake, "src")).first()[0]
    df.unpersist()
    return n, ok


def take_lock(conn, t):
    for _ in range(15):
        got = query(conn, """UPDATE etl.watermark SET locked_by = ?, locked_until = now() + make_interval(mins => ?)
                             WHERE table_name = ? AND (locked_by IS NULL OR locked_until < now())
                             RETURNING hot_from""", (RUN, int(args["LOCK_MINUTES"]), t))
        if got:
            return date.fromisoformat(got[0][0])
        time.sleep(20)          # a puller run holds it; they are short
    return None


def release(conn, t):
    query(conn, "UPDATE etl.watermark SET locked_by = NULL, locked_until = NULL WHERE table_name = ? AND locked_by = ?",
          (t, RUN))


def move_table(conn, t, today, hot_days):
    hot_from = take_lock(conn, t)
    if hot_from is None:
        log(table=t, status="skipped_locked")
        return {"table": t, "status": "skipped_locked"}
    moved, late_n = [], 0
    try:
        parts = [r[0] for r in query(conn, """SELECT c.relname FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid
                                              WHERE i.inhparent = ?::regclass ORDER BY c.relname""", (f"hot.{t}",))]
        for name in partitions_to_move(parts, today, hot_days):
            d = partition_day(name)
            n, ok = merge_and_verify(t, read_aurora(f"hot.{name}"))
            if ok != n:
                raise RuntimeError(f"{t} {d}: verify failed {ok}/{n}; partition kept")
            new_from = max(hot_from, d + timedelta(days=1))
            conn.setAutoCommit(False)
            try:
                if not query(conn, "SELECT 1 FROM etl.watermark WHERE table_name = ? AND locked_by = ? FOR UPDATE",
                             (t, RUN)):
                    raise RuntimeError("run lock lost")
                query(conn, f"ALTER TABLE hot.{t} DETACH PARTITION hot.{name}")
                query(conn, f"DROP TABLE hot.{name}")
                query(conn, "UPDATE etl.watermark SET hot_from = ?::date WHERE table_name = ?", (new_from.isoformat(), t))
                query(conn, view_sql(t, new_from))
                query(conn, """INSERT INTO etl.run_log (run_id, kind, table_name, started_at, finished_at, status,
                                 rows_read, partitions, note)
                               VALUES (?, 'tier', ?, now(), now(), 'ok', ?, ?, ?)
                               ON CONFLICT (run_id, table_name) DO UPDATE
                               SET rows_read = etl.run_log.rows_read + EXCLUDED.rows_read,
                                   partitions = etl.run_log.partitions || ',' || EXCLUDED.partitions,
                                   finished_at = now()""",
                      (RUN, t, n, name, f"lake verified {ok}/{n}"))
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.setAutoCommit(True)
            hot_from = new_from
            moved.append({"partition": name, "rows": n, "verified": ok})
            log(table=t, moved=name, rows=n, verified=ok, hot_from=new_from)
        b = TABLES[t]["bdate"]
        late = read_aurora(f"(SELECT * FROM etl.{t}_late WHERE {b} < DATE '{hot_from.isoformat()}') q")
        n, ok = merge_and_verify(t, late)
        if n:
            if ok != n:
                raise RuntimeError(f"{t} late rows: verify failed {ok}/{n}")
            query(conn, f"DELETE FROM etl.{t}_late WHERE {b} < ?::date", (hot_from.isoformat(),))
            late_n = n
            log(table=t, late_applied=n)
        return {"table": t, "status": "ok", "moved": moved, "late_applied": late_n, "hot_from": hot_from}
    finally:
        release(conn, t)


today = local_today(args["TZ_OFFSET"])
log(step="start", today=today)
conn = connect()
results = []
try:
    for t in TABLES:
        results.append(move_table(conn, t, today, int(args["HOT_DAYS"])))
finally:
    conn.close()
log(step="done", results=results)
if any(r["status"] != "ok" for r in results):
    raise SystemExit("some tables were skipped (locked); re-run later")

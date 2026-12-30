"""Count rows of an S3 Tables (Iceberg) table from local DuckDB through the S3 Tables Iceberg REST
endpoint, polling until a target count is reached.
usage: iceberg_count.py <table_bucket_arn> <namespace> <table> [target_rows] [timeout_s] [where]
Prints one CSV line per poll: elapsed_s,count,query_ms   and exits 0 when count >= target."""
import sys, time
import duckdb

arn, ns, tbl = sys.argv[1], sys.argv[2], sys.argv[3]
target = int(sys.argv[4]) if len(sys.argv) > 4 else 0
timeout = float(sys.argv[5]) if len(sys.argv) > 5 else 0
where = sys.argv[6] if len(sys.argv) > 6 else ""
region = arn.split(":")[3]


def count():
    con = duckdb.connect()  # new connection every poll: no cached snapshot
    for s in ("INSTALL aws", "INSTALL httpfs", "INSTALL iceberg", "LOAD aws", "LOAD httpfs", "LOAD iceberg",
              f"CREATE SECRET (TYPE s3, PROVIDER credential_chain, REGION '{region}')",
              f"ATTACH '{arn}' AS lake (TYPE iceberg, ENDPOINT_TYPE s3_tables)"):
        con.execute(s)
    q0 = time.time()
    try:
        n = con.execute(f'SELECT count(*) FROM lake."{ns}"."{tbl}" {where}').fetchone()[0]
    except Exception as e:  # table has no snapshot yet
        print(f"# {type(e).__name__}: {str(e)[:160]}", file=sys.stderr)
        n = 0
    ms = (time.time() - q0) * 1000
    con.close()
    return n, ms


t0 = time.time()
while True:
    n, ms = count()
    el = time.time() - t0
    print(f"{el:.1f},{n},{ms:.0f}", flush=True)
    if n >= target or (timeout and el > timeout):
        sys.exit(0 if n >= target else 2)
    time.sleep(5)

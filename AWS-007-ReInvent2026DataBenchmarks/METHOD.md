# Method: how we measured, and how to rerun

The idea: for each launch, build the old path and the new path side by side, in the same Region,
with the same data. Time the same thing on both. Price it at list price.
Back to the overview: [README.md](README.md). Numbers: [RESULTS.md](RESULTS.md).

## Before you start

- A **sandbox account**. The scripts create real, billable resources (about US$2.70 for one full run, see [README.md](README.md#cost-and-safety)).
- **us-east-1.** Every command names `--region us-east-1`. Athena powered by DuckDB is in preview in five Regions only, and the public TPC-H files are in us-east-1.
- AWS CLI v2, recent enough to know `s3tables put-rows`, `s3files` and `bedrock-agentcore-control`.
- Python 3 and Bash 4 or newer. The scripts make a venv with `duckdb` and `boto3` under `scripts/.work/` (set `WORK` to put it elsewhere).
- Table buckets **integrated with AWS analytics services** in us-east-1 (the S3 console does this once per Region). Firehose writes through the Glue `s3tablescatalog`.
- The default VPC, with subnets in us-east-1a and us-east-1b.

### Bucket names

[scripts/common.sh](scripts/common.sh) looks up your account ID with `sts get-caller-identity` and
builds the bucket names from it. Set any of these first to choose your own:

| Variable | Default | Used by |
|---|---|---|
| `STAGE_BUCKET` | `reinvent-recap-bench-<account>-use1` | all: Athena results, TPC-H Parquet, code zips, Aurora exports, Firehose errors |
| `FILES_BUCKET` | `rrb-b2-files-<account>` | bench 2: the bucket behind S3 Files |
| `B1_TABLE_BUCKET` | `rrb-b1-events` | bench 1 |
| `B3_TABLE_BUCKET` | `rrb-b3-aurora-target` | bench 3 |

```bash
export STAGE_BUCKET=my-bench-stage-use1 FILES_BUCKET=my-bench-files-use1
```

Every resource gets the tags `Project=reinvent-recap-bench` and `Bench=<n>`.

## Shared helper: is it queryable yet?

[scripts/lib/iceberg_count.py](scripts/lib/iceberg_count.py) counts rows in an S3 Tables Iceberg
table from **local DuckDB** through the S3 Tables Iceberg REST endpoint
([DuckDB Iceberg catalogs](https://duckdb.org/docs/2.0/core_extensions/iceberg/catalogs.html)).
It opens a new connection on every poll, so no snapshot is cached, and polls every ~5 s until a
target count is reached. Benchmarks 1 and 3 use it.

## Bench 1: `PutRows` vs Firehose

| | Old path | New path |
|---|---|---|
| Route | Producer, Firehose `PutRecordBatch` (500 rows a call), Firehose "Apache Iceberg Tables" destination | Producer, `PutRows` (100,000 rows a call) |
| Buffering | 0 s / 128 MB (Firehose's fastest) | none to set |
| You set up | Firehose stream, Firehose IAM role (Glue + S3 Tables + error bucket), error prefix | IAM permission on the table |

1. One producer Lambda ([scripts/1-putrows/producer/handler.py](scripts/1-putrows/producer/handler.py), Python 3.13, 3008 MB) sends to both paths, so the client network is the same. It makes 1,000,000 synthetic store sales rows (8 columns, NDJSON, ~186 bytes a row) with a fixed seed, **before** the clock starts.
2. The clock starts at the first send call. It stops when DuckDB counts all new rows.
3. Cost = bytes sent x list ingest price ($0.01 per GB for `PutRows`, $0.075 per GB for Firehose to Iceberg).

```bash
cd scripts/1-putrows
./setup.sh                 # table bucket, 2 tables, Firehose stream, producer Lambda; re-runnable
./run.sh 1000000 101       # rows, seed; adds 2 lines (one per path) to results.csv
```

The producer bundles a current `boto3`: the copy in the Lambda runtime may predate `PutRows`.

## Bench 2: S3 Files from inside vs outside a VPC

| | Old path (VPC) | New path (no VPC) |
|---|---|---|
| Compute | Lambda in the default VPC (2 subnets), Python 3.13, 2048 MB | AgentCore Runtime, `networkMode: PUBLIC`, `PYTHON_3_13` code zip, platform version V2 |
| Network to S3 Files | a mount target per AZ, NFS 2049 | S3 Files Endpoint, HTTPS 443 |
| You create | 2 security groups + NFS rule, 2 mount targets, S3 gateway endpoint, function VPC config | IAM role with `s3files:CreateMountSession` and each client action under both `s3files:` and `s3files-endpoint:` |
| Code | [lambda_handler.py](scripts/2-s3files/code/lambda_handler.py) + [fsbench.py](scripts/2-s3files/code/fsbench.py) | [main.py](scripts/2-s3files/code/main.py) + the same `fsbench.py` |

1. **Setup time.** `setup.sh` times every step and writes `setup_steps.csv`.
2. **Test data.** The first old-path run writes one 1 GiB file and 1,000 files of 64 KiB through the mount, then waits 90 s.
3. **Cold call.** Lambda: change an environment variable to force a new execution environment, then time the first invoke from the client. AgentCore: a new session ID means a new microVM.
4. **Reads**, on the same warm environment right after: the 1 GiB file in 1 MiB reads (MiB/s), then all 1,000 small files (files/s).

```bash
cd scripts/2-s3files
./setup.sh old     # bucket, file system, access point, VPC pieces, Lambda
./run.sh old 3     # 3 x (cold call + warm read); the first run also writes the test data
./setup.sh new     # builds and uploads the agent zip, IAM role, AgentCore Runtime
./run.sh new 3
./run.sh old 3     # run the old path again right after, so both read the same synced data
```

Two things broke on the way. Both are handled in the script:

- `create-agent-runtime` with an S3 Files mount in `PUBLIC` mode needs `--platform-version V2`.
- The VPC Lambda needs an S3 gateway endpoint, because direct S3 reads (on at 512 MB memory or more) stream from S3. Without one, the mount times out.

## Bench 3: Aurora PostgreSQL to S3 Tables vs export

| | Old path | New path |
|---|---|---|
| Route | `start-export-task` on the cluster, Parquet in S3, DuckDB `read_parquet` | Aurora to S3 Tables integration, Iceberg table `bench_benchdb.public_orders`, DuckDB through the S3 Tables REST endpoint |
| You set up | KMS key, IAM role for `export.rds.amazonaws.com`, S3 prefix | cluster parameter group (logical replication on), table bucket + resource policy, the integration |
| Per refresh | one export task | nothing |

1. Aurora PostgreSQL 18.6 Serverless v2 (0.5-4 ACU), database `benchdb`, table `public.orders` with a primary key and 100,000 synthetic rows. Synthetic emails use `example.com`.
2. No public access and no inbound rule: the scripts use the RDS Data API.
3. The integration's data rules replicate `benchdb.public.*` and drop `customer_email`.
4. **Lag** = from the `INSERT` of 1,000 marker rows until DuckDB counts all 1,000 (`WHERE order_id >= <first id>`).

```bash
cd scripts/3-aurora-s3tables
./setup.sh              # ~10 min cluster + ~9 min integration initial sync
./run.sh 3 2 1000       # 3 integration probes, 2 export probes, 1,000 rows each
```

`run.sh` starts the cluster if it is stopped, and stops it at the end. Storage is still billed,
and AWS starts a stopped cluster again after 7 days.

## Bench 4: Athena engine v3 vs Athena powered by DuckDB

| | Old path | New path |
|---|---|---|
| Workgroup | `rrb-b4-v3`, Athena engine version 3 | `rrb-b4-duckdb`, engine `DuckDB` (preview), default DPU range |
| Billing | $5 per TB scanned (1 MB rounding, 10 MB minimum per query) | $0.35 per DPU-hour, per ms, 100 ms minimum |

1. `setup.sh` converts the public TPC-H text files (scale 10 and 100) to Parquet (ZSTD) with Athena CTAS, into Glue databases `rrb_tpch_sf10` and `rrb_tpch_sf100`.
2. [tpch_queries.sql](scripts/4-athena-duckdb/tpch_queries.sql) holds Q1-Q22 with the spec's validation parameters, in SQL both engines accept (a CTE instead of the Q15 view, `substr()`).
3. Same tables, same files, one query at a time, 2 rounds.
4. [collect.py](scripts/4-athena-duckdb/collect.py) reads `DpuConsumedInMillis` (Athena publishes it a few minutes after a query ends) and prices every query.

```bash
cd scripts/4-athena-duckdb
./setup.sh              # workgroups + Parquet conversion (~4 min, ~$1 of v3 scans)
./run.sh 2 "10 100"     # rounds, scales -> raw.csv
sleep 300
../.work/venv/bin/python collect.py   # writes results.csv and summary.csv
```

`StartQueryExecution` on the DuckDB engine can return success for invalid SQL, so `run.sh` reads
every query's final state.

## Cleanup

See [CLEANUP.md](CLEANUP.md).

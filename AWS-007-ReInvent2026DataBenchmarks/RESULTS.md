# Results

Measured on 7 December 2026, 09:03-12:52 UTC, in **us-east-1** for everything. All data is
synthetic, or the public TPC-H data set. Every resource was tagged `Project=reinvent-recap-bench`
and `Bench=<n>`. Raw numbers: [results/](results/1-putrows.csv). How we measured:
[METHOD.md](METHOD.md). Back to the overview: [README.md](README.md).

Why one Region: Athena powered by DuckDB is in preview in five Regions only (us-east-1 is one), and
the public TPC-H files (`s3://redshift-downloads/TPC-H/2.18/`) are in us-east-1.

## Summary

| # | Measure | Before (old path) | After (new path) |
|---|---|---|---|
| 1 | Time from first send to all 1M rows queryable (median of 3) | 49.0 s (Firehose to Iceberg, 0 s buffer) | 34.5 s (`PutRows`) |
| 1 | Ingest price per million rows (~186 MB) | $0.0139 | $0.0019 |
| 2 | Path-specific setup: steps / time | 4 steps / 522 s | 2 steps / 230 s |
| 2 | Network part of that setup | 295 s, 5 resources | 19 s, 1 IAM role |
| 2 | Cold first call / warm 1 GiB read / small files (median of 3) | 3.8 s / 49.0 MiB/s / 147 files/s | 7.3 s / 389 MiB/s / 143 files/s |
| 3 | Lag: Aurora insert to visible in local DuckDB (1,000 rows) | 829-866 s (export to S3, 2 runs) | 95-224 s, median 216 s (integration, 3 runs) |
| 3 | Moving parts | 5 (KMS key, IAM role, S3 prefix, an export task per refresh, a scheduler), plus a Parquet-to-Iceberg step | 3, set up once (parameter group, table bucket + policy, integration); 0 per refresh |
| 4 | TPC-H 22 queries, 10 GB, round 2: runtime / $ | 67.2 s / $0.0451 (engine v3) | 45.9 s / $0.0021 (DuckDB) |
| 4 | TPC-H 22 queries, 100 GB, round 2: runtime / $ | 119.5 s / $0.4756 (engine v3) | 123.6 s / $0.1636 (DuckDB) |

## 1. S3 Tables `PutRows` vs Firehose to Iceberg

![Data flow, test 1. Before: 1, a Lambda producer sends 1M rows to Firehose in 2,000 calls of 500 rows (send 16.7 s); 2, Firehose with a 0 s buffer writes them through the Glue s3tablescatalog into an Iceberg table in a table bucket; 3, local DuckDB counts all rows, queryable after 49.0 s, $0.0139 per million rows. After: 1, the Lambda sends 10 PutRows calls of 100,000 rows (send 1.5 s); 2, S3 Tables writes Parquet into the Iceberg table; 3, DuckDB counts all rows, queryable after 34.5 s, $0.0019 per million rows](img/flow-1-putrows.svg)

*The path one row takes, old and new: `PutRows` removes the stream in the middle.*

**Setup.** One table bucket, two identical Iceberg tables (8 columns, including a decimal and a
`timestamptz`). One producer Lambda in us-east-1 (3008 MB) sends the same rows to both paths. Rows
are made before the clock starts. Old path: Firehose Direct PUT, "Apache Iceberg Tables"
destination, buffer 0 s / 128 MB (Firehose's fastest), `PutRecordBatch` of 500 rows, 16 threads.
New path: `PutRows`, 100,000 rows per call, 10 threads.

| Run (1M rows) | Firehose send | Firehose queryable | `PutRows` send | `PutRows` queryable |
|---|---|---|---|---|
| 1 | 16.65 s | 49.0 s | 1.50 s | 34.6 s |
| 2 | 16.94 s | 49.9 s | 1.71 s | 34.5 s |
| 3 | 16.17 s | 48.0 s | 1.48 s | 33.9 s |

![Bar chart: 1M rows queryable after 49.0 s with Firehose vs 34.5 s with PutRows; ingest price per million rows $0.0139 vs $0.0019](img/putrows-vs-firehose.svg)

*`PutRows` made the rows queryable 30% sooner, at 7.5x lower ingest price.*

- **Before:** 49.0 s to queryable, 2,000 API calls, $0.0139 per million rows.
- **After:** 34.5 s to queryable, 10 API calls, $0.0019 per million rows (7.5x lower at list price).
- **Queryable** = from the first send call until local DuckDB 2.0.1 (`iceberg` extension, S3 Tables Iceberg REST endpoint, a new connection each poll) counts all new rows. It polls every ~5 s, and each count takes ~2 s, so each time is within ±7 s.
- **Counts check:** at the end the Firehose table held 3,001,000 rows and the `PutRows` table 3,001,002 (2 were hand test rows). Distinct `event_id` and `sum(amount)` agree, so these runs had no duplicates.
- **Cost basis:** list ingest price only (Price List API, 7 December 2026). `PutRows` $0.01 per GB uncompressed. Firehose to Iceberg $0.075 per GB (usage type `IcebergTablesBilledBytes`, "Event-by-Event", first tier; Iceberg destinations have no 5 KB rounding). Storage and compaction are the same for both and left out.
- **Price caveat:** if your bill shows the $0.045 per GB "Batch" tier for the stream, Firehose is $0.0084 per million rows, and `PutRows` is 4.5x cheaper, not 7.5x.
- **Caveats:** Firehose with a normal buffer (for example 60-300 s) is slower than measured here. `PutRows` is at-least-once and append-only ([PutRows](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-tables-putrows.html)). These 3 runs had no retries.

## 2. S3 Files: mount inside a VPC vs from outside a VPC

![Data flow, test 2. Before: 1, an invoke reaches a Lambda in a VPC, cold call 3.8 s; 2, it reads over NFS 2049 through mount targets in 2 AZs, 1 GiB at 49.0 MiB/s; 3, the S3 Files file system is synced with a versioned S3 bucket; setup 4 steps, 522 s, 5 network resources. After: 1, an invoke reaches an AgentCore Runtime in PUBLIC mode, cold call 7.3 s; 2, it reads over HTTPS 443 with an IAM role through S3 Files Endpoints, 1 GiB at 389 MiB/s; 3, the same file system and bucket; setup 2 steps, 230 s, 0 network resources](img/flow-2-s3files.svg)

*The path one read takes: mount targets in a VPC, or S3 Files Endpoints with an IAM role.*

**Setup.** One S3 Files file system over a versioned bucket, one access point (`/agent`).
Old path: Lambda (Python 3.13, 2048 MB) in the default VPC, 2 subnets, mount targets in 2 AZs, NFS
security groups. New path: AgentCore Runtime with `networkMode: PUBLIC`, the access point mounted
at `/mnt/data` through S3 Files Endpoints.

| Old path step | Seconds |
|---|---|
| Create file system (shared by both paths) | 10.7 |
| Create access point (shared) | 3.7 |
| 2 security groups + NFS 2049 rule | 12.0 |
| 2 mount targets, create to available | 277.7 |
| S3 gateway endpoint | 5.4 |
| Lambda with VPC and file system config, create to Active | 227.2 |

| New path step | Seconds |
|---|---|
| IAM role with `s3files:CreateMountSession` and the client actions under `s3files:` and `s3files-endpoint:` | 19.4 |
| AgentCore Runtime (`networkMode: PUBLIC`, `platformVersion: V2`, access point at `/mnt/data`), create to READY | 210.6 |

![Stacked bars: in a VPC 522 s of setup, mostly 2 mount targets 277.7 s and the VPC Lambda 227.2 s; outside a VPC 230 s, IAM role 19.4 s and AgentCore Runtime 210.6 s](img/s3files-setup.svg)

*Path-specific setup: 522 s in a VPC vs 230 s outside it; the network part drops from 295 s to 19 s.*

Back-to-back runs, 12:48-12:52 UTC, both paths reading the same synced data:

| Run | Old: cold call | Old: 1 GiB read | Old: small files | New: cold call | New: 1 GiB read | New: small files |
|---|---|---|---|---|---|---|
| 1 | 4,344 ms | 49.0 MiB/s | 146.7 files/s | 17,911 ms | 224.1 MiB/s | 147.3 files/s |
| 2 | 3,082 ms | 49.6 MiB/s | 156.1 files/s | 6,215 ms | 389.3 MiB/s | 143.4 files/s |
| 3 | 3,799 ms | 48.8 MiB/s | 126.7 files/s | 7,312 ms | 401.5 MiB/s | 141.6 files/s |

![Bar chart, medians of 3: 1 GiB read 49.0 MiB/s in a VPC vs 389 MiB/s outside; small files 147 vs 143 files/s; cold first call 3.8 s vs 7.3 s](img/s3files-read.svg)

*Outside a VPC: big reads up to 8x faster in our test, small files the same, cold call slower.*

An earlier old-path run (09:39-09:41 UTC) read 90 s after the test data was written, before
S3 Files had synced it:

| Old path run, morning | Cold call | Lambda Init Duration | 1 GiB read | 1,000 x 64 KiB read |
|---|---|---|---|---|
| 1 | 2,491 ms | 94 ms | 40.4 MiB/s | 172.5 files/s |
| 2 | 2,593 ms | 67 ms | 42.8 MiB/s | 174.0 files/s |
| 3 | 2,074 ms | 82 ms | 42.3 MiB/s | 155.0 files/s |

- **Before:** 4 path-specific steps, 522 s, 5 network resources (2 security groups + rule, 2 mount targets, gateway endpoint). Cold call 3.8 s, 1 GiB read 49.0 MiB/s, 147 files/s (medians).
- **After:** 2 steps, 230 s, no network resources. Cold call 7.3 s, 1 GiB read 389 MiB/s, 143 files/s (medians). Big-file reads were **up to 8x faster in our test**.
- **Finding:** `create-agent-runtime` with S3 Files in `PUBLIC` mode failed with `ValidationException` unless `--platform-version V2` was set. With V2 it worked the first time.
- **Finding:** with the default `DirectS3Read=AUTO` (on at 512 MB memory or more), the VPC Lambda failed every invoke with `S3FilesMountTimeoutException` until the VPC had an S3 gateway endpoint. `DirectS3Read=DISABLED` mounted without one. The gateway endpoint counts as an old-path step.
- **Caveat, machine size:** the compute is not the same size. The Lambda has 2048 MB; the AgentCore Runtime uses V2's default size. Part of the 8x read gap may come from that, not from the network path. The doc says endpoints have "slightly higher" latency than mount targets ([S3 Files networking](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-networking.html)).
- **Caveat, cold start:** the new cold call includes starting a new agent session; the first one took 17.9 s. These are what this setup got, not service limits.

## 3. Aurora PostgreSQL to S3 Tables integration (preview) vs export

![Data flow, test 3. Before: 1, an export task is started from Aurora PostgreSQL for every refresh and waits about 11 minutes in a queue; 2, it writes Parquet files to an S3 prefix with a KMS key; 3, local DuckDB reads them with read_parquet and sees 1,000 new rows after 829-866 s. After: 1, the S3 Tables integration replicates public.*; 2, it drops customer_email and writes an Iceberg table in a table bucket; 3, DuckDB reads it over Iceberg REST and sees the rows after 95-224 s, median 216 s](img/flow-3-aurora.svg)

*The path one inserted row takes: a new export every refresh, or one integration set up once.*

**Setup.** Aurora PostgreSQL 18.6 Serverless v2 (0.5-4 ACU), table `benchdb.public.orders`,
100,000 synthetic seed rows, reached only through the RDS Data API. The integration's data rules
replicate `benchdb.public.*` and drop the `customer_email` column. Integration create to `active`
(initial sync of 100,000 rows): 519 s.

| Probe (insert 1,000 rows) | Path | Lag to visible in DuckDB |
|---|---|---|
| 1 | integration | 95.4 s |
| 2 | integration | 223.8 s |
| 3 | integration | 215.8 s |
| 4 | export to S3 | 866.4 s (task queued ~11 min, ran 3 min) |
| 5 | export to S3 | 829.3 s |

![Bar chart: integration probes 95.4, 223.8 and 215.8 s; export probes 866.4 and 829.3 s, from Aurora insert to visible in DuckDB](img/aurora-lag.svg)

*The integration showed new rows in 95-224 s; an export took 829-866 s.*

- **Before:** 829-866 s per refresh, and each refresh is a new export task you must start. The result is Parquet files, not an Iceberg table.
- **After:** 95-224 s (median 216 s), with nothing to run per refresh. The result is an Iceberg table.
- **Lag** = from the `INSERT` call until local DuckDB counts all 1,000 marker rows (S3 Tables Iceberg REST for the integration; `read_parquet` on the export folder for the old path). Polling adds up to ±7.5 s.
- **Caveats:** preview service. Only 3 probes, and they vary from 95 to 224 s. DMS and Glue JDBC jobs were not built: the old path is export only. Export time is mostly queueing in `STARTING`, so it does not shrink with smaller tables ([Aurora + S3 Tables](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/s3tables-integration.html)).

## 4. Athena engine v3 vs Athena powered by DuckDB (preview)

![Data flow, test 4. Both paths: 1, run.sh sends TPC-H Q1-Q22 one at a time, 2 rounds, to an Athena workgroup; 2, the workgroup looks up the same Glue tables; 3, it scans the same ZSTD Parquet files in S3. Engine v3 scans 9.90 / 104.58 GB at $5 per TB: 10 GB 67.2 s, $0.0451; 100 GB 119.5 s, $0.4756. DuckDB scans 9.86 / 85.71 GB at $0.35 per DPU-hour: 10 GB 45.9 s, $0.0021; 100 GB 123.6 s, $0.1636](img/flow-4-athena.svg)

*The path one query takes: only the engine and its price model change.*

**Setup.** TPC-H at scale 10 (10 GB) and scale 100 (100 GB) from
`s3://redshift-downloads/TPC-H/2.18/`, converted to Parquet (ZSTD): 2.4 GB and 24.8 GB. The same
Glue tables for both engines. Q1-Q22, one at a time, 2 rounds.

| Scale | Round | v3 runtime | DuckDB runtime | v3 scanned | DuckDB scanned | v3 $ | DuckDB $ |
|---|---|---|---|---|---|---|---|
| 10 GB | 1 | 63.5 s | 46.2 s | 9.90 GB | 9.86 GB | 0.0451 | 0.0021 |
| 10 GB | 2 | 67.2 s | 45.9 s | 9.90 GB | 9.86 GB | 0.0451 | 0.0021 |
| 100 GB | 1 | 108.5 s | 124.4 s | 104.58 GB | 89.35 GB | 0.4756 | 0.1103 |
| 100 GB | 2 | 119.5 s | 123.6 s | 104.58 GB | 85.71 GB | 0.4756 | 0.1636 |

![Bar chart, round 2: runtime 10 GB v3 67.2 s vs DuckDB 45.9 s, 100 GB 119.5 s vs 123.6 s; cost 10 GB $0.0451 vs $0.0021, 100 GB $0.4756 vs $0.1636](img/athena-v3-vs-duckdb.svg)

*DuckDB was cheaper at both sizes, but faster only at 10 GB.*

- **10 GB:** DuckDB 46 s / $0.002 vs v3 67 s / $0.045. DuckDB was faster on 17-19 of the 22 queries (median 1.36x faster).
- **100 GB:** DuckDB 124 s / $0.11-0.16 vs v3 109-120 s / $0.48. **Not faster**: DuckDB was faster on only 8-9 of 22 queries (median 0.82-0.96x). It cost about a third as much (2.9-4.3x cheaper).
- **Runtime** = `TotalExecutionTimeInMillis` summed. **Scanned** = `DataScannedInBytes`. **$** = v3 at $5 per TB scanned (1 MB rounding, 10 MB minimum), DuckDB at `DpuConsumedInMillis` x $0.35 per DPU-hour.
- **Same answers:** results spot-checked equal on Q1, Q6, Q14, Q18 and Q22 at 10 GB.
- **Caveats:** at 10 GB every DuckDB query ran on 1 DPU. At 100 GB most ran on 4 DPU, a few on 24-52 DPU. The doc says some queries stay on one worker (4 DPU or less). AWS's "up to 2x faster" was not seen at 100 GB in this run. DPU use varied between rounds; the doc warns about this in preview ([Athena DuckDB limits](https://docs.aws.amazon.com/athena/latest/ug/duckdb-considerations-limitations.html)). Iceberg tables were not tested (Parquet only).

## Cost

| Bench | What was used | Est. US$ |
|---|---|---|
| 1 | `PutRows` 0.56 GB, Firehose 0.56 GB, Lambda ~3 min at 3 GB | 0.06 |
| 2 | S3 Files ~1 GB written and stored, Lambda (2 runs), AgentCore 3 sessions (~1 min total), gateway endpoint (free) | 0.15 |
| 3 | Aurora Serverless v2 ~1.1 h at 0.5-1 ACU, 2 exports (1 GB each), KMS key + secret (prorated) | 0.20 |
| 4 | Parquet conversion scans 202.9 GB ($1.01), v3 queries $0.95, DuckDB $0.28, S3 27 GB | 2.27 |
| | **Total** | **about 2.68** |

Estimated from measured use times list price. Our estimate before starting was about $7.

## Not tested

- A fifth benchmark (DynamoDB with ElastiCache Serverless for Valkey) was planned, then dropped: not built, not measured.
- No Iceberg tables in benchmark 4, no DMS or Glue CDC pipeline in benchmark 3, and no other Regions.

# re:Invent 2026 data launches: four before-and-after benchmarks

A short explainer, not a workshop. We took four data launches from re:Invent 2026 and ran each one
against the way you had to do the same job before. This page gives the numbers, what they mean,
and how to repeat the runs in your own account.

| # | Launch | Old path we compared with |
|---|---|---|
| 1 | [S3 Tables `PutRows`](https://aws.amazon.com/about-aws/whats-new/2026/11/amazon-s3-tables-direct-streaming-ingestion/) | Amazon Data Firehose into an Iceberg table |
| 2 | [S3 Files mount from agents outside your VPC](https://aws.amazon.com/about-aws/whats-new/2026/11/amazon-s3-files-mount-agents-outside-vpc/) | Lambda in a VPC with mount targets |
| 3 | [Aurora PostgreSQL integration with S3 Tables](https://aws.amazon.com/about-aws/whats-new/2026/12/aurora-postgresql-s3-tables-preview/) (preview) | Aurora export to S3 |
| 4 | [Amazon Athena powered by DuckDB](https://aws.amazon.com/about-aws/whats-new/2026/12/amazon-athena-now-powered-by-duckdb) (preview) | Athena engine version 3 |

## Architecture

![Architecture of the four tests in us-east-1, old path on the top line and new launch on the bottom line. 1: a Lambda producer writes to an Iceberg table in a table bucket through Firehose (2,000 calls) or with PutRows (10 calls), and DuckDB counts the rows: queryable after 49.0 s vs 34.5 s. 2: a Lambda in a VPC reads S3 Files through mount targets at 49.0 MiB/s, or an AgentCore Runtime outside a VPC reads it through S3 Files Endpoints at 389 MiB/s; the file system sits over an S3 bucket. 3: Aurora PostgreSQL rows reach DuckDB as Parquet from an export task per refresh (visible after 829-866 s) or as an Iceberg table kept current by the S3 Tables integration (95-224 s). 4: run.sh sends TPC-H Q1-Q22 to Athena engine v3 (67.2 s at 10 GB) or Athena powered by DuckDB (45.9 s), both over the same Glue tables and Parquet in S3](img/arch-overview.svg)

*What we built for each test: the old path on top, the new launch (dark blocks) below.*

## Status

| Part | State |
|---|---|
| Runs | 7 December 2026, 09:03-12:52 UTC, us-east-1, one sandbox account |
| Data | Synthetic rows made by the scripts, and the public TPC-H data set. No customer data. |
| Spend | About US$2.68 for all four, at list price ([cost](#cost-and-safety)) |
| Scripts | [scripts/](scripts/common.sh): the scripts we ran, cleaned up (no account IDs, bucket names as settings). They pass `bash -n`; not run again after the clean-up. |

## The struggle without it

| Job | Before | With the launch |
|---|---|---|
| Stream rows into an Iceberg table | Firehose stream + IAM role + error bucket | one API call, `PutRows` |
| Give an agent a shared file system over S3 | VPC, security groups, a mount target per AZ, S3 gateway endpoint | an IAM role |
| Copy Aurora rows to the lake | an export task per refresh, then turn Parquet into Iceberg | one integration, kept up to date |
| Run SQL on Parquet in S3 | engine v3, paid per TB scanned | DuckDB engine, paid per DPU-hour |

- **Streaming into Iceberg meant running a stream.** Firehose (or Kafka plus Flink or Spark) sat between your app and the table, with its own role, buffering and error bucket. `PutRows` writes rows straight into an S3 Tables Iceberg table, and S3 Tables writes Parquet and compacts for you ([PutRows](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-tables-putrows.html)).
- **Agents outside a VPC could not mount S3 Files.** AgentCore Runtime and Lambda MicroVMs have no VPC by default. To mount S3 Files you built VPC access, mount targets in each AZ and NFS security groups. Now S3 Files Endpoints take an IAM role, over HTTPS 443 ([S3 Files networking](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-files-networking.html)).
- **Getting Aurora data into the lake was a pipeline.** You ran DMS, Glue jobs, or export tasks on a schedule, then turned the files into tables. The integration replicates chosen tables into Iceberg in S3 Tables and keeps them current, with column filters for PII ([Aurora + S3 Tables](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/s3tables-integration.html)).
- **Athena was one engine with one price model.** Engine v3 bills by bytes scanned. The DuckDB engine bills by compute used, and AWS says it is up to 2x faster and up to 50% cheaper on large data sets ([Athena DuckDB](https://docs.aws.amazon.com/athena/latest/ug/use-duckdb.html)).

## How the four tests work

Each step shows one path we built, old then new, with what we measured.
Steps 1-2 are `PutRows`, 3-4 S3 Files, 5-6 Aurora, 7 Athena. Step 8 sums up.

![Legend: light block is a part you build or run, dark block is the new launch, cylinder is where the data sits, solid arrow is data flow, dashed arrow is started again for every refresh](img/walk-legend.svg)

**1.** Before: Firehose sits between the producer and the Iceberg table.

![Step 1: a Lambda sends 1M rows to Firehose in 2,000 calls, Firehose writes the Iceberg table, DuckDB counts rows; queryable after 49.0 s](img/walk-step-1.svg)

**2.** After: `PutRows` writes the same rows straight into the table.

![Step 2: the Lambda sends the rows with PutRows in 10 calls into the Iceberg table; queryable after 34.5 s](img/walk-step-2.svg)

**3.** Before: S3 Files needs a VPC, mount targets and security groups.

![Step 3: a Lambda in a VPC reaches S3 Files over NFS 2049 through mount targets in 2 AZs; setup 4 steps, 522 s, 5 network resources](img/walk-step-3.svg)

**4.** After: an agent outside a VPC mounts the same files with an IAM role.

![Step 4: an AgentCore Runtime in PUBLIC mode mounts S3 Files through S3 Files Endpoints with an IAM role; setup 2 steps, 230 s, no network resources](img/walk-step-4.svg)

**5.** Before: every refresh is a new Aurora export task.

![Step 5: an export task per refresh writes Parquet files to S3, DuckDB reads them with read_parquet; 829-866 s from insert to visible](img/walk-step-5.svg)

**6.** After: one integration keeps an Iceberg table current.

![Step 6: an integration set up once replicates Aurora into an Iceberg table and drops customer_email; 95-224 s from insert to visible](img/walk-step-6.svg)

**7.** Athena: the same TPC-H tables run on both engines.

![Step 7: TPC-H Parquet at 10 GB and 100 GB runs Q1-Q22 on Athena engine v3 and on Athena powered by DuckDB](img/walk-step-7.svg)

**8.** What it means: three clear wins, one mixed.

![Step 8: PutRows sooner and cheaper, S3 Files with no network resources, Aurora integration about 4x quicker, Athena on DuckDB cheaper but faster only at 10 GB](img/walk-step-8.svg)

## Results

| # | Measure | Before | After |
|---|---|---|---|
| 1 | 1M rows: send to queryable (median of 3) | 49.0 s (Firehose) | 34.5 s (`PutRows`) |
| 1 | Ingest price per million rows (~186 MB) | $0.0139 | $0.0019 |
| 2 | Path-specific setup | 4 steps, 522 s | 2 steps, 230 s |
| 2 | Network resources to create | 5 | 0 |
| 2 | Cold first call (median of 3) | 3.8 s | 7.3 s |
| 2 | 1 GiB sequential read (median of 3) | 49.0 MiB/s | 389 MiB/s |
| 2 | 1,000 small files read (median of 3) | 147 files/s | 143 files/s |
| 3 | Aurora insert to visible in DuckDB | 829-866 s (export) | 95-224 s, median 216 s |
| 3 | Work per refresh | one export task | none |
| 4 | TPC-H 22 queries, 10 GB scale: time / cost | 67.2 s / $0.045 | 45.9 s / $0.002 |
| 4 | TPC-H 22 queries, 100 GB scale: time / cost | 119.5 s / $0.476 | 123.6 s / $0.164 |

Full tables per run: [RESULTS.md](RESULTS.md). How we measured: [METHOD.md](METHOD.md).
Raw CSV files: [results/](results/1-putrows.csv).

## The answers

1. **`PutRows` is faster and cheaper than Firehose.** It made 1M rows queryable 14.5 s sooner, in 10 API calls instead of 2,000. At list price it cost 7.5x less per row. Price caveat: we used Firehose's $0.075 per GB Iceberg price. If your bill shows the $0.045 per GB tier, the gap is 4.5x.
2. **S3 Files without a VPC is much less setup.** No security groups, mount targets or endpoints. Big-file reads were **up to 8x faster in our test**, but the two paths ran on different machine sizes, so part of that gap may be the machine. Cold start was slower (7.3 s vs 3.8 s), and small-file reads were the same.
3. **The Aurora integration is about 4x quicker than export, with nothing to run.** New rows showed up in 95-224 s. An export took 829-866 s, mostly waiting in a queue, and gives Parquet files, not a table.
4. **Athena on DuckDB wins at 10 GB, and costs less at 100 GB.** At 10 GB it was about 1.4x faster and about 20x cheaper. At 100 GB it was **not faster** (124 s vs 120 s), but cost about a third as much ($0.16 vs $0.48).

## Gotchas we hit

- **S3 Files + AgentCore needs `--platform-version V2`.** `create-agent-runtime` with an S3 Files mount in `PUBLIC` network mode failed with `ValidationException` until we set it.
- **The VPC Lambda needs an S3 gateway endpoint.** With the default direct S3 reads (on at 512 MB memory or more), every invoke failed with `S3FilesMountTimeoutException` until the VPC had one.
- **The endpoint role needs both action names.** Grant `s3files:ClientMount` **and** `s3files-endpoint:ClientMount` (same for write), plus `s3files:CreateMountSession`.
- **Firehose to Iceberg goes through the Glue `s3tablescatalog`.** The table buckets must be integrated with AWS analytics services first.
- **The Aurora integration needs logical replication.** Set `rds.logical_replication` and `aurora.enhanced_logical_replication` in the cluster parameter group, then reboot.
- **Athena DuckDB preview is in five Regions only**, and DPU use varied between our two rounds.

## How to repeat

See [METHOD.md](METHOD.md). In short, for each benchmark folder under `scripts/`:

```bash
cd scripts/1-putrows && ./setup.sh && ./run.sh 1000000 101
```

Each folder has a `setup.sh` (makes the resources) and a `run.sh` (runs and writes a CSV). Then
run [scripts/cleanup.sh](scripts/cleanup.sh): see [CLEANUP.md](CLEANUP.md).

## Cost and safety

| Bench | What was used | Est. US$ |
|---|---|---|
| 1 | `PutRows` 0.56 GB, Firehose 0.56 GB, Lambda ~3 min at 3 GB | 0.06 |
| 2 | S3 Files ~1 GB, Lambda, 3 AgentCore sessions (~1 min total) | 0.15 |
| 3 | Aurora Serverless v2 ~1.1 h at 0.5-1 ACU, 2 exports, KMS key, secret | 0.20 |
| 4 | Parquet conversion $1.01, engine v3 queries $0.95, DuckDB $0.28, S3 storage | 2.27 |
| | **Total** | **about 2.68** |

- Estimated from measured use times us-east-1 list price on 7 December 2026.
- Resources keep costing money until you delete them: storage, the KMS key ($1 a month), and the Aurora cluster. **AWS starts a stopped Aurora cluster again after 7 days.**
- Use a sandbox account. The Aurora cluster has no public access and no inbound rule: the scripts reach it through the RDS Data API.

## Disclaimer

A personal test, not official AWS guidance. Two services were in preview. Numbers come from one
Region, one day and a few runs each. Your data, sizes and settings decide what you get. Measure
before you plan on it.

## License

[MIT-0](../LICENSE): use, copy and modify freely, no attribution required.

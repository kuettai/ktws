# Hot and cold data: Aurora PostgreSQL for this week, S3 Tables for history

A one-day, hands-on workshop for **data engineers and DBAs** who keep a fast database small while
history keeps growing. The story is a fictional wholesaler, **Lumen Trading**, whose ERP sends
invoice lines and stock movements through an asynchronous query API.

What you build:

1. A **mock data provider** with the same shape as many ERP data services: submit a job, poll it, fetch pages of rows. Every row has a business key, an increasing `version` and a `deleted` flag.
2. An **Aurora PostgreSQL** hot tier that keeps the last 7 days, **one partition per day**. A puller loads changes with a `MERGE` that only takes a higher version, and keeps deletes as soft deletes.
3. A **nightly Glue job** that moves days older than T-7 to **Amazon S3 Tables** (Apache Iceberg), with the same `MERGE` rule, a row-by-row check, and only then a drop. One run per table at a time.
4. **One reader view** per table that joins Aurora's 7 days with the S3 Tables history, through Aurora PostgreSQL's Iceberg lake queries. Users query one name and never see the boundary.

## Architecture

![Architecture of the CDK stack HcdStack. Outside the VPC: EventBridge Scheduler (two schedules, created disabled) starts the Step Functions puller every 15 minutes and the Glue tier move nightly at 02:00; Step Functions asks the mock provider Lambda to submit, poll and fetch, and the provider writes gzip CSV pages to an S3 bucket. Inside a VPC with private subnets only: the puller Lambda reads the pages and loads Aurora PostgreSQL Serverless v2 with COPY and MERGE, 7 days with one partition per day; the Glue Spark job (2 x G.1X) reads old days, merges them into S3 Tables (hcd-lake, namespace history, Iceberg) and drops them after a check; the reader Lambda runs read-only SQL on the Aurora reader, whose views read the lake through the s3tables endpoint. About 3,000 rows a day, idle about $0.20 an hour](img/arch-overview.svg)

*What the stack builds: the hot tier in Aurora (middle), the cold tier in S3 Tables (right), numbered in data order.*

Every rule is built and tested **on your laptop first** (PostgreSQL 17 in Docker stands in for Aurora),
then deployed to AWS with CDK.

Start with [learning-plan.md](learning-plan.md), then [prereqs.md](prereqs.md).

## The struggle without it

Before Aurora PostgreSQL could read Iceberg tables in place
([query Iceberg and Parquet data](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/query-iceberg-and-parquet-data.html),
[foreign tables](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/aurora-analytics-foreign-tables.html)),
you had two choices, and both hurt.

| | Before | With this workshop |
|---|---|---|
| Old rows live in | the same Aurora table, forever | [S3 Tables](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-tables.html) (Iceberg) |
| Aurora size | grows every day | 7 days, stays about the same |
| Query old + new | one huge table, or two engines | one view, one PostgreSQL endpoint |
| Readers see | two places, two SQL dialects | one table name, no boundary |

- **Keep everything in Aurora.** Lumen Trading adds about 3,000 new or changed rows a day, and none ever leave. Storage ($0.10 per GB-month here, plus I/O, see [docs/cost-and-cleanup.md](docs/cost-and-cleanup.md)), backups, vacuum and indexes all grow with the table.
- **Or move old rows out yourself.** You write the export, run your own ETL, and pick file formats a second engine can read. That is one more system to run and pay for.
- **Then readers query two places.** Last week sits in Aurora, last year in another engine with its own connection and SQL. A report that crosses the boundary means joining two answers by hand.
- **A hand-built move can lose rows.** Drop a day before the lake has it and that day is in neither place. M03 makes the order merge, check, then drop.
- **What changes now:** Aurora reads S3 Tables through foreign tables, so one view (M04) joins both tiers. The data still moves with a Glue job; the second query engine and the split view go away.

## Status

**Tested end to end: local lab and AWS.**

| Part | State |
|---|---|
| Local lab (M01-M04 on PostgreSQL 17 in Docker) | Tested: unit tests and the full local flow pass |
| CDK stack (`infra/`) | Deployed and destroyed from this repo (us-east-1, Aurora PostgreSQL 18.6) |
| AWS steps in M02-M05 | Tested: run from these guides, December 2026 |

See [Status and known limitations](learning-plan.md#status-and-known-limitations).

## Quick start (local, no AWS)

Needs Docker or Finch, and `uv`.

```bash
git clone https://github.com/kuettai/ktws.git
cd ktws/AWS-002-HotColdData                 # run every command in the guides from here
docker compose up -d                        # PostgreSQL 17 on 127.0.0.1:55432
cd solutions/tiering && uv sync
uv run python -m hcd.local setup            # schema, watermark, lake seed, views
uv run python -m hcd.local pull             # first load of the hot days
uv run python -m hcd.local check            # views vs the expected answer
```

```powershell
git clone https://github.com/kuettai/ktws.git
cd ktws\AWS-002-HotColdData                 # run every command in the guides from here
docker compose up -d                        # PostgreSQL 17 on 127.0.0.1:55432
cd solutions/tiering; uv sync
uv run python -m hcd.local setup            # schema, watermark, lake seed, views
uv run python -m hcd.local pull             # first load of the hot days
uv run python -m hcd.local check            # views vs the expected answer
```

## Folder map

```
learning-plan.md            Objectives, agenda, status
prereqs.md                  Laptop tools, AWS account, region check
modules/                    Module guides M00-M05
docs/                       Gotchas, schema, cost and cleanup, glossary
tiering/                    STARTER: the hcd package with TODOs for M01-M04
solutions/tiering/          REFERENCE: the same package, finished
  hcd/tables.py               the two tables (one source of truth)
  hcd/mockgen.py              synthetic data generator (pure functions, no clock)
  hcd/provider.py             mock provider: submit, poll, fetch pages
  hcd/plan.py                 the rules: hot window, partitions, pull window, MERGE rule
  hcd/sql.py                  DDL, MERGE, reader views
  hcd/pull.py                 puller database steps (Lambda and local)
  hcd/tier.py                 tier move, local version
  hcd/lake.py                 lake seed and in-place schema changes (PyIceberg)
  hcd/local.py                local lab commands
  hcd/aws.py                  AWS commands (setup, pull, tier-move, reader, check)
  hcd/handlers/               Lambda entry points
  glue/tier_move.py           Glue (Spark) job
  tests/                      pytest
infra/                      CDK (TypeScript): HcdStack
scripts/build.py            builds build/ (Lambda bundle, Glue files, spec.json) for CDK
docker-compose.yml          Local PostgreSQL 17
```

## Tests

```bash
# from the workshop folder; each ( ... ) returns to it
(cd solutions/tiering && uv run pytest)        # unit tests; the PostgreSQL flow is skipped
docker compose up -d                           # then the full local flow too:
(cd solutions/tiering && HCD_PG_URL=postgresql://postgres:workshop@127.0.0.1:55432/hcd uv run pytest)
python3 scripts/build.py --src solutions/tiering
(cd infra && npm install && npx cdk synth --no-lookups)   # needs a region in your profile or AWS_REGION
```

```powershell
# from the workshop folder; each line returns to it with Pop-Location
Push-Location solutions/tiering; uv run pytest; Pop-Location
docker compose up -d
Push-Location solutions/tiering; $env:HCD_PG_URL = "postgresql://postgres:workshop@127.0.0.1:55432/hcd"; uv run pytest; Pop-Location
py scripts/build.py --src solutions/tiering
Push-Location infra; npm install; npx cdk synth --no-lookups; Pop-Location
```

`(cd tiering && uv run pytest)` fails on purpose until the TODOs in M01-M04 are done.

## Costs and safety

- Use a **sandbox** AWS account, never production. All data is **synthetic**.
- While deployed and idle the stack costs about **$0.20 an hour** (two Aurora Serverless v2 instances at 0.5 ACU, two interface endpoints). No NAT gateway. See [docs/cost-and-cleanup.md](docs/cost-and-cleanup.md).
- **Stop Aurora when you are not using it**, for example over lunch or overnight: `aws rds stop-db-cluster --db-cluster-identifier hcd-aurora --region <region>`. AWS starts a stopped cluster again by itself after 7 days.
- Both schedules (puller every 15 minutes, Glue nightly) are created **disabled**. You run them on demand.
- **Delete everything at the end:** `cd infra && npx cdk destroy --all`.

## Disclaimer

This is a community workshop, **not an official AWS workshop**. Lumen Trading is fictional and
all data is generated. The code is sample code for learning: review it before reusing it, and
don't run it against production data.

## License

MIT-0. See [LICENSE](../LICENSE).

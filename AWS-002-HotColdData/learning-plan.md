# Learning Plan — Hot and Cold Data on AWS

## Audience

Data engineers and database administrators at a (fictional) wholesaler, Lumen Trading.

- **Strong:** SQL, PostgreSQL, the business data (invoices, stock movements).
- **New:** table partitioning at scale, Apache Iceberg, Amazon S3 Tables, AWS Glue, CDK.

**Design principle:** you own the *rules* (what is hot, what wins in a conflict, when a day may
leave the database). The rules live in small Python functions and SQL that you can read in
one sitting and test on your laptop. The AWS plumbing (VPC, roles, Step Functions, Glue job) is
pre-built in CDK: you read it, deploy it and run it.

## Workshop outcomes

By the end of the day, participants can:

1. Explain hot and cold data, and why the hot tier stays the same size while history grows.
2. Pull changes from an asynchronous source (submit, poll, fetch pages) with a watermark, a safety margin and a run lock, so a replay or an overlap changes nothing.
3. Keep the last 7 days in Aurora PostgreSQL with one partition per day, and write a `MERGE` that only takes a higher version and keeps deletes as soft deletes.
4. Move days older than T-7 to S3 Tables with a Glue job that merges, checks every row, and only then drops the partition, in one transaction with the new boundary.
5. Give readers one view per table that joins Aurora and S3 Tables, and check with `EXPLAIN` that a query for an old day never touches Aurora's partitions.
6. Avoid three S3 Tables and Iceberg traps that cost real time in the proof of concept behind this workshop ([docs/gotchas.md](docs/gotchas.md)).

## Environment

- Laptop: Python 3.12+, `uv`, Docker (or Finch), Node.js 22+, AWS CLI v2, Git. Full list: [Prerequisites](prereqs.md).
- AWS: one **sandbox** account per participant (or per pair). The region must offer Aurora PostgreSQL 17.11+ or 18.6+ with lake query support, and S3 Tables. [Prerequisites](prereqs.md#check-your-region) shows the check.
- Morning modules run fully on the laptop. The AWS stack is deployed at the start of M02 (it takes about 25 minutes, mostly Aurora) and runs in the background while you work locally.

## Data model

Two source tables, both synthetic. Each row has a business key, a business date, an increasing
`version` and a `deleted` flag.

| Table | What | Key | Business date | Rows per day |
|---|---|---|---|---|
| `sales_txn` | invoice lines | company, invoice_no, line_no | `sale_date` | 2,000 |
| `stock_txn` | stock movements | company, warehouse, movement_no, line_no | `move_date` | 1,000 |

Where the data lives:

| Schema | Where | Holds |
|---|---|---|
| `hot` | Aurora | today-6 .. today, one partition per day |
| `lake` | S3 Tables (Iceberg), seen from Aurora as foreign tables | everything older |
| `etl` | Aurora | watermark, run lock, run log, late changes |
| `rpt` | Aurora | the reader views: `hot` UNION ALL `lake` |

Details: [docs/schema.md](docs/schema.md).

---

## Agenda (one day)

Target: 09:00–17:00 (6h15 content, 1h45 breaks).

| # | Module | Time | Outcome |
|---|---|---|---|
| 00 | [Hot and cold data](modules/00-hot-and-cold.md) | 30m | The design on one page; what "T-7" means; why one view |
| 01 | [The data provider](modules/01-data-provider.md) | 60m | Submit, poll, fetch; versions and deletes; finish `pull_from` and `latest_per_key` |
| 02 | [Aurora hot tier](modules/02-aurora-hot-tier.md) | 90m | Partitions per day, watermark and run lock, the `MERGE` rule; deploy the stack; first load on AWS |
| 03 | [Move to S3 Tables](modules/03-move-to-s3-tables.md) | 90m | Tier move: merge, verify, drop; the Glue job; the gotchas |
| 04 | [One reader view](modules/04-one-reader-view.md) | 60m | Aurora lake queries; the view; pruning with `EXPLAIN`; check against the truth |
| 05 | [Wrap-up and cleanup](modules/05-wrap-up.md) | 45m | Production next steps; stop Aurora; `cdk destroy --all` |

**Schedule**

| Time | Item |
|---|---|
| 09:00–09:30 | M00 Hot and cold data |
| 09:30–10:30 | M01 The data provider |
| 10:30–10:45 | Break |
| 10:45–12:15 | M02 Aurora hot tier (deploy starts at 10:50) |
| 12:15–13:15 | Lunch (stop Aurora if the afternoon starts late) |
| 13:15–14:45 | M03 Move to S3 Tables |
| 14:45–15:00 | Break |
| 15:00–16:00 | M04 One reader view |
| 16:00–16:15 | Break |
| 16:15–17:00 | M05 Wrap-up and cleanup |

**Checkpoints**

- After M01: `uv run pytest tests/test_plan.py -k "pull or latest"` passes in `tiering/`.
- After M02: locally, `hcd.local pull --replay-from 0` reports `inserted 0, updated 0`; on AWS, `hcd.aws pull` succeeds for both tables.
- After M03: locally, `hcd.local tier-move` moves 2 days per table and a second run moves nothing; on AWS, the Glue run log shows `lake verified n/n`.
- After M04: `hcd.local check` (and `hcd.aws check`) print `OK` for both tables, and `EXPLAIN` for an old day shows only the lake.
- After M05: `aws cloudformation describe-stacks --stack-name HcdStack --region <region>` says the stack does not exist.

---

## Teaching threads (repeat across modules)

1. **Higher version wins, always.** The same rule in the puller, the late-change table and the lake. It makes every step safe to run again.
2. **Check, then delete.** Nothing leaves Aurora until the lake has every row with an equal or higher version, and the boundary moves in the same transaction as the drop.
3. **One run per table.** The puller and the tier move share one lock per table, with a lease so a crashed run frees it.
4. **The reader sees one table.** The boundary date is a literal in the view, so the planner prunes.
5. **Local first.** Every rule has a test that runs in seconds without AWS.

## Status and known limitations

**Preview: guides written, local tests pass, not yet deployed end to end.**

- **Tested locally:** the data generator, the provider API, the rules in `plan.py`, the generated SQL, and the full flow on PostgreSQL 17 (setup, first load, replay, changes and soft deletes, run lock, tier move with verify and drop, late changes, re-run is a no-op, views match the truth). PyIceberg on a local catalog: a day-partitioned write and an in-place column add.
- **Checked, not deployed:** `cdk synth` of `HcdStack`.
- **Not yet run from these guides:** the AWS steps (deploy, `hcd.aws setup`, puller, Glue job, lake queries, `cdk destroy`). They follow a proof of concept that ran the same design end to end on AWS; the code here is a cleaned-up rewrite of it, so expect small fixes on the first real run.
- **Design limits** (also in [M05](modules/05-wrap-up.md)): a late change to a row already in the lake shows its old version until the next tier move; `DETACH PARTITION` takes a short lock; the Glue job's TLS to Aurora is encrypted but does not check the server certificate; no alarms yet.

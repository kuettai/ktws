# M00 — Hot and cold data (30m)

## Objectives
- Say what is hot and what is cold, and where each lives.
- Read the whole design on one page.
- Know what "T-7" means in this workshop.

## The problem

Lumen Trading's ERP makes about 3,000 new or changed rows a day in two tables. Reports on the
last few days must be fast. Reports on last year must still work. If every row stays in the
database forever, the database grows every day: backups, vacuum, indexes and cost grow with it.

**Hot data** is what people read and change often: here, the last 7 days. **Cold data** is
everything older: rarely changed, mostly scanned for reports.

| | Hot tier | Cold tier |
|---|---|---|
| Where | Aurora PostgreSQL | Amazon S3 Tables (Apache Iceberg) |
| Holds | today-6 .. today | everything older |
| Good at | point lookups, changes, small fast queries | cheap storage, big scans |
| Size over time | stays about the same | grows |

## T-7

Dates are **business dates** in local time (UTC+8 by default, `tz` in `hcd/config.py`).
`hot_days = 7` means Aurora keeps **today-6 to today**, 7 days. A day becomes cold at T-7: the
nightly job moves it out. On 30 December, Aurora holds 24 to 30 December.

## The design on one page

![Architecture of the CDK stack HcdStack. Outside the VPC: EventBridge Scheduler (two schedules, created disabled) starts the Step Functions puller every 15 minutes and the Glue tier move nightly at 02:00; Step Functions asks the mock provider Lambda to submit, poll and fetch, and the provider writes gzip CSV pages to an S3 bucket. Inside a VPC with private subnets only: the puller Lambda loads Aurora PostgreSQL Serverless v2 with COPY and MERGE, 7 days with one partition per day; the Glue Spark job moves old days to S3 Tables (Iceberg) and drops them after a check; the reader Lambda queries the Aurora reader, whose views read the lake through the s3tables endpoint](../img/arch-overview.svg)

*What the stack builds, numbered in data order. The same design as a text diagram:*

```mermaid
flowchart LR
  subgraph AWS["Your AWS account, private subnets only (no NAT, no internet gateway)"]
    SCH["EventBridge Scheduler<br/>15 min + nightly<br/>(disabled)"]
    PROV["Lambda<br/>mock provider<br/>submit / poll / fetch"]
    S3["S3 bucket<br/>result pages"]
    SFN["Step Functions<br/>puller"]
    PUL["Lambda puller<br/>(in VPC, IAM DB auth)"]
    subgraph AUR["Aurora PostgreSQL (Serverless v2)"]
      W["writer<br/>hot.* one partition per day<br/>etl.watermark + lock"]
      R["reader<br/>rpt.* views =<br/>hot UNION ALL lake"]
    end
    LAKE["S3 Tables<br/>namespace history<br/>(Iceberg)"]
    GLUE["Glue Spark job<br/>tier move (older than T-7)"]
    RD["Lambda reader<br/>(read only)"]
    S3GW["S3 gateway endpoint<br/>(free)"]
    S3TEP["s3tables interface endpoint<br/>(one AZ)"]
  end
  SCH --> SFN
  SCH --> GLUE
  SFN -->|submit, poll, fetch| PROV
  PROV --> S3
  SFN --> PUL
  S3 --> S3GW --> PUL
  PUL -->|COPY + MERGE| W
  W -. same storage .- R
  R -->|Iceberg lake queries| S3TEP
  S3TEP --> LAKE
  GLUE -->|read old partitions,<br/>drop after verify| W
  GLUE -->|Iceberg MERGE| S3TEP
  RD --> R
```

The four moving parts, one per module:

| Module | Part | Its one rule |
|---|---|---|
| M01 | Provider and puller | ask from `watermark - margin`; keep the latest version per key |
| M02 | Aurora hot tier | `MERGE`: a key changes only when the new version is higher |
| M03 | Tier move | merge into the lake, verify every row, then drop, in that order |
| M04 | Reader view | one view, a literal boundary date, deletes hidden |

## Why one view

Readers (a BI tool, a spreadsheet, an analyst) should not need to know where a row lives. Each
table gets one view, `rpt.<table>`, that is Aurora's hot days UNION ALL the lake's history. When
the nightly job moves a day, it rewrites the view's boundary in the same transaction, so a row is
never counted twice and never missing.

## Discuss (5 minutes)

1. Your own system: which tables would you split like this? What is your "7"?
2. What breaks if the nightly job drops a partition *before* the lake has its rows?
3. A change arrives today for a row from last month. Where should it go? (M02 answers it.)

<details>
<summary>Suggested answers</summary>

1. Tables with a clear business date and few changes after a while: transactions, movements, logs. The window is how far back people still change rows or need fast reports.
2. Rows are lost: the view no longer reads that day from Aurora, and the lake does not have it yet. That is why the order is merge, verify, then drop and move the boundary in one transaction.
3. Not into Aurora's partitions (that day is gone from Aurora). The puller parks it in `etl.<table>_late`, and the nightly job merges it into the lake.

</details>

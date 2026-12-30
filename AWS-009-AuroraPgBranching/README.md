# Aurora PostgreSQL database branching: a live test

A short explainer, not a workshop. It shows what we measured when we tried database branching
for Aurora PostgreSQL, and how to repeat the test in your own account.

Database branching is in preview since 2 December 2026
([announcement](https://aws.amazon.com/about-aws/whats-new/2026/12/aurora-postgresql-branching-preview/),
[user guide](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/aurora-branching.html)).
A branch is a private, copy-on-write copy of a live cluster. It gets its own serverless compute
and its own endpoint. It keeps the parent's users, roles and masking rules. It is deleted when
its time to live (TTL) ends.

## Architecture

![Test rig in us-east-2. Your machine sends scripts to an EC2 load client (c7g.xlarge, no inbound ports) with Systems Manager Run Command and reads branch ACU from CloudWatch. The client sits in a VPC with two private subnets, no internet gateway and no NAT, and reaches Systems Manager, the RDS API, Secrets Manager and an S3 bucket through VPC endpoints. It loads two Aurora PostgreSQL parents (p10 r7g.large 11.18 GB, p100 r7g.xlarge 106.08 GB, AWS owned key, pg_columnmask policy and dev_role) and runs pgbench on them. Private copies three ways: create-branch gives a serverless branch, first query at 89-92 s; a copy-on-write clone plus an r7g.large writer took 416-457 s; a snapshot (242-272 s) then a restore plus writer took 405-1,058 s. Branch timers: TTL 1-2 h, pause to 0 ACU after 300 s idle, 15.3 s first query after a pause, client polls every 2 s](img/arch-overview.svg)

*What the scripts build: one private VPC, one load client, two parents, and three ways to copy them (branches in dark blocks).*

## How a branch works, step by step

Each cube is one page of data in Aurora storage. The steps follow what our test did, with the
numbers we measured ([RESULTS.md](RESULTS.md)).

![Legend: page in the parent's storage, page written on the branch, branch reads the parent's page, freed when the branch is deleted](img/branch-legend.svg)

**1.** The parent is a normal Aurora PostgreSQL cluster. We tested two: 11.18 GB and 106.08 GB.

![Step 1: the parent cluster stores pages A, B, C and D; pgbench runs on it at 1,171 TPS](img/branch-step-1.svg)

**2.** `create-branch` gives a new endpoint and points it at the parent's pages. Nothing is copied.

![Step 2: the branch points to A, B, C and D in the parent; API returns in 1.0 s, first query at 89 s and 92 s](img/branch-step-2.svg)

**3.** Changes on the branch are stored for the branch only. The parent stays the same.

![Step 3: the branch stores B2 and E and still reads A, C and D from the parent; the parent keeps 6,000,000 orders](img/branch-step-3.svg)

**4.** The parent keeps its speed while the branch works.

![Step 4: pgbench on the parent goes from 1,171 to 1,177 TPS while the branch runs its migration](img/branch-step-4.svg)

**5.** Masking rules, roles and logins come with the branch. We set nothing on it.

![Step 5: on the branch, postgres sees Ben Lee and dev_user sees B******](img/branch-step-5.svg)

**6.** Many branches can share one parent at the same time.

![Step 6: five branches, agent-1 to agent-5, all ready in 101.5 s, all deleted in 56 s](img/branch-step-6.svg)

**7.** An idle branch pauses to 0 ACU. The first query after a pause waits about 15 s.

![Step 7: 2.5 ACU idle, 0 ACU after 5 minutes, first query 15.3 s, next query 0.1 s](img/branch-step-7.svg)

**8.** Deleting the branch frees only what it wrote. What it means: a private copy in 1.5 minutes at any size.

![Step 8: deleting the branch frees B2 and E; at 106 GB a branch took 92 s, a clone 416 s and a restore 1,058 s](img/branch-step-8.svg)

## The struggle without it

Testing a migration on real data used to mean a full Aurora cluster per developer, or one shared
staging database.

| Our test, private copy of the same parent | Old way | Branch |
|---|---|---|
| 11 GB parent: time to first query | 405 s (restore) / 457 s (clone) | 89 s |
| 106 GB parent: time to first query | 1,058 s (restore) / 416 s (clone) | 84-92 s |
| 106 GB, no snapshot yet: snapshot + restore | 1,301 s | 84-92 s |
| Compute while idle | db.r7g.large, $0.276 an hour | 0 ACU after 5 min |
| Masking on the copy | set it up again, or trust it came along | inherited, nothing to set |
| Forgotten copy | bills until someone deletes it | TTL deletes it |

![Seconds to first query: branch 89 and 92 s, clone 457 and 416 s, restore 405 and 1,058 s, snapshot then restore 677 and 1,301 s](img/time-to-copy.svg)

*The branch takes about 1.5 minutes at both sizes; every old way grows or needs a writer instance.*

- **A restore grows with size.** It took 6.8 minutes at 11 GB and 17.6 minutes at 106 GB, plus 4-5 minutes for the snapshot if you need a fresh one.
- **A clone is faster, but it is a full cluster.** You choose an instance and pay for it by the hour. The writer alone took about 4.5 minutes in every run ([clones](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/Aurora.Managing.Clone.html)).
- **A shared staging database is a queue.** One migration at a time, and one bad test breaks it for everyone.
- **Copies leak.** Each copy is one more cluster to patch, secure and remember to delete.

## The answer

| Test | Result |
|---|---|
| 1. Time to branch | 83-101 s to first query, **the same at 11 GB and 106 GB**. 5 at once: all ready in 102 s |
| 2. Isolation | Parent unchanged after a migration and 6 M changed rows on the branch. pgbench on the parent: no change (1,171 vs 1,164-1,177 TPS) |
| 3. Masking | Masked on the branch for the masked role, as on the parent. Nothing set on the branch |
| 4. Cost | A PR run used 0.10-0.11 ACU-hours (about 1 cent). Idle branches pause to 0 ACU. Branch storage: changed data only (we could not see its size) |
| 5. Branch per PR | Create, migrate, test, delete: 178 s (11 GB) and 134 s (106 GB) |

Full tables: [RESULTS.md](RESULTS.md). How we measured: [METHOD.md](METHOD.md).
Cleanup: [CLEANUP.md](CLEANUP.md).

## How to use it

```bash
# one branch per pull request; TTL 2 h, at most 8 ACU, pause after 5 idle minutes
aws rds create-branch --region us-east-2 \
  --source-db-cluster-identifier my-cluster --branch-name pr-101 \
  --ttl-seconds 7200 --scaling-configuration MaxCapacity=8,SecondsUntilAutoPause=300

aws rds describe-branches --region us-east-2 \
  --db-cluster-identifier my-cluster --branch-name pr-101 \
  --query 'Branches[0].[Status,Endpoint]'

# connect to the endpoint (it is in the parent's VPC and security groups), migrate, test, then:
aws rds delete-branch --region us-east-2 --db-cluster-identifier my-cluster --branch-name pr-101
```

Set up masking once on the parent ([dynamic masking](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/AuroraPostgreSQL.Security.DynamicMasking.html)),
and let developers and agents log in with a masked role, never the master user.

## Gotchas

1. **The parent must not use `aws/rds` or a customer managed KMS key.** `create-branch` failed with `InvalidBranchSource: The DB cluster ... can't be branched because its storage is encrypted with a customer managed key or the AWS managed key aws/rds.` A cluster made without `--storage-encrypted` is still encrypted at rest, with an AWS owned key (`StorageEncryptionType=sse-rds`), and it branches fine. We found this limit in the API error, not in the guide.

    ![An AWS owned key (sse-rds) branches; aws/rds or a customer managed key fails with InvalidBranchSource](img/kms-callout.svg)

    *Check the parent's storage key before you plan on branching.*

2. **You need a new AWS CLI.** CLI 2.38 (on the Amazon Linux 2023 image we used) has no `create-branch`; 2.43.7 and 2.44.10 do.
3. **`delete-branch` takes the cluster and branch name.** The guide shows `--branch-arn`; CLI 2.44 wants `--db-cluster-identifier` and `--branch-name`.
4. **First query after a pause waits about 15 s.** The branch scales to 0 ACU after `SecondsUntilAutoPause` (300 s at least). Before that it sat at 2.5 ACU while idle.
5. **The master user sees everything.** Masking never applies to `rds_superuser` or the table owner. Masked data is still in the branch's storage.
6. **A masking expression must be a bare function call.** `'mask_timestamp(...)::date'` was refused with `masking expression must be a function`. Wrap it in your own function.
7. **No size per branch.** Neither `describe-branches` nor CloudWatch shows how much changed data a branch holds. CloudWatch does have compute: `ServerlessDatabaseCapacity` with dimension `BranchName`.

## Limits (preview)

From [Branch capabilities, limitations, and quotas](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/aurora-branching-limitations.html):

| Limit | Value |
|---|---|
| Engine | Aurora PostgreSQL 17 and higher |
| Regions | US East (Ohio), Europe (Frankfurt), Asia Pacific (Mumbai) |
| Branches | 50 per cluster (10 on Free Tier), 2,000 per account, one level of child branches |
| Compute | serverless only, 0 to 64 ACU (default max 16) |
| TTL | 1 hour to 90 days |
| Not offered | Multi-AZ, automated backups, SLA, read replicas, own parameters or engine version, changing settings after creation |

Use a clone instead for long-lived copies that need their own instance type, parameters or
backups ([choosing](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/aurora-branching-choosing.html)).

## Cost and safety

| Run | What | Cost (us-east-2 list price) |
|---|---|---|
| This test, about 1 h 45 min | 2 parents (r7g.large, r7g.xlarge), 4 old-way copies, 11 branches, 1 EC2 client | about $10, mostly I/O to load 117 GB |

- Branching itself has no charge in the preview. Branches bill serverless compute and changed data at Aurora serverless rates.
- Use synthetic data in a sandbox account. The client had no inbound ports; we reached it with SSM.
- Preview: behaviour, defaults and limits may change before general availability. Not for production.

## Disclaimer

A personal test, not official AWS guidance. One Region, one engine version, synthetic data, one
run of each test. Measure with your own data before you plan on these numbers.

## License

[MIT-0](../LICENSE): use, copy and modify freely, no attribution required.

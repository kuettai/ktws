# Results

One test run on 30 December 2026, us-east-2, Aurora PostgreSQL 17.12, synthetic data.
How we measured: [METHOD.md](METHOD.md). All times are seconds from the API call, measured on
the load client inside the VPC.

## 1. Time to branch

| Branch | Parent size | API returns | `available` | First connect | First query |
|---|---|---|---|---|---|
| probe | 0.01 GB | 1.5 | about 86 | - | - |
| iso-p10 | 11.18 GB | 1.0 | 88.9 | 88.9 | 89.2 |
| iso2-p10 | 11.18 GB | 0.9 | 88.9 | 86.1 | 89.2 |
| pr-101 | 11.18 GB | 1.0 | 94.6 | 94.6 | 94.9 |
| agent-1 to agent-5, at once | 11.18 GB | 1.0-1.1 | 88.5-101.1 | 88.1-98.3 | 88.8-101.5 |
| iso-p100 | 106.08 GB | 0.9 | 91.4 | 88.6 | 91.7 |
| pr-102 | 106.08 GB | 0.9 | 83.4 | 83.4 | 83.8 |

- **Size does not matter.** About 1.5 minutes at 0, 11 and 106 GB. The branch copies no data.
- The endpoint can answer a few seconds before `describe-branches` says `available`.
- `probe` was timed from outside the VPC with a 10 s poll, so its number is rough.
- Five branches at once: all five answered in 101.5 s. Deleting all five took 56 s.
- **Resume from pause.** An idle branch dropped to 0 ACU after 5 minutes (`SecondsUntilAutoPause=300`). The next `select 1` waited **15.3 s**. After that: 0.1 s.
- Before it paused, the idle branch sat at 2.5 ACU (CloudWatch `ServerlessDatabaseCapacity`).

## 2. Isolation and load on the parent

Migration on the branch (both parents, same statements):

| Step on the branch | 10 GB parent | 100 GB parent |
|---|---|---|
| `ADD COLUMN tier text DEFAULT 'basic'` | 0.1 | 0.1 |
| `CREATE INDEX` on `customers(email)` | 2.6 (2 M rows) | 13.4 (10 M rows) |
| `ADD COLUMN discount` on `orders` | 0.0 | 0.0 |
| `UPDATE` 5 M orders | 51.5 | 51.4 |
| `DELETE` 1 M orders | 3.3 | 3.2 |
| `UPDATE` 1,000 customers | 1.0 | 1.1 |
| `CREATE TABLE promo_skus` | 0.1 | 0.1 |

After the migration (same queries, 10 GB and 100 GB gave the same rows):

| Check | Branch | Parent |
|---|---|---|
| Orders in the first 6 M ids | 5,000,000 | 6,000,000 |
| Sum of `total` there | 230,074,960.00 | 276,029,970.00 |
| `orders.discount` column | yes, 5 M filled | does not exist |
| Customers named 'CHANGED ON BRANCH' | 1,000 | 0 |
| Parent fingerprint before vs after | | **identical** (columns, indexes, tables, counts, md5 of 1 M customers) |

pgbench on the parent (8 clients, TPC-B-like), average of 5 s samples:

| Phase | 10 GB parent TPS | latency ms | 100 GB parent TPS | latency ms |
|---|---|---|---|---|
| Baseline, no branch | 1,171 | 6.83 | 950 | 8.42 |
| While the branch is created | 1,164 | 6.88 | 976 | 8.20 |
| While the branch runs the migration | 1,177 | 6.80 | 977 | 8.19 |
| 60 s after | 1,171 | 6.84 | 980 | 8.17 |

![pgbench TPS on the parent: 1,171, 1,164, 1,177 and 1,171 on 10 GB; 950, 976, 977 and 980 on 100 GB](img/parent-load.svg)

*The bars stay the same length while the branch is made and used.*

No measurable load on the parent: the changes are within 3%, and on the 100 GB parent TPS went
up, not down. (For the 10 GB run we dropped the first 28 s of baseline, when a stray pgbench
from an aborted first try was still running.)

## 3. Masking

Policy set once on the parent ([METHOD.md](METHOD.md#masking)). Same query everywhere:
`select customer_id, full_name, phone, email, birth_date from customers where customer_id in (2001,2002,2003)`.

| Who, where | full_name | phone | email | birth_date |
|---|---|---|---|---|
| `postgres` on parent | Ben Lee | +1-555-0002001 | user2001@example.com | 1965-06-24 |
| `dev_user` on parent | B****** | XXXXXXXXXX2001 | XXXXXXXX@XXXXXXX.com | 1900-01-01 |
| `postgres` on branch | Ben Lee | +1-555-0002001 | user2001@example.com | 1965-06-24 |
| `dev_user` on branch | B****** | XXXXXXXXXX2001 | XXXXXXXX@XXXXXXX.com | 1900-01-01 |

- The branch kept the extension, the policy, the role and the login. We set nothing on it.
- Same result on the 10 GB and 100 GB branches.
- `postgres` sees real values everywhere: masking never applies to `rds_superuser` or the table owner ([getting started](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/AuroraPostgreSQL.Security.DynamicMasking.GetStarted.html)). Give developers and agents a masked role, not the master user.
- Masking happens at query time. The real values are in the branch's storage.

## 4. Cost, and the old way

![Three ways to a private copy, 11.18 GB / 106.08 GB parent. Branch: create-branch returns in 0.9-1.0 s, available at 89 / 91 s, first query 89 / 92 s. Clone: copy-on-write cluster at 184 / 154 s, then a db.r7g.large writer at 455 / 415 s, first query 457 / 416 s. Snapshot restore: snapshot 272 / 242 s, restored cluster at 154 / 786 s, writer at 404 / 1,057 s, first query 405 / 1,058 s (677 / 1,301 s with the snapshot)](img/flow-1-branch-clone-restore.svg)

*The clone and the restore each wait for a writer instance; the branch has none to wait for.*

Time to a private, queryable copy, same parents, 1 x db.r7g.large for the copies:

| Way | 11.18 GB | 106.08 GB |
|---|---|---|
| **Branch** (API call to first query) | **89-95 s** | **84-92 s** |
| Aurora clone (`--restore-type copy-on-write`) + writer | 457 s | 416 s |
| Restore from an existing snapshot + writer | 405 s | 1,058 s |
| Take a snapshot first | +272 s (677 s total) | +242 s (1,301 s total) |

![Seconds to first query: branch 89 and 92 s, clone 457 and 416 s, restore 405 and 1,058 s, snapshot then restore 677 and 1,301 s](img/time-to-copy.svg)

*Branch bars use the first query of iso-p10 (89.2 s) and iso-p100 (91.7 s).*

Breakdown of the restores: cluster `available` at 154 s (11 GB) and 786 s (106 GB); writer
`available` at 404 s and 1,057 s. For the clone: cluster 184 s and 154 s; writer 455 s and 415 s.
The writer instance is about 4.5 minutes of every old-way number.

Compute each branch used (CloudWatch `ServerlessDatabaseCapacity`, 1-minute averages,
$0.12 per ACU-hour, us-east-2 Aurora Serverless v2 list price):

| Branch | Life | Max ACU | ACU-hours | Compute at list price |
|---|---|---|---|---|
| pr-101 (PR flow, 10 GB) | 3 min | 8 | 0.11 | $0.013 |
| pr-102 (PR flow, 100 GB) | 2 min | 8 | 0.10 | $0.012 |
| agent-1..5 (each) | 3 min | 4 | 0.12-0.13 | $0.015-0.016 |
| iso2-p10 (5 M-row update, then idle) | 23 min | 16 | 2.06 | $0.25 |
| iso-p100 (same, 100 GB) | 7 min | 16 | 1.02 | $0.12 |
| probe (idle, then paused) | 17 min | 4 | 0.66 | $0.08 |

![Compute cost: PR runs $0.012-0.013, agent branches $0.015-0.016, 5 M-row updates $0.12 and $0.25, a restored r7g.large copy for 8 hours $2.21](img/cost-compute.svg)

*Compute only; the restored copy is the "8-hour day" line below. Branch storage was not measured.*

The old way for the same developer, at list price (us-east-2, Aurora Standard):

| | Branch | Snapshot restore or clone |
|---|---|---|
| Compute | ACU-hours used; 0 when paused | db.r7g.large $0.276 an hour, until you delete it |
| Storage | changed data only ([what's new](https://aws.amazon.com/about-aws/whats-new/2026/12/aurora-postgresql-branching-preview/)) | restore: a full copy, $0.10 per GB-month (106 GB = $10.60 a month); clone: changed pages only |
| Branching fee | none in the preview | - |
| Cleanup | TTL deletes it | you must remember |

- A whole PR run cost about 1 cent of compute. A restored copy left on for an 8-hour day costs $2.21 in compute alone.
- **What we could not measure:** the branch's storage. `describe-branches` has no size field, CloudWatch has no `VolumeBytesUsed` per branch, and the bill for 30 December was not out when we finished. The console's Branches tab shows a Size.
- Branches are not for load tests: their compute can differ from production ([choosing](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/aurora-branching-choosing.html)).

## 5. Branch per pull request

| Step | pr-101 (11.18 GB) | pr-102 (106.08 GB) |
|---|---|---|
| Create branch, to first query | 94.9 | 83.8 |
| Migration (table, column, index on `city`, 5,000 rows) | 1.2 | 5.0 |
| Tests (4 checks) | 0.6, 0 fails | 1.1, 0 fails |
| Delete, until `describe-branches` no longer lists it | 81.3 | 43.8 |
| **Total** | **178.0** | **133.8** |

The CI job waits about 1.5 minutes for its database. Deleting does not have to be waited for.

## Cost of this run

About $10 at list price, for about 1 h 45 min (estimate; the bill was not out yet):

| Item | Estimate |
|---|---|
| 2 parent writers (r7g.large + r7g.xlarge), 1.4 h, plus a first pair deleted after 10 min | $1.35 |
| 4 old-way copies (r7g.large), 10-25 min each | $0.25 |
| 11 branches, 4.7 ACU-hours | $0.57 |
| Aurora I/O for loading and indexing 117 GB (Aurora Standard, $0.20 per million) | $5-8 |
| EC2 c7g.xlarge, 5 interface endpoints, 1.7 h | $0.35 |
| Storage and snapshots, under 2 h | under $0.10 |

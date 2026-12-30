# Method

How we measured Aurora PostgreSQL database branching (preview) on 30 December 2026, and how to
repeat it. All data is synthetic. Scripts are in [scripts/](scripts/).

## Test bed

| Part | What |
|---|---|
| Region | us-east-2, US East (Ohio): one of the three preview Regions ([user guide](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/aurora-branching.html)) |
| Network | New VPC, two private subnets, no internet gateway, no NAT |
| Endpoints | Interface: `ssm`, `ssmmessages`, `ec2messages`, `rds` (branch API calls from the client), `secretsmanager`. Gateway: `s3` |
| S3 bucket | 1 private bucket made by `00-infra-up.sh` (public access blocked, tagged): holds the AWS CLI zip, SSM command output and results |
| Load client | 1 x c7g.xlarge, Amazon Linux 2023, psql and pgbench 17.12, AWS CLI 2.44.10, reached only by SSM Run Command |
| Parent "10 GB" | Aurora PostgreSQL 17.12, 1 x db.r7g.large writer, Aurora Standard storage |
| Parent "100 GB" | Aurora PostgreSQL 17.12, 1 x db.r7g.xlarge writer (bigger only to load faster) |
| Branches | Aurora managed serverless, `MaxCapacity` 4 to 16 ACU, `SecondsUntilAutoPause=300`, TTL 1-2 h |
| Old way | Snapshot restore and Aurora clone, each with 1 x db.r7g.large writer |
| Tag | `Project=ktws-live-aws009` on everything |

**Encryption.** Create the parent **without** `--storage-encrypted`. It is then encrypted with an
AWS owned key (`StorageEncryptionType=sse-rds`). A cluster encrypted with `aws/rds` or a customer
managed key cannot be branched in the preview (see [README](README.md#gotchas)).

## Data

`retail` database, built by [scripts/10-load-parent.sh](scripts/10-load-parent.sh) with
`generate_series`:

| Table | 10 GB parent | 100 GB parent | Columns |
|---|---|---|---|
| `customers` | 2,000,000 | 10,000,000 | fake PII: `full_name`, `phone` (+1-555-...), `email` (@example.com), `birth_date`, `city` |
| `orders` | 78.0 M | 750.0 M | `order_id`, `customer_id`, `store_id`, `order_ts`, `total`, `channel`, `item_count`, `note` |
| Database size | 11.18 GB | 106.08 GB | `pg_database_size('retail')`, primary keys included |

A separate `bench` database (pgbench scale 50, about 0.75 GB) gives the load on the parent.

## Masking

[scripts/15-masking-setup.sh](scripts/15-masking-setup.sh) runs once on the parent:
`CREATE EXTENSION pg_columnmask`, a role `dev_role`, a login `dev_user`, and one policy
([dynamic masking](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/AuroraPostgreSQL.Security.DynamicMasking.html),
[built-in functions](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/AuroraPostgreSQL.Security.DynamicMasking.PredefinedMaskingFunctions.html)):

```sql
CALL pgcolumnmask.create_masking_policy(
  'customers_pii_dev', 'public.customers',
  JSON_BUILD_OBJECT(
    'full_name', 'pgcolumnmask.mask_text(full_name, ''*'', 1, 0)',
    'phone',     'pgcolumnmask.mask_text(phone, ''X'', 0, 4)',
    'email',     'pgcolumnmask.mask_email(email)',
    'birth_date','public.mask_birth_date(birth_date)')::JSONB,
  ARRAY['dev_role'], 100);
```

Nothing is set on the branches. We then run the same `SELECT` as `postgres` and as `dev_user`,
on the parent and on a branch.

## Tests

| # | Script | What it does |
|---|---|---|
| 1 | [lib-client.sh](scripts/lib-client.sh) `create_branch` | `aws rds create-branch`, then every 2 s: `describe-branches` and `psql -c 'select 1'` on the branch endpoint. Records seconds from the API call to: API return, `available`, first connect, first query (a 100,000-row range sum on `orders`) |
| 2 | [30-branch-tests.sh](scripts/30-branch-tests.sh) | pgbench on the parent (8 clients, TPC-B-like, 5 s progress) for 120 s, then a branch is created, then a migration runs on the branch, then 60 s more. A fingerprint of the parent (columns, indexes, tables, a 6 M-row count and sum, an md5 of 1 M customers) is taken before and after |
| 3 | same script | The masking check above |
| 4 | [50-old-way.sh](scripts/50-old-way.sh) | Snapshot -> `restore-db-cluster-from-snapshot` -> `create-db-instance`, and an Aurora clone (`restore-db-cluster-to-point-in-time --restore-type copy-on-write`) -> `create-db-instance`, both timed to the first query. [60-branch-acu.sh](scripts/60-branch-acu.sh) reads each branch's ACU use from CloudWatch |
| 5 | [40-pr-flow.sh](scripts/40-pr-flow.sh) | Create branch `pr-N` -> migration (new table, new column, new index, 5,000 rows) -> 4 checks -> `delete-branch`, timed end to end |
| extra | [45-parallel.sh](scripts/45-parallel.sh) | 5 branches at once ("one per agent"), then all deleted |

The migration on the branch in test 2:

```sql
ALTER TABLE customers ADD COLUMN tier text DEFAULT 'basic';
CREATE INDEX customers_email_idx ON customers(email);
ALTER TABLE orders ADD COLUMN discount numeric(10,2);
UPDATE orders SET discount = round(total*0.1,2) WHERE order_id <= O0 + 5000000;   -- 5 M rows
DELETE FROM orders WHERE order_id BETWEEN O0 + 5000001 AND O0 + 6000000;          -- 1 M rows
UPDATE customers SET full_name = 'CHANGED ON BRANCH' WHERE customer_id <= 1000;
CREATE TABLE promo_skus (sku text primary key, store_id int, reason text);
```

`O0` is `min(order_id) - 1`. In our run the first load chunks failed (an `int` overflow, fixed
in the script), so order ids start at 2,146,000,001. The tests use ids relative to `O0`, so
they work either way.

## Repeat it

Step by step: [RERUN.md](RERUN.md). Cleanup: [CLEANUP.md](CLEANUP.md).

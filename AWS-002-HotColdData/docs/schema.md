# Schema

All SQL is generated from `hcd/tables.py` by `hcd/sql.py`. All data is synthetic.

## Columns

Each table has its business columns, then the same meta columns, in this order (append only,
see [gotchas](gotchas.md)):

| Column | Type | From | Meaning |
|---|---|---|---|
| business columns | | provider | see below |
| `version` | bigint | provider | increases with every change of any row in the table |
| `deleted` | boolean | provider | the last version of a deleted row |
| `deleted_at` | timestamptz | Aurora | the source change time of the delete |
| `load_time` | timestamptz | Aurora | when the puller wrote the row |
| `data_class` | text | provider | always `synthetic` (a CHECK constraint) |

`sales_txn` (invoice lines): `company`, `invoice_no`, `line_no` (key), `sale_date` (business date),
`store_code`, `sku`, `qty`, `amount`, `currency`, `changed_at`.

`stock_txn` (stock movements): `company`, `warehouse`, `movement_no`, `line_no` (key), `move_date`
(business date), `sku`, `move_type`, `qty`, `changed_at`.

The primary key is the business key **plus** the business date (PostgreSQL needs the partition
key in it). The lake MERGE uses the same columns.

## Schemas

| Object | What |
|---|---|
| `hot.<t>` | partitioned by business date; partitions `hot.<t>_pYYYYMMDD`, made by `etl.ensure_partitions` |
| `lake.<t>` | Aurora: foreign table on the S3 Tables table (`aurora_analytics_server`). Local: plain table |
| `etl.watermark` | per table: `last_version`, `hot_from` (the tier boundary), `last_run`, `locked_by`, `locked_until` |
| `etl.run_log` | one row per run and table: counts, watermark before and after, partitions, note |
| `etl.<t>_late` | changes to rows older than `hot_from`, waiting for the tier move |
| `etl.ensure_partitions(t, from, to)` | makes missing day partitions; `SECURITY DEFINER` so `hcd_owner` owns them |
| `rpt.<t>` | `hot.<t>` (days `>= hot_from`) UNION ALL `lake.<t>` (days `< hot_from`), deletes hidden |
| `rpt.data_freshness` | per table: data as of, Aurora holds from, last version |

## Roles

| Role | Login | Used by | Can |
|---|---|---|---|
| `hcd_owner` | no | owns every object | everything on the `hcd` objects |
| `etl_puller` | IAM auth | puller Lambda | member of `hcd_owner` |
| `tier_mover` | IAM auth | Glue job | member of `hcd_owner` |
| `rpt_reader` | IAM auth | reader Lambda | `SELECT` on `hot`, `etl`, `rpt`, `lake` |

No role has a password. The admin user's password is in Secrets Manager and only used by the
RDS Data API during `hcd.aws setup`.

## The lake (S3 Tables)

| Item | Value |
|---|---|
| Table bucket | `hcd-lake` |
| Namespace | `history` |
| Tables | `sales_txn`, `stock_txn` (Iceberg) |
| Partitioning | `day(<business date>)` |
| Written by | `hcd.aws setup` (history seed, PyIceberg) and the Glue job (Iceberg MERGE) |
| Read by | Aurora reader (lake queries), the Glue job |

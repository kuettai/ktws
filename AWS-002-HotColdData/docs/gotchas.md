# Gotchas: S3 Tables and Iceberg

Three traps from the proof of concept behind this workshop. Each one cost real time. Each has a
guard in the code and a test.

## 1. The S3 Tables Iceberg REST endpoint rejects column reorders

**What happens:** a schema update that moves a column (PyIceberg `update_schema().move_after(...)`,
`move_first(...)`, or Spark `ALTER TABLE ... ALTER COLUMN ... AFTER ...`) is refused by the
S3 Tables Iceberg REST endpoint. Iceberg itself allows reorders; this endpoint does not.

**What to do:** treat the column order as **append only**. New columns go at the end of
`all_cols()` in `hcd/tables.py`. If you want a nicer order for readers, put it in the view
(`rpt.<table>` lists the columns by name), not in the table.

**Guard:** `tests/test_sql.py::test_lake_columns_are_append_only` fails if a column is moved or removed.

## 2. A schema change in CloudFormation replaces the table, and its data

**What happens:** the lake tables are created by `AWS::S3Tables::Table` resources with an
`IcebergMetadata` schema (`infra/lib/hcd-stack.ts`). Change that schema and deploy, and
CloudFormation **replaces** the table: a new empty table, the old one and its data deleted.

**What to do:** the CDK schema is the table's **first** schema only. Leave it as it is. Add later
columns **in place**, with an Iceberg schema update on the live table:

```python
from hcd.lake import evolve_in_place
evolve_in_place(catalog.load_table(("history", "sales_txn")), "sales_txn")   # adds missing columns at the end
```

Then add the same columns to `hot.<table>` and to the foreign table `lake.<table>` with
`ALTER TABLE ... ADD COLUMN`.

**Guard:** `tests/test_lake.py::test_new_columns_are_added_in_place_at_the_end`. A comment at the
table resource in `hcd-stack.ts` says not to change it.

## 3. PyIceberg needs the `pyiceberg-core` extra for a day-partitioned write

**What happens:** the lake tables are partitioned by `day(<business date>)`. Appending to such a
table with plain `pyiceberg[pyarrow]` fails: the partition transform is implemented in
`pyiceberg-core`, a separate package.

**What to do:** install `pyiceberg[pyarrow,pyiceberg-core]`. It is in `pyproject.toml` (the `lake`
extra and the dev group), so `uv sync` gets it.

**Guard:** `tests/test_lake.py::test_seed_a_day_partitioned_table` writes to a day-partitioned table.

## Also worth knowing

- **The `s3tables` interface endpoint is needed** when Aurora is in private subnets with no NAT: Aurora calls the S3 Tables API (`GetTable`) from inside the VPC; the S3 gateway endpoint only covers the data files. Without it, lake queries time out. The Glue job uses the same endpoint for the Iceberg REST catalog.
- **Spark cannot read PyIceberg's booleans with the vectorized reader.** PyIceberg writes Parquet booleans with RLE encoding; Iceberg's vectorized Spark reader stops with `Cannot support vectorized reads for column [deleted] ... with encoding RLE`. The Glue job sets `spark.sql.iceberg.vectorization.enabled=false` (`infra/lib/hcd-stack.ts`). Aurora's lake queries read the same files without trouble.
- **A deleted table bucket's name** stays reserved for a few minutes; a deploy right after `cdk destroy` can fail with `409`. Wait and retry.

# M03 — Move to S3 Tables (90m)

## Objectives
- Pick exactly the day partitions that are older than the hot window.
- Move a day safely: merge into the lake, verify every row, then drop it and move the boundary in one transaction.
- Read the Glue job and run it on AWS.
- Know the three S3 Tables / Iceberg gotchas before they cost you an afternoon.

![M03 data flow on AWS. EventBridge Scheduler at 02:00 or hcd.aws tier-move starts the Glue Spark job hcd-tier-move (2 x G.1X, one run at a time) in the private subnet. 1: it reads one day older than T-7 from the Aurora writer over JDBC. 2: Iceberg MERGE into S3 Tables through the s3tables endpoint. 3: verify every row. 4: only then drop the day in Aurora, move hot_from one day and recreate the view. Tested: about 2-3 minutes a run](../img/flow-3-tier-move.svg)

*The tier move on AWS: merge, verify, then drop, one day at a time.*

## 1. The steps, in order

Read the docstring of `tiering/hcd/tier.py`. Per table, under the run lock:

```mermaid
flowchart TD
  L["take the table's run lock"] --> P["list day partitions older than the hot window, oldest first"]
  P --> M["MERGE the day into the lake<br/>(higher version wins)"]
  M --> V{"every row in the lake<br/>with an equal or higher version?"}
  V -- no --> K["stop: keep the partition, fail the run"]
  V -- yes --> T["ONE transaction:<br/>detach + drop the partition<br/>hot_from = next day<br/>recreate rpt.&lt;table&gt;<br/>write etl.run_log"]
  T --> P
  P -- none left --> LT["merge etl.&lt;table&gt;_late into the lake, verify, empty it"]
  LT --> U["free the lock"]
```

Why this order is safe: if the job dies after the MERGE and before the drop, the rows are in both
places, but the view still reads that day from Aurora only (the boundary did not move). The next
run's MERGE changes nothing, the verify passes, and the drop happens then. No row is lost or
counted twice.

## 2. Your turn: which partitions move

Open `tiering/hcd/plan.py`, function `partitions_to_move(names, today, hot_days)`. Keep only the
partitions whose day is **before** `hot_from(today, hot_days)`, oldest first. Use `partition_day()`.

```bash
cd tiering
uv run pytest tests/test_plan.py -k move -q
cd ..
```

The test gives a future partition (31 December) too: it must never move.

## 3. Run it locally

You loaded 9 days into the hot tier in M02 (7 hot days + 2 extra old days). From `solutions/tiering`:

```bash
cd solutions/tiering
uv run python -m hcd.local tier-move       # moves the 2 old days of each table
uv run python -m hcd.local tier-move       # again: moves nothing, applies nothing
uv run python -m hcd.local sql "SELECT run_id, table_name, rows_read, partitions, note FROM etl.run_log WHERE kind = 'tier'"
uv run python -m hcd.local sql "SELECT table_name, hot_from FROM etl.watermark"
```

Each moved partition says `lake verified n/n`. `hot_from` moved 2 days forward.

Pretend a day has passed:

```bash
uv run python -m hcd.local tier-move --today <tomorrow, YYYY-MM-DD>
cd ../..
```

One more day moves. That is what the nightly schedule does at 02:00.

## 4. Read the Glue job

Open `solutions/tiering/glue/tier_move.py`. It is the same steps as `hcd/tier.py`, with two changes:

| Local (`hcd/tier.py`) | Glue (`glue/tier_move.py`) |
|---|---|
| reads the partition with SQL | reads it over JDBC into a Spark DataFrame |
| `MERGE` into `lake.<t>`, a PostgreSQL table | Iceberg `MERGE` into `lake.history.<t>` through the S3 Tables Iceberg REST catalog |
| password in the local URL | IAM database auth token as `tier_mover` |

Both import the same `hcd.plan` and `hcd.sql`: `scripts/build.py` zips the package and the stack
passes it as `--extra-py-files`. The MERGE text comes from `lake_merge_sql(spark=True)`:

```sql
MERGE INTO lake.history.sales_txn t USING src s
  ON t.company = s.company AND t.invoice_no = s.invoice_no AND t.line_no = s.line_no AND t.sale_date = s.sale_date
WHEN MATCHED AND s.version > t.version THEN UPDATE SET *
WHEN NOT MATCHED THEN INSERT *
```

Find in `infra/lib/hcd-stack.ts`: `maxConcurrentRuns: 1` (one Glue run at a time) and the Spark
`--conf` for the `lake` catalog.

## 5. On AWS: run the tier move

The stack's nightly schedule is disabled, so run the job now:

```bash
cd solutions/tiering
uv run python -m hcd.aws --region <region> tier-move    # about 2-3 minutes as tested, mostly Spark start-up
cd ../..
```

It prints the Glue state and the rows of `etl.run_log` for this run. Then look in the console:

- **AWS Glue → ETL jobs → hcd-tier-move → Runs**: the log has one JSON line per moved partition.
- **Amazon S3 → Table buckets → hcd-lake → history**: the two tables and their snapshots.

## 6. The gotchas

Read [docs/gotchas.md](../docs/gotchas.md) now (5 minutes). In short:

1. **The S3 Tables Iceberg REST endpoint rejects column reorders.** New columns go at the end. `tests/test_sql.py::test_lake_columns_are_append_only` guards the column order.
2. **A schema change in the CloudFormation table resource replaces the table** (its data is gone). The CDK schema is the first schema only; later columns are added in place (`hcd/lake.py`, `evolve_in_place`).
3. **PyIceberg needs the `pyiceberg-core` extra** to write a table partitioned by `day(...)`.

## Check

- [ ] `test_plan.py -k move` passes in `tiering/`.
- [ ] Locally, the second tier move moves nothing.
- [ ] On AWS, the run log shows `lake verified n/n` for each moved partition.

<details>
<summary>Suggested answer: partitions_to_move</summary>

```python
cutoff = hot_from(today, hot_days)
old = [(partition_day(n), n) for n in names if partition_day(n) < cutoff]
return [n for _, n in sorted(old)]
```

</details>

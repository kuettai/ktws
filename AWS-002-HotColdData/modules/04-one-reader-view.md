# M04 — One reader view (60m)

## Objectives
- Query S3 Tables from Aurora PostgreSQL with lake queries (foreign tables).
- Build one view per table: Aurora's hot days UNION ALL the lake's history.
- Prove with `EXPLAIN` that an old day never reads Aurora's partitions.
- Check the views against the expected answer.

![M04 data flow on AWS. hcd.aws reader invokes the reader Lambda, which runs read-only SQL as rpt_reader on the Aurora reader. 1: the SQL names rpt.table. 2: the view reads hot.table for days on or after hot_from. 3: UNION ALL lake.table, a foreign table. 4: the reader runs a lake query on the S3 Tables Iceberg table through the s3tables endpoint](../img/flow-4-reader-view.svg)

*One name for users: the view joins both tiers on the Aurora reader.*

## 1. How Aurora reads the lake

Aurora PostgreSQL 17.11+ and 18.6+ can query Iceberg tables in S3 Tables directly. The stack turns
it on in three places; find each in `infra/lib/hcd-stack.ts`:

| What | Where |
|---|---|
| cluster parameter `aurora_analytics.enabled = 1` | `ClusterParams` |
| an IAM role for the `AuroraAnalytics` feature, read-only on the table bucket | `AuroraLakeRole`, `AssociatedRoles` |
| an `s3tables` interface endpoint (private subnets, no NAT) | `Ep-s3tables` |

Then `hcd.aws setup` made one foreign table per lake table (`setup_statements(aurora=True)`):

```sql
CREATE EXTENSION IF NOT EXISTS aurora_analytics;
CREATE FOREIGN TABLE lake.sales_txn ( ...same columns... )
  SERVER aurora_analytics_server OPTIONS (location '<S3 Tables table ARN>');
```

The ARN comes from the stack outputs at run time; it is not written in the code. Locally,
`lake.sales_txn` is a plain table with the same columns, so the view is the same SQL.

## 2. Your turn: the view

Open `tiering/hcd/sql.py`, function `view_sql(t, hot_from)`. The TODO shows the shape. Three rules:

1. The boundary is a **literal date** (`DATE '2026-12-24'`), not a subquery on `etl.watermark`. The planner then knows at plan time which side can match, and skips the other.
2. Aurora side: `>= boundary`. Lake side: `< boundary`. A row that is in both places during a move is counted once, from Aurora.
3. `AND NOT deleted` on both sides: readers never see soft-deleted rows.

```bash
cd tiering
uv run pytest -q                                   # now everything passes
cd ..
```

The tier move rewrites the view with the new boundary **in the same transaction** as the drop.

## 3. Use your own code end to end, locally

Your `tiering/` is now complete. Run the whole flow on a clean database with your code:

```bash
cd tiering
uv run python -m hcd.local reset           # drops the lab schemas (local only) and this folder's provider state
uv run python -m hcd.local setup
uv run python -m hcd.local pull
uv run python -m hcd.local advance
uv run python -m hcd.local pull
uv run python -m hcd.local tier-move
uv run python -m hcd.local check
```

`check` compares, per business date, the live rows and the sum of the amount in `rpt.<table>`
with what the generator says must be there. Both tables must say `OK`.

## 4. Pruning with EXPLAIN

```bash
uv run python -m hcd.local sql "SELECT tier, count(*) FROM rpt.sales_txn GROUP BY 1"
uv run python -m hcd.local sql "EXPLAIN SELECT count(*) FROM rpt.sales_txn WHERE sale_date = DATE '<a day 2 weeks ago>'"
uv run python -m hcd.local sql "EXPLAIN SELECT count(*) FROM rpt.sales_txn WHERE sale_date = DATE '<today>'"
cd ..
```

The old day's plan scans only `lake.sales_txn`: no `hot.*` partition at all. Today's plan scans
one Aurora partition, `hot.sales_txn_p<today>`. It still lists the lake side, with the filter
`sale_date < <boundary> AND sale_date = <today>`: that can match nothing, so it returns at once
(locally an index lookup; on Aurora the lake side shows `EMPTY_RESULT`). Try a range across the
boundary: both sides, still only the days asked for.

## 5. On AWS: the same queries on the reader instance

The reader Lambda runs read-only SQL on Aurora's **reader** endpoint as `rpt_reader`. It stands in
for a BI tool.

```bash
cd solutions/tiering
uv run python -m hcd.aws --region <region> reader "SELECT tier, count(*) FROM rpt.sales_txn GROUP BY 1"
uv run python -m hcd.aws --region <region> reader "SELECT * FROM rpt.data_freshness"
uv run python -m hcd.aws --region <region> check
cd ../..
```

The output says `reader=True`: the replica answered, and it read the lake itself. The writer was
not used. A first lake query can take a few seconds while the reader scales up.

## Check

- [ ] `uv run pytest` passes in `tiering/`.
- [ ] `hcd.local check` says `OK` for both tables, with your code.
- [ ] `EXPLAIN` for an old day shows only the lake.

<details>
<summary>Suggested answer: view_sql</summary>

```python
return (f"CREATE OR REPLACE VIEW rpt.{t} AS\n"
        f"SELECT {cols}, 'aurora'::text AS tier FROM hot.{t} WHERE {b} >= DATE '{hf}' AND NOT deleted\n"
        f"UNION ALL\n"
        f"SELECT {cols}, 'lake'::text AS tier FROM lake.{t} WHERE {b} < DATE '{hf}' AND NOT deleted")
```

`hf` is built with `date.fromisoformat()`, so only a real date can get into the SQL text.

</details>

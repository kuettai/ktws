# M02 — Aurora hot tier (90m)

## Objectives
- Start the AWS deploy (it runs while you work locally).
- Keep the hot days in a table with **one partition per day**.
- Load changes with a watermark, a run lock and a `MERGE` that only takes a higher version.
- See soft deletes and late changes land where they should.

![M02 data flow inside the Aurora writer, one transaction. 1: check the run lock is still ours, then COPY the gzip CSV pages into stg. 2: keep the latest version per key in src. 3: MERGE rows on or after hot_from into hot.table, one partition per day. 4: MERGE older rows into etl.table_late for the nightly job. 5: move the watermark, free the lock, write etl.run_log](../img/flow-2-hot-tier.svg)

*One load: all five steps commit together or not at all.*

## 1. Start the deploy first (10 minutes of typing, about 17 of waiting)

Deploy the **reference** code now; you check your own code locally, and the stack does not change
when you finish your TODOs.

```bash
python3 scripts/build.py --src solutions/tiering   # Lambda bundle, Glue files, build/spec.json
cd infra && npm install
npx cdk bootstrap                                  # once per account and region
npx cdk deploy --require-approval never            # about 17 minutes as tested, Aurora is most of it
cd ..
```

```powershell
py scripts/build.py --src solutions/tiering
cd infra; npm install
npx cdk bootstrap
npx cdk deploy --require-approval never
cd ..
```

Another Aurora version from your [region check](../prereqs.md#check-your-region)? Add
`-c engineVersion=17.11` to `cdk deploy`. Leave this terminal running and open a second one in the
workshop folder.

While it runs, read `infra/lib/hcd-stack.ts` from the top. Find: the VPC with **no NAT gateway**,
the Aurora cluster with `iamAuthentication: true` and the `AuroraAnalytics` role, the two schedules
created `DISABLED`.

## 2. The hot table

Every table in `hot` is range-partitioned by its business date, one partition per day, made ahead
of time by `etl.ensure_partitions`. Read `setup_statements()` in `tiering/hcd/sql.py`:

```sql
CREATE TABLE hot.sales_txn ( ... , PRIMARY KEY (company, invoice_no, line_no, sale_date))
  PARTITION BY RANGE (sale_date);
-- one partition per day: hot.sales_txn_p20261230 FOR VALUES FROM ('2026-12-30') TO ('2026-12-31')
```

Why one partition per day:

- Moving a day to the lake is `DETACH` + `DROP` of one partition: no big `DELETE`, no bloat, no vacuum.
- A query for one day reads one partition.
- The business date is part of the primary key, because PostgreSQL needs the partition key in it.

## 3. Your turn: the MERGE rule

Open `tiering/hcd/sql.py`, function `merge_sql`. The TODO says: when a key already exists, update
it **only when the incoming version is higher**. Replace `matched = "TRUE"`.

```bash
cd tiering
uv run pytest tests/test_sql.py -k merge -q
```

Also read the rest of `merge_sql`: a delete sets `deleted = true` and `deleted_at`, and the row stays.

## 4. Run the puller locally

PostgreSQL 17 in Docker stands in for Aurora (`MERGE ... RETURNING merge_action()` needs 17+).
Your M04 TODO (`view_sql`) is still open, so run this part with the reference code:

```bash
docker compose up -d                       # from the workshop folder
cd solutions/tiering
uv run python -m hcd.local setup           # schema, watermark, lake seed, views
uv run python -m hcd.local pull            # first load: the hot days + 2 extra old days
```

Read one `load` line. `rows_read` came from the provider; `inserted` went into `hot.*`;
`late_rows` went to `etl.<table>_late` (rows from before the boundary, more in M03).

Now three experiments:

```bash
uv run python -m hcd.local pull --replay-from 0     # ask for EVERYTHING again
uv run python -m hcd.local advance                  # the provider makes inserts, updates, deletes
uv run python -m hcd.local pull
uv run python -m hcd.local sql "SELECT table_name, last_version, hot_from, locked_by FROM etl.watermark"
uv run python -m hcd.local sql "SELECT count(*) FILTER (WHERE deleted) AS soft_deleted, count(*) FROM hot.sales_txn"
```

1. The replay reads every row again and changes **nothing** in `hot.*` (`inserted 0, updated 0`). `late_rows` is large: the old days are parked for the lake, and M03's tier move finds them already there.
2. After `advance`, the pull shows a few inserts, updates and deletes, and many `unchanged` (the margin re-read).
3. Deleted rows are still in `hot.sales_txn`, with `deleted = true`.

## 5. The run lock

The puller and the tier move share one lock per table: `etl.watermark.locked_by` with a lease,
`locked_until`. Read `begin()` in `hcd/pull.py`: the `UPDATE ... WHERE locked_by IS NULL OR
locked_until < now()` takes the lock only if it is free or expired. `load()` frees it in the
**same transaction** that moves the watermark. A crashed run frees it when the lease ends.

## 6. Run the full local tests

```bash
HCD_PG_URL=postgresql://postgres:workshop@127.0.0.1:55432/hcd uv run pytest -q
cd ../..
```

```powershell
$env:HCD_PG_URL = "postgresql://postgres:workshop@127.0.0.1:55432/hcd"; uv run pytest -q
cd ../..
```

## 7. On AWS: set up and first load

When `cdk deploy` has finished:

```bash
cd solutions/tiering
uv run python -m hcd.aws --region <region> setup     # provider state, Aurora schema, lake seed
uv run python -m hcd.aws --region <region> pull      # Step Functions: submit, poll, fetch, load
cd ../..
```

`setup` uses the RDS Data API with the admin secret **by ARN**: the password is never printed.
The Lambdas sign in to Aurora with IAM database authentication: no passwords at all.

Open **Step Functions** in the console, the puller state machine, and look at the last run:
the Map runs one branch per table, and each branch waits in `WaitJob` until the provider's job is
`FINISHED`.

## Check

- [ ] `test_sql.py -k merge` passes in `tiering/`.
- [ ] Locally, a replay reports `inserted 0, updated 0`.
- [ ] On AWS, `hcd.aws pull` prints `SUCCEEDED` with a result for both tables.

<details>
<summary>Suggested answer: the MERGE condition</summary>

`matched = "s.version > t.version"`. With `TRUE`, an older row from an overlap or a replay would
overwrite a newer one.

</details>

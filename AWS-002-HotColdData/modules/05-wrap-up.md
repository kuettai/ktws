# M05 — Wrap-up and cleanup (45m)

## Objectives
- Know what to add before this design runs in production.
- Stop paying: stop Aurora when idle, and delete everything at the end.

## 1. What you built

| Rule | Where | Test |
|---|---|---|
| Pull from `watermark - margin`, latest version per key | `plan.py`, `pull.py` | `test_plan.py` |
| `MERGE`: a key changes only for a higher version; soft deletes | `sql.merge_sql` | `test_sql.py`, `test_local_flow.py` |
| One run per table (lock with a lease) | `pull.begin`, `tier.take_lock` | `test_one_run_per_table` |
| Move: merge, verify, then drop + boundary in one transaction | `tier.py`, `glue/tier_move.py` | `test_tier_move_...` |
| One view, literal boundary, deletes hidden | `sql.view_sql` | `test_view_...`, `hcd.local check` |
| Lake columns: append only, evolve in place | `tables.all_cols`, `lake.evolve_in_place` | `test_lake.py` |

## 2. Before production

1. **Late changes to cold rows** show their old version in `rpt.*` until the next tier move (up to a day). If that is too long, run the tier move more often, or add a third branch to the view for `etl.<t>_late`.
2. **`DETACH PARTITION` takes a short exclusive lock** on the parent table. Long reports at 02:00 can wait or be cancelled on the replica. Next step: `DETACH PARTITION ... CONCURRENTLY`.
3. **The Glue job's TLS to Aurora** uses `sslmode=require`: encrypted, but it does not check the server certificate. Ship the RDS CA bundle to the job and use `verify-full`.
4. **Alarms:** puller lag (`now() - max(changed_at)`), failed runs in `etl.run_log`, a verify mismatch, a lock older than its lease.
5. **The real source:** the mock stands in for the ERP API. A real one needs egress (a NAT gateway or a private link from the vendor) and its credentials in Secrets Manager.
6. **More tables:** add them to `tables.py`; for many tables, put RDS Proxy in front of the writer.
7. **Turn on deletion protection** on the cluster (`deletionProtection: true`).

## 3. Discuss (10 minutes)

1. Your window was 7 days. What decides the right number for your data?
2. Where else would "higher version wins" save you from a bad replay?
3. Who reads your cold data, and would they notice it moved?

## 4. Cleanup

**Stop Aurora when you are not using it** (lunch, overnight, between sessions). Compute stops;
storage still costs a little. AWS starts a stopped cluster again after 7 days.

```bash
aws rds stop-db-cluster --db-cluster-identifier hcd-aurora --region <region>
aws rds start-db-cluster --db-cluster-identifier hcd-aurora --region <region>     # when you come back
```

**At the end, delete everything:**

```bash
cd infra
npx cdk destroy --all
cd ..
docker compose down -v                    # the local database and its data
```

```powershell
cd infra
npx cdk destroy --all
cd ..
docker compose down -v
```

There is no undo: the lake tables and the Aurora cluster are deleted with no final snapshot. Then
check that nothing is left:

```bash
aws cloudformation describe-stacks --stack-name HcdStack --region <region>     # "does not exist"
aws rds describe-db-clusters --db-cluster-identifier hcd-aurora --region <region>   # "not found"
```

Left on purpose, see [docs/cost-and-cleanup.md](../docs/cost-and-cleanup.md): the `CDKToolkit`
bootstrap stack, Glue log streams, one small log group of CDK's bucket-emptying helper, and the
admin secret in its scheduled-deletion window.

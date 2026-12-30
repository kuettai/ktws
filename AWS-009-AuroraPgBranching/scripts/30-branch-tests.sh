#!/usr/bin/env bash
# Runs ON the load client. Tests 1, 2 and 3 against one parent cluster:
#   1. time to branch (API call -> available -> first connect -> first query)
#   2. isolation: migration + bulk changes on the branch; parent fingerprint before/after;
#      pgbench on the parent the whole time (baseline, during create, during migration)
#   3. masking: the same SELECT as dev_user and as postgres, on parent and branch
# Env: CLUSTER, BRANCH (name), MAXACU, BASE_S (pgbench baseline seconds, default 120)
set -euo pipefail
source /tmp/lib-client.sh
: "${BASE_S:=120}"
P=$(cluster_host "$CLUSTER"); W=/tmp/$BRANCH; mkdir -p "$W"
# order ids may not start at 1 (an earlier load skipped ids); test ranges are relative to O0
O0=$(psql -h "$P" -Atqc "select min(order_id)-1 from orders")
fp() {  # fingerprint of the parent's data and schema
  psql -h "$P" -Atq -v o0="$O0" <<'SQL'
select 'cols', string_agg(table_name||'.'||column_name||':'||data_type, ',' order by table_name, ordinal_position)
  from information_schema.columns where table_schema='public' and table_name in ('customers','orders');
select 'idx', string_agg(indexname, ',' order by indexname) from pg_indexes where schemaname='public';
select 'tables', string_agg(tablename, ',' order by tablename) from pg_tables where schemaname='public';
select 'orders_1_6M', count(*), sum(total) from orders where order_id <= (:o0)::bigint + 6000000;
select 'cust_1_1M_md5', md5(string_agg(full_name||phone||email, '' order by customer_id)) from customers where customer_id <= 1000000;
SQL
}
fp > "$W/fp-before.txt"
# pgbench on the parent: TPC-B-like, 8 clients, progress every 5 s with epoch timestamps.
pgbench -h "$P" -c 8 -j 4 -T 3600 -P 5 --progress-timestamp bench > "$W/pgbench.out" 2> "$W/pgbench.prog" &
PGB=$!; trap 'kill -TERM $PGB 2>/dev/null || true' EXIT
mark() { echo "$1 $(now)" >> "$W/marks.txt"; }
mark baseline_start; sleep "$BASE_S"
mark create_start
create_branch "$CLUSTER" "$BRANCH" > "$W/t-branch.json"; cat "$W/t-branch.json"   # no pipe: B_HOST must stay in this shell
mark create_end
B=$B_HOST
q() { local t0; t0=$(now); psql -h "$B" -v ON_ERROR_STOP=1 -Atqc "$1" >/dev/null; echo "{\"step\":\"$2\",\"s\":$(since "$t0")}"; }
mark migrate_start
{
q "ALTER TABLE customers ADD COLUMN tier text DEFAULT 'basic'" add_column_default
q "CREATE INDEX customers_email_idx ON customers(email)" create_index_customers_email
q "ALTER TABLE orders ADD COLUMN discount numeric(10,2)" add_column_orders
q "UPDATE orders SET discount = round(total*0.1,2) WHERE order_id <= $((O0+5000000))" update_5M_orders
q "DELETE FROM orders WHERE order_id BETWEEN $((O0+5000001)) AND $((O0+6000000))" delete_1M_orders
q "UPDATE customers SET full_name = 'CHANGED ON BRANCH' WHERE customer_id <= 1000" update_1k_customers
q "CREATE TABLE promo_skus (sku text primary key, store_id int, reason text)" create_table
} | tee "$W/t-migrate.json"
mark migrate_end
sleep 60; mark after_end
kill -TERM $PGB 2>/dev/null || true; wait $PGB 2>/dev/null || true
fp > "$W/fp-after.txt"
echo "--- branch after migration"
psql -h "$B" -Atc "select 'orders_1_6M', count(*), sum(total), count(discount) from orders where order_id <= $((O0+6000000))" \
                -c "select 'customers_changed', count(*) from customers where full_name='CHANGED ON BRANCH'"
echo "--- parent same queries"
psql -h "$P" -Atc "select 'orders_1_6M', count(*), sum(total) from orders where order_id <= $((O0+6000000))" \
                -c "select 'customers_changed', count(*) from customers where full_name='CHANGED ON BRANCH'" \
                -c "select 'parent_has_discount_col', count(*) from information_schema.columns where table_name='orders' and column_name='discount'"
if diff "$W/fp-before.txt" "$W/fp-after.txt"; then echo "ISOLATION: parent fingerprint unchanged"; else echo "ISOLATION: PARENT CHANGED"; fi
# pgbench windows: average TPS and latency per phase
awk -v m="$W/marks.txt" 'BEGIN{while((getline ln < m)>0){split(ln,a," ");t[a[1]]=a[2]}}
  /progress:/ {ts=$2; tps=$4; lat=$7;
    ph = ts<t["create_start"] ? "baseline" : ts<t["create_end"] ? "during_create" : ts<t["migrate_start"] ? "between" : ts<t["migrate_end"] ? "during_migrate" : "after";
    n[ph]++; s[ph]+=tps; lt[ph]+=lat}
  END{for(p in n) printf "{\"phase\":\"%s\",\"samples\":%d,\"tps\":%.0f,\"lat_ms\":%.2f}\n", p, n[p], s[p]/n[p], lt[p]/n[p]}' "$W/pgbench.prog" | tee "$W/pgbench-phases.json"
echo "--- masking (test 3)"
cols="customer_id, full_name, phone, email, birth_date"
for h in parent:$P branch:$B; do for u in postgres dev_user; do
  echo "$u on ${h%%:*}:"; PGUSER=$u psql -h "${h#*:}" -c "select $cols from customers where customer_id in (2001,2002,2003) order by 1"
done; done
echo "branch_host=$B"
aws s3 cp --region "$REGION" --quiet --recursive "$W" "s3://$BUCKET/results/$BRANCH/"

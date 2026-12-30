#!/usr/bin/env bash
# Runs ON the load client. Test 5: the branch-per-pull-request loop a CI job would run.
#   create branch -> run the PR's migration -> run the PR's tests -> delete branch
# Env: CLUSTER, BRANCH (e.g. pr-101), MAXACU
set -euo pipefail
source /tmp/lib-client.sh
T0=$(now)
create_branch "$CLUSTER" "$BRANCH"
B=$B_HOST
t=$(now)
psql -h "$B" -v ON_ERROR_STOP=1 -q <<'SQL'
-- the PR's migration: a promo table for store managers and a flag on customers
CREATE TABLE promo_skus (sku text PRIMARY KEY, store_id int NOT NULL, reason text CHECK (reason IN ('overstock','near_expiry')));
ALTER TABLE customers ADD COLUMN push_opt_in boolean NOT NULL DEFAULT false;
CREATE INDEX customers_city_idx ON customers(city);
INSERT INTO promo_skus SELECT 'SKU-'||i, 1+i%1000, (ARRAY['overstock','near_expiry'])[1+i%2] FROM generate_series(1,5000) i;
SQL
echo "{\"step\":\"migrate\",\"s\":$(since "$t")}"
t=$(now)
# the PR's tests: each must return t
fails=0
for check in \
  "select count(*)=5000 from promo_skus" \
  "select count(*)=0 from customers where push_opt_in" \
  "select exists(select 1 from pg_indexes where indexname='customers_city_idx')" \
  "select count(*)>0 from orders o join customers c using(customer_id) where c.city='Penang' and o.order_id < (select min(order_id) from orders)+100000" ; do
  r=$(psql -h "$B" -Atqc "$check"); [ "$r" = t ] || { echo "FAIL: $check"; fails=$((fails+1)); }
done
echo "{\"step\":\"tests\",\"s\":$(since "$t"),\"fails\":$fails}"
delete_branch "$CLUSTER" "$BRANCH"
echo "{\"pr_flow\":\"$BRANCH\",\"cluster\":\"$CLUSTER\",\"total_s\":$(since "$T0")}"

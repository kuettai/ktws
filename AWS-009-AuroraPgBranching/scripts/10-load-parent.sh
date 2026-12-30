#!/usr/bin/env bash
# Runs ON the load client. Fills one parent cluster with synthetic retail data:
#   retail.customers  fake PII (name, phone, email, birth date), CUSTOMERS rows
#   retail.orders     orders, loaded in parallel chunks until the database reaches ~TARGET_GB
# plus a pgbench database (scale 50) used to measure load on the parent.
# Env: CLUSTER (parent id), TARGET_GB, PAR (parallel sessions), CUSTOMERS
set -euo pipefail
export PATH=/usr/local/bin:$PATH
: "${TARGET_GB:?}" "${CLUSTER:?}"; : "${PAR:=4}"; : "${CUSTOMERS:=2000000}"; : "${CHUNK:=2000000}"
HOST=$(aws rds describe-db-clusters --region "$REGION" --db-cluster-identifier "$CLUSTER" --query 'DBClusters[0].Endpoint' --output text)
export PGHOST=$HOST PGUSER=postgres PGDATABASE=retail PGSSLMODE=require
PGPASSWORD=$(aws secretsmanager get-secret-value --region "$REGION" --secret-id "$SECRET_ID" --query SecretString --output text)
export PGPASSWORD
t0=$(date +%s)
psql -v ON_ERROR_STOP=1 -q <<'SQL'
CREATE TABLE IF NOT EXISTS customers (
  customer_id bigint NOT NULL, full_name text NOT NULL, phone text, email text,
  birth_date date, city text, created_at timestamptz, loyalty_points int);
CREATE TABLE IF NOT EXISTS orders (
  order_id bigint NOT NULL, customer_id bigint NOT NULL, store_id int NOT NULL,
  order_ts timestamptz NOT NULL, total numeric(10,2) NOT NULL, channel text NOT NULL,
  item_count int NOT NULL, note text);
SQL
# Customers with fake PII (all synthetic: example.com emails, 555 phone numbers).
psql -v ON_ERROR_STOP=1 -q -c "
INSERT INTO customers
SELECT i,
  (ARRAY['Aisha','Ben','Chen','Dina','Eli','Farah','Gopal','Hana','Ivan','Jia','Kumar','Lina','Mei','Nora','Omar','Priya'])[1+i%16]
   || ' ' || (ARRAY['Tan','Lim','Wong','Rahman','Singh','Lee','Ng','Ismail','Kaur','Chua','Ong','Yusof'])[1+(i/16)%12],
  '+1-555-' || lpad((i%10000000)::text,7,'0'),
  'user' || i || '@example.com',
  date '1960-01-01' + (i % 15000),
  (ARRAY['Kuala Lumpur','Penang','Johor Bahru','Ipoh','Kuching','Kota Kinabalu'])[1+i%6],
  now() - (i % 1000) * interval '1 day', (i*7) % 5000
FROM generate_series(1, $CUSTOMERS) i;"
echo "customers loaded $(( $(date +%s)-t0 ))s"
size_gb() { psql -Atc "select round(pg_database_size('retail')/1e9,2)"; }
chunk=0; pids=""
# Load orders until table data reaches ~88% of TARGET_GB (the primary keys fill the rest).
while awk "BEGIN{exit !($(size_gb) < $TARGET_GB*0.88)}"; do
  for p in $(seq 1 "$PAR"); do
    lo=$((chunk*CHUNK+1)); hi=$(((chunk+1)*CHUNK)); chunk=$((chunk+1))
    psql -v ON_ERROR_STOP=1 -q -c "
    INSERT INTO orders SELECT i, 1 + (i*7919) % $CUSTOMERS, 1 + i % 1000,
      timestamptz '2025-01-01' + (i % 31536000) * interval '1 second',
      ((i % 9000) + 100) / 100.0, (ARRAY['store','app','web'])[1+i%3], 1 + i % 12, md5(i::text)
    FROM generate_series($lo::bigint, $hi::bigint) i;" &   # bigint: i*7919 overflows int
    pids="$pids $!"
  done
  for p in $pids; do wait "$p"; done; pids=""   # a failed chunk stops the load
  echo "chunks=$chunk size=$(size_gb)GB t=$(( $(date +%s)-t0 ))s"
done
psql -v ON_ERROR_STOP=1 -q -c "SET max_parallel_maintenance_workers=4" \
  -c "ALTER TABLE customers ADD PRIMARY KEY (customer_id)" -c "ALTER TABLE orders ADD PRIMARY KEY (order_id)" \
  -c "ANALYZE customers" -c "ANALYZE orders"
psql -q -c "CREATE DATABASE bench" 2>/dev/null || true
pgbench -q -i -s 50 bench >/dev/null 2>&1
echo "DONE cluster=$CLUSTER size=$(size_gb)GB orders=$(psql -Atc "select reltuples::bigint from pg_class where relname='orders'") load_s=$(( $(date +%s)-t0 ))"

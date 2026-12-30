#!/usr/bin/env bash
# Runs ON the load client. Sets up dynamic data masking (pg_columnmask) on a PARENT cluster,
# once. Branches inherit it. Creates role dev_role and login dev_user (password = master
# password here, to keep the test small; use IAM database authentication in real life).
# Env: CLUSTER
set -euo pipefail
source /tmp/lib-client.sh
export PGHOST; PGHOST=$(cluster_host "$CLUSTER")
psql -v ON_ERROR_STOP=1 -v pw="$PGPASSWORD" <<'SQL'
CREATE EXTENSION IF NOT EXISTS pg_columnmask;
DO $$ BEGIN CREATE ROLE dev_role; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
SELECT format('CREATE USER dev_user PASSWORD %L IN ROLE dev_role', :'pw')
  WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='dev_user') \gexec
GRANT USAGE ON SCHEMA public TO dev_role;
GRANT SELECT ON customers, orders TO dev_role;
-- A masking expression must be a bare function call (a trailing ::date cast is refused with
-- "masking expression must be a function"), so dates get a small custom function.
CREATE OR REPLACE FUNCTION public.mask_birth_date(d date) RETURNS date
  LANGUAGE SQL IMMUTABLE PARALLEL SAFE STRICT
  BEGIN ATOMIC SELECT make_date(1900, 1, 1); END;
CALL pgcolumnmask.create_masking_policy(
  'customers_pii_dev', 'public.customers',
  JSON_BUILD_OBJECT(
    'full_name', 'pgcolumnmask.mask_text(full_name, ''*'', 1, 0)',
    'phone',     'pgcolumnmask.mask_text(phone, ''X'', 0, 4)',
    'email',     'pgcolumnmask.mask_email(email)',
    'birth_date','public.mask_birth_date(birth_date)')::JSONB,
  ARRAY['dev_role'], 100);
SQL
echo "-- parent, as postgres (rds_superuser: never masked)"
psql -c "select customer_id, full_name, phone, email, birth_date from customers order by customer_id limit 3"
echo "-- parent, as dev_user"
PGUSER=dev_user psql -c "select customer_id, full_name, phone, email, birth_date from customers order by customer_id limit 3"

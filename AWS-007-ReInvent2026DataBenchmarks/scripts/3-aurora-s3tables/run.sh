#!/usr/bin/env bash
# Bench 3 run. Inserts a batch of marker rows in Aurora, then measures how long until local DuckDB
# sees them:
#   new path: Aurora -> S3 Tables integration, DuckDB reads the Iceberg table via the S3 Tables REST endpoint
#   old path: Aurora export to S3 (start-export-task, Parquet), DuckDB reads the exported Parquet
# usage: ./run.sh [new_probes] [old_probes] [rows_per_probe]
. "$(dirname "$0")/../common.sh"
NEWN=${1:-3}; OLDN=${2:-1}; ROWS=${3:-1000}
HERE="$BENCH_DIR/3-aurora-s3tables"; . "$HERE/state.env"; ensure_venv
CSV="$HERE/results.csv"
[ -f "$CSV" ] || echo "run_utc,path,rows_inserted,first_order_id,lag_to_visible_s,detail" > "$CSV"
sql() { aws rds-data execute-statement --region us-east-1 --resource-arn "$CL_ARN" --secret-arn "$SECRET" --database benchdb --sql "$1" --query 'records' --output text; }

insert_batch() {  # prints first order_id of the batch
  local start; start=$(sql "SELECT coalesce(max(order_id),0)+1 FROM public.orders")
  sql "INSERT INTO public.orders (order_id,store_id,sku,qty,amount,customer_email) SELECT g, 1+(g%1000), 'SKU-'||(g%5000), 1+(g%5), round((random()*50)::numeric,2), 'user'||g||'@example.com' FROM generate_series($start,$start+$ROWS-1) g" >/dev/null
  echo "$start"
}

# make sure the cluster is running (run.sh stops it at the end)
st=$(aws rds describe-db-clusters --region us-east-1 --db-cluster-identifier rrb-b3-aurora --query 'DBClusters[0].Status' --output text)
if [ "$st" = stopped ]; then aws rds start-db-cluster --region us-east-1 --db-cluster-identifier rrb-b3-aurora >/dev/null; fi
aws rds wait db-instance-available --region us-east-1 --db-instance-identifier rrb-b3-aurora-1
aws rds describe-integrations --region us-east-1 --integration-identifier "$INT_ARN" --query 'Integrations[0].Status' --output text

# ---- new path ----
for i in $(seq 1 "$NEWN"); do
  t0=$(date +%s.%N); first=$(insert_batch)
  "$PY" "$BENCH_DIR/lib/iceberg_count.py" "$TB_ARN" bench_benchdb public_orders "$ROWS" 1800 "WHERE order_id >= $first" > "$WORK/b3-new-$i.csv" || true
  lag=$("$PY" -c "import time;print(round(time.time()-$t0,1))")
  echo "$(date -u +%FT%TZ),integration,$ROWS,$first,$lag,polls=$(wc -l < "$WORK/b3-new-$i.csv")" | tee -a "$CSV"
  sleep 20
done

# ---- old path: export the cluster to S3 as Parquet, then read it ----
for i in $(seq 1 "$OLDN"); do
  t0=$(date +%s.%N); first=$(insert_batch)
  id="rrb-b3-exp-$(date +%H%M%S)"
  aws rds start-export-task --region us-east-1 --export-task-identifier "$id" --source-arn "$CL_ARN" \
    --s3-bucket-name "$STAGE_BUCKET" --s3-prefix b3-export --iam-role-arn "$EXPORT_ROLE" --kms-key-id "$KMS_KEY" \
    --export-only benchdb.public.orders >/dev/null
  while :; do
    s=$(aws rds describe-export-tasks --region us-east-1 --export-task-identifier "$id" --query 'ExportTasks[0].Status' --output text)
    case "$s" in COMPLETE|FAILED|CANCELED) break;; esac; sleep 30
  done
  n=$("$PY" - "$STAGE_BUCKET" "$id" "$first" <<'EOF'
import sys, duckdb
b, eid, first = sys.argv[1], sys.argv[2], int(sys.argv[3])
con = duckdb.connect()
for s in ("INSTALL aws", "INSTALL httpfs", "LOAD aws", "LOAD httpfs", "CREATE SECRET (TYPE s3, PROVIDER credential_chain, REGION 'us-east-1')"):
    con.execute(s)
print(con.execute(f"SELECT count(*) FROM read_parquet('s3://{b}/b3-export/{eid}/**/*.parquet') WHERE order_id >= {first}").fetchone()[0])
EOF
)
  lag=$("$PY" -c "import time;print(round(time.time()-$t0,1))")
  echo "$(date -u +%FT%TZ),export_to_s3,$ROWS,$first,$lag,status=$s;rows_seen=$n;task=$id" | tee -a "$CSV"
done

# cost control: stop the cluster (storage still billed; cleanup.sh deletes it)
aws rds stop-db-cluster --region us-east-1 --db-cluster-identifier rrb-b3-aurora >/dev/null && log "cluster stopping"

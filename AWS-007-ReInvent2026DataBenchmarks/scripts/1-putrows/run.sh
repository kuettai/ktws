#!/usr/bin/env bash
# Bench 1 run: send ROWS rows through each path, then poll from local DuckDB (Iceberg REST) until
# all rows are visible. Appends one line per path to results.csv.
# usage: ./run.sh [rows] [seed]
. "$(dirname "$0")/../common.sh"
ROWS=${1:-1000000}; SEED=${2:-$RANDOM}
HERE="$BENCH_DIR/1-putrows"; . "$HERE/state.env"; ensure_venv
CSV="$HERE/results.csv"
[ -f "$CSV" ] || echo "run_utc,path,rows,payload_bytes,requests,retries,send_s,time_to_queryable_s,polls,usd_ingest,usd_per_million_rows" > "$CSV"

count() { "$PY" "$BENCH_DIR/lib/iceberg_count.py" "$TB_ARN" bench "$1" 0 1 | tail -1 | cut -d, -f2; }

for path in putrows firehose; do
  tbl="events_$path"
  base=$(count "$tbl"); log "$path: base rows $base"
  TARN=$(aws s3tables get-table --region us-east-1 --table-bucket-arn "$TB_ARN" --namespace bench --name "$tbl" --query tableARN --output text)
  ev="{\"mode\":\"$path\",\"rows\":$ROWS,\"seed\":$SEED,\"table_arn\":\"$TARN\",\"stream\":\"rrb-b1-iceberg\"}"
  aws lambda invoke --region us-east-1 --function-name rrb-b1-producer --cli-read-timeout 900 \
    --cli-binary-format raw-in-base64-out --payload "$ev" "$WORK/b1-$path.json" >/dev/null
  cat "$WORK/b1-$path.json"; echo
  read -r t0 t1 nbytes reqs retries send_s < <("$PY" -c "import json;d=json.load(open('$WORK/b1-$path.json'));print(d['send_start_epoch'],d['send_end_epoch'],d['bytes'],d['requests'],d['retries'],d['send_s'])")
  polls=$("$PY" "$BENCH_DIR/lib/iceberg_count.py" "$TB_ARN" bench "$tbl" $((base + ROWS)) 1800 | tee "$WORK/b1-$path-polls.csv" | wc -l)
  tq=$("$PY" -c "import time;print(round(time.time()-$t0,1))")
  # ingest price only (us-east-1 list, Price List API 7 Dec 2026): PutRows $0.01/GB uncompressed;
  # Firehose Direct PUT -> Iceberg Tables $0.075/GB (usage type IcebergTablesBilledBytes, first tier, no 5 KB rounding)
  if [ $path = putrows ]; then rate=0.01; else rate=0.075; fi
  usd=$("$PY" -c "print(round($nbytes/1e9*$rate,5))"); per=$("$PY" -c "print(round($nbytes/1e9*$rate/($ROWS/1e6),5))")
  echo "$(date -u +%FT%TZ),$path,$ROWS,$nbytes,$reqs,$retries,$send_s,$tq,$polls,$usd,$per" | tee -a "$CSV"
done

#!/usr/bin/env bash
# Bench 4 run: TPC-H Q1-Q22 on Parquet, SF10 and SF100, on Athena engine v3 and on Athena DuckDB.
# Queries run one at a time. Raw rows go to raw.csv; DuckDB DPU usage is filled in by collect.py
# (Athena publishes it a few minutes after each query ends).
# usage: ./run.sh [rounds] [scales]     e.g. ./run.sh 2 "10 100"
. "$(dirname "$0")/../common.sh"
ROUNDS=${1:-2}; SCALES=${2:-"10 100"}
HERE="$BENCH_DIR/4-athena-duckdb"; ensure_venv
RAW="$HERE/raw.csv"
[ -f "$RAW" ] || echo "run_utc,round,scale_gb,engine,query,state,query_execution_id,total_ms,data_scanned_bytes,reason" > "$RAW"
# split the query file into Q1..Q22
"$PY" - "$HERE/tpch_queries.sql" "$WORK/b4q" <<'EOF'
import os, re, sys
src, out = sys.argv[1], sys.argv[2]; os.makedirs(out, exist_ok=True)
parts = re.split(r"^-- (Q\d+)\s*$", open(src).read(), flags=re.M)
for name, body in zip(parts[1::2], parts[2::2]):
    open(os.path.join(out, name), "w").write(body.strip() + "\n")
EOF
for r in $(seq 1 "$ROUNDS"); do
  for sf in $SCALES; do
    for eng in v3 duckdb; do
      for i in $(seq 1 22); do
        sql=$(cat "$WORK/b4q/Q$i")
        res=$(athena_run "rrb-b4-$eng" "$sql" AwsDataCatalog "rrb_tpch_sf$sf")
        IFS=$'\t' read -r st qid ms scanned reason <<<"$res"
        reason=$(echo "${reason:-}" | tr ',\n' ';  ' | cut -c1-200)
        echo "$(date -u +%FT%TZ),$r,$sf,$eng,Q$i,$st,$qid,$ms,$scanned,$reason" | tee -a "$RAW"
      done
    done
  done
done
log "bench4 run done; run collect.py after ~5 min for DuckDB DPU usage"

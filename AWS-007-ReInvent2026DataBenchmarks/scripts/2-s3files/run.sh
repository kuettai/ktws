#!/usr/bin/env bash
# Bench 2 run: cold start and read throughput through S3 Files.
#   old: Lambda in a VPC, S3 Files mount target (NFS 2049)
#   new: AgentCore Runtime, networkMode PUBLIC, S3 Files Endpoint (443)
# Test data (1 GiB file + 1000 x 64 KiB files) is written once through the mount by the first path run.
# usage: ./run.sh [old|new|both] [repeats]
. "$(dirname "$0")/../common.sh"
WHICH=${1:-both}; REP=${2:-3}
HERE="$BENCH_DIR/2-s3files"; . "$HERE/state.env"; ensure_venv
CSV="$HERE/results.csv"
[ -f "$CSV" ] || echo "run_utc,path,phase,client_ms,init_ms,big_read_mibps,big_read_mib,small_read_files_per_s,first_ls_ms,first_small_read_ms,detail" > "$CSV"
J() { "$PY" -c "import json,sys;d=json.load(open('$1'));print(d.get('$2',''))"; }

lam() {  # lam <payload> -> writes $WORK/b2-out.json, sets CMS and INIT
  local t; t=$(now_ms)
  aws lambda invoke --region us-east-1 --function-name rrb-b2-vpc-reader --cli-read-timeout 900 --log-type Tail \
    --cli-binary-format raw-in-base64-out --payload "$1" "$WORK/b2-out.json" --query LogResult --output text > "$WORK/b2-log.b64"
  CMS=$(( $(now_ms) - t ))
  INIT=$(base64 -d "$WORK/b2-log.b64" | grep -o 'Init Duration: [0-9.]*' | grep -o '[0-9.]*$' || true)
}
force_cold() {
  aws lambda update-function-configuration --region us-east-1 --function-name rrb-b2-vpc-reader \
    --environment "Variables={COLD=$(date +%s%N)}" >/dev/null
  aws lambda wait function-updated-v2 --region us-east-1 --function-name rrb-b2-vpc-reader
}
row() {  # row <path> <phase>
  echo "$(date -u +%FT%TZ),$1,$2,$CMS,${INIT:-},$(J "$WORK/b2-out.json" big_read_mibps),$(J "$WORK/b2-out.json" big_read_mib),$(J "$WORK/b2-out.json" small_read_files_per_s),$(J "$WORK/b2-out.json" first_ls_ms),$(J "$WORK/b2-out.json" first_small_read_ms),$(J "$WORK/b2-out.json" error | tr ',' ';')" | tee -a "$CSV"
}

if [ "$WHICH" != new ]; then
  if ! grep -q ',old,write,' "$CSV"; then
    lam '{"action":"write","args":{"big_mib":1024,"n_small":1000,"small_kib":64}}'; cat "$WORK/b2-out.json"; echo; INIT=; row old write
    sleep 90   # let S3 Files export the new files to the bucket before reading
  fi
  for i in $(seq 1 "$REP"); do
    force_cold
    lam '{"action":"stat"}'; row old cold_stat
    lam '{"action":"read"}'; INIT=; row old warm_read
  done
fi

if [ "$WHICH" != old ]; then
  [ -n "${RT:-}" ] || { echo "no AgentCore runtime yet: run ./setup.sh new first" >&2; exit 3; }
  agent() {  # agent <session-id> <payload>
    local t; t=$(now_ms)
    aws bedrock-agentcore invoke-agent-runtime --region us-east-1 --agent-runtime-arn "$RT" --runtime-session-id "$1" \
      --content-type application/json --cli-binary-format raw-in-base64-out --cli-read-timeout 900 --payload "$2" "$WORK/b2-out.json" >/dev/null
    CMS=$(( $(now_ms) - t )); INIT=
  }
  for i in $(seq 1 "$REP"); do
    sid="rrb-b2-$(date +%s%N)-session-padding-000000"   # new session id = new microVM = cold start
    agent "$sid" '{"action":"stat"}'; row new cold_stat
    agent "$sid" '{"action":"read"}'; row new warm_read
    aws bedrock-agentcore stop-runtime-session --region us-east-1 --agent-runtime-arn "$RT" --runtime-session-id "$sid" >/dev/null 2>&1 || true
  done
fi

#!/usr/bin/env bash
# Run a local script on the load client through SSM and print its output.
# Usage: STATE=./state.env ./ssm-run.sh <script.sh> [timeout-seconds] [ENV=VAL ...]
# The script is sent base64-encoded; ENV=VAL pairs are exported before it runs.
# Full stdout/stderr also goes to s3://$BUCKET/ssm/<command-id>/ (SSM keeps only 24 KB).
set -euo pipefail
source "${STATE:-./state.env}"
f=$1; to=${2:-3600}; shift 2 || shift $#
envs=""; for kv in "$@"; do envs="$envs export $(printf '%q' "$kv");"; done
b64=$(base64 -w0 "$f"); lib=$(base64 -w0 "$(dirname "$0")/lib-client.sh")
cmd="set -e; export REGION=$REGION BUCKET=$BUCKET SECRET_ID=$SECRET_ID TAG=$TAG; $envs echo $lib | base64 -d > /tmp/lib-client.sh.new; mv /tmp/lib-client.sh.new /tmp/lib-client.sh; j=\$(mktemp /tmp/job-XXXXXX.sh); echo $b64 | base64 -d > \$j; bash \$j"
# each run gets its own job file: bash reads a script as it runs, so overwriting a shared
# /tmp/job.sh from a second, parallel run silently ends the first one early.
cid=$(aws ssm send-command --region "$REGION" --instance-ids "$IID" --document-name AWS-RunShellScript \
  --timeout-seconds 600 --output-s3-bucket-name "$BUCKET" --output-s3-key-prefix ssm \
  --parameters "$(python3 -c 'import json,sys;print(json.dumps({"commands":[sys.argv[1]],"executionTimeout":[sys.argv[2]]}))' "$cmd" "$to")" \
  --query Command.CommandId --output text)
echo "command $cid" >&2
while :; do
  st=$(aws ssm get-command-invocation --region "$REGION" --command-id "$cid" --instance-id "$IID" --query Status --output text 2>/dev/null || echo Pending)
  case $st in Success|Failed|Cancelled|TimedOut) break;; esac
  sleep 10
done
sleep 8   # SSM uploads stdout/stderr to S3 a few seconds after the status changes
aws s3 cp --region "$REGION" --quiet --recursive "s3://$BUCKET/ssm/$cid/" "${TMPDIR:-/tmp}/ssm-$cid/" || true
find "${TMPDIR:-/tmp}/ssm-$cid" -name stdout -exec cat {} \; 2>/dev/null
find "${TMPDIR:-/tmp}/ssm-$cid" -name stderr -exec cat {} \; 2>/dev/null >&2
echo "status $st" >&2
[ "$st" = Success ]

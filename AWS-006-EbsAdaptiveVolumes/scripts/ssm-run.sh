#!/usr/bin/env bash
# Run a shell script on the instance through SSM Run Command and print its output.
#   REGION=us-east-1 ./ssm-run.sh i-0123 script.sh [timeout-seconds]
# Output is cut at 24,000 characters by SSM: write long logs to a file on the instance.
set -euo pipefail
REGION=${REGION:-us-east-1}
IID=$1; FILE=$2; TO=${3:-3600}
PARAMS=$(python3 -c 'import json,sys; print(json.dumps({"commands": open(sys.argv[1]).read().splitlines(), "executionTimeout": [sys.argv[2]]}))' "$FILE" "$TO")
CID=$(aws ssm send-command --region "$REGION" --instance-ids "$IID" --document-name AWS-RunShellScript \
  --parameters "$PARAMS" --timeout-seconds 600 --query Command.CommandId --output text)
while :; do
  sleep 5
  ST=$(aws ssm get-command-invocation --region "$REGION" --command-id "$CID" --instance-id "$IID" \
    --query Status --output text 2>/dev/null || echo Pending)
  case $ST in Pending|InProgress|Delayed) ;; *) break ;; esac
done
aws ssm get-command-invocation --region "$REGION" --command-id "$CID" --instance-id "$IID" \
  --query '[StandardOutputContent,StandardErrorContent]' --output text
echo "[ssm status: $ST]"
[ "$ST" = Success ]

#!/usr/bin/env bash
# ssm-run.sh - run a shell script on an instance with SSM Run Command, wait, print its output.
# Usage: R=us-east-1 ./ssm-run.sh <instance-id> <local-script-file> [timeout-seconds]
# The script file is sent as the command body. Output over 24 KB is cut by SSM;
# write big results to a file on the instance and print a summary.
set -euo pipefail
R=${R:-us-east-1}
I=${1:?instance id}; F=${2:?script file}; TO=${3:-3600}
CMD=$(aws ssm send-command --region "$R" --instance-ids "$I" --document-name AWS-RunShellScript \
  --timeout-seconds "$TO" --parameters "$(jq -n --rawfile s "$F" --arg t "$TO" \
    '{commands: [$s], executionTimeout: [$t]}')" --query Command.CommandId --output text)
while :; do
  sleep 5
  S=$(aws ssm get-command-invocation --region "$R" --command-id "$CMD" --instance-id "$I" \
        --query Status --output text 2>/dev/null || echo Pending)
  case $S in Pending|InProgress|Delayed) ;; *) break ;; esac
done
sleep 2   # the output can show up a moment after the status turns Success
aws ssm get-command-invocation --region "$R" --command-id "$CMD" --instance-id "$I" \
  --query '[StandardOutputContent,StandardErrorContent]' --output text
echo "ssm status: $S"
[[ $S == Success ]]

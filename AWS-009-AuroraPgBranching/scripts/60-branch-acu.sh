#!/usr/bin/env bash
# ACU-hours each branch used, from CloudWatch (AWS/RDS ServerlessDatabaseCapacity, dimensions
# DBClusterIdentifier + BranchName, 1-minute averages). Metrics stay after the branch is deleted.
# Usage: REGION=us-east-2 ACU_PRICE=0.12 ./60-branch-acu.sh <cluster>:<branch> ... START END (ISO times)
set -euo pipefail
: "${REGION:=us-east-2}" "${ACU_PRICE:=0.12}"   # us-east-2 Aurora Serverless v2 (standard) per ACU-hour
args=("$@"); end=${args[-1]}; start=${args[-2]}; unset 'args[-1]' 'args[-1]'
for cb in "${args[@]}"; do
  c=${cb%%:*}; b=${cb#*:}
  aws cloudwatch get-metric-statistics --region "$REGION" --namespace AWS/RDS --metric-name ServerlessDatabaseCapacity \
    --dimensions Name=DBClusterIdentifier,Value="$c" Name=BranchName,Value="$b" \
    --start-time "$start" --end-time "$end" --period 60 --statistics Average Maximum --output json |
  jq -r --arg b "$b" --argjson p "$ACU_PRICE" '.Datapoints | sort_by(.Timestamp) |
    {branch:$b, minutes:length, acu_hours:((map(.Average)|add // 0)/60), max_acu:(map(.Maximum)|max // 0)} |
    .usd = (.acu_hours*$p) | @json'
done

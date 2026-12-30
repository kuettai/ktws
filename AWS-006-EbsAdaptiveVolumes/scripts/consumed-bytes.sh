#!/usr/bin/env bash
# Print VolumeConsumedBytes (hourly, Maximum) for each volume, in GiB.
#   REGION=us-east-1 ./consumed-bytes.sh 2026-12-30T08:00:00Z vol-aaa vol-bbb
# EBS sends this metric once an hour. Each point is the peak for that hour, so a drop after TRIM
# shows up in the first full hour after the TRIM, not at once.
set -euo pipefail
REGION=${REGION:-us-east-1}; START=$1; shift
END=$(date -u +%FT%TZ -d '+1 hour')
for v in "$@"; do
  aws cloudwatch get-metric-statistics --region "$REGION" --namespace AWS/EBS --metric-name VolumeConsumedBytes \
    --dimensions Name=VolumeId,Value="$v" --start-time "$START" --end-time "$END" --period 3600 \
    --statistics Maximum --query 'sort_by(Datapoints,&Timestamp)[].[Timestamp,Maximum]' --output text |
  awk -v v="$v" '{ printf "%s\t%s\t%.2f GiB\n", v, $1, $2/1073741824 }'
done

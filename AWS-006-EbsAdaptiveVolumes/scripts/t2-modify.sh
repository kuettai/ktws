#!/usr/bin/env bash
# Test 2 (from the laptop): change the volume type and log the modification state every 10 s.
#   REGION=us-east-1 ./t2-modify.sh vol-0123 gp3a
# Stops when the modification is completed or failed.
set -uo pipefail
REGION=${REGION:-us-east-1}; VOL=$1; TYPE=$2
date -u +"%FT%TZ modify-volume -> $TYPE"
aws ec2 modify-volume --region "$REGION" --volume-id "$VOL" --volume-type "$TYPE" \
  --query 'VolumeModification.[ModificationState,OriginalVolumeType,TargetVolumeType,OriginalIops,TargetIops,OriginalThroughput,TargetThroughput]' \
  --output text || exit 1
while :; do
  L=$(aws ec2 describe-volumes-modifications --region "$REGION" --volume-ids "$VOL" \
    --query 'VolumesModifications[0].[ModificationState,Progress,StartTime,EndTime,StatusMessage]' --output text)
  echo "$(date -u +%FT%TZ) $L"
  case $L in completed*|failed*) break ;; esac
  sleep 10
done
aws ec2 describe-volumes --region "$REGION" --volume-ids "$VOL" \
  --query 'Volumes[0].[VolumeType,Size,Iops,Throughput,TrimOnAttach,Attachments[0].TrimState]' --output text

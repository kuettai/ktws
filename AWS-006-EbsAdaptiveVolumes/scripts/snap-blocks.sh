#!/usr/bin/env bash
# Count the blocks in a snapshot with the EBS direct API, and print it next to describe-snapshots.
#   REGION=us-east-1 ./snap-blocks.sh snap-0123
# Reads the block list only, not the data. One block = 512 KiB.
set -euo pipefail
REGION=${REGION:-us-east-1}; SNAP=$1
N=0; TOKEN=""
while :; do
  if [ -n "$TOKEN" ]; then P=(--next-token "$TOKEN"); else P=(); fi
  OUT=$(aws ebs list-snapshot-blocks --region "$REGION" --snapshot-id "$SNAP" --max-results 10000 "${P[@]}" \
    --query '[length(Blocks), NextToken, BlockSize]' --output text)
  read -r C TOKEN BS <<<"$OUT"
  N=$((N + C))
  [ "$TOKEN" = None ] || [ -z "$TOKEN" ] && break
done
FULL=$(aws ec2 describe-snapshots --region "$REGION" --snapshot-ids "$SNAP" \
  --query 'Snapshots[0].FullSnapshotSizeInBytes' --output text)
awk -v s="$SNAP" -v n="$N" -v bs="$BS" -v f="$FULL" 'BEGIN {
  printf "%s blocks=%d block=%d bytes  list=%.2f GiB  FullSnapshotSizeInBytes=%.2f GiB\n", s, n, bs, n*bs/2^30, f/2^30 }'

#!/usr/bin/env bash
# ebs-trim-bench.sh - measure how much EBS TRIM shrinks the next snapshot.
#
# Runs ON the EC2 instance (Nitro), as root, against ONE blank test volume.
# THE VOLUME IS WIPED (mkfs). Never point this at a volume with data.
# Run it once on a TRIM-on volume and once on a TRIM-off volume, with the same arguments.
#
# Usage:
#   sudo AWS_REGION=ap-southeast-5 ./ebs-trim-bench.sh <volume-id> <device> <fs> <trim> [files] [file-gib] [delete] [perf]
#     fs        ext4 | xfs
#     trim      fstrim | discard | none     (discard = mount -o discard, no fstrim)
#     files     number of files to write    (default 50)
#     file-gib  size of each file in GiB    (default 10)
#     delete    files to delete: f01, f03, f05 ... (default 20, must be <= files/2)
#     perf      1 = run fio speed tests     (default 0)
#
# Example (our setup: 50 x 10 GiB, delete 200 GiB):
#   sudo AWS_REGION=ap-southeast-5 ./ebs-trim-bench.sh vol-0aaa /dev/nvme1n1 ext4 fstrim
#
# Needs: aws CLI v2, jq, fio, and an instance role with
#   ec2:CreateSnapshot, ec2:CreateTags, ec2:DescribeSnapshots,
#   ebs:ListSnapshotBlocks, ebs:ListChangedBlocks
#
# Steps (see METHOD.md):
#   mkfs + mount -> write files -> snapshot A -> delete -> TRIM (or not) -> snapshot B
#   -> count blocks with the EBS direct APIs -> optional fio
# Snapshots are tagged Project=$PROJECT_TAG (default ebs-trim-bench) and are NOT deleted. They cost money.

set -euo pipefail

VOL_ID=${1:?volume id, e.g. vol-0123456789abcdef0}
DEV=${2:?device, e.g. /dev/nvme1n1}
FS=${3:?file system: ext4 or xfs}
TRIM=${4:?trim mode: fstrim, discard or none}
FILES=${5:-50}
FILE_GIB=${6:-10}
DELETE=${7:-20}
PERF=${8:-0}
: "${AWS_REGION:?set AWS_REGION, e.g. AWS_REGION=ap-southeast-5}"
export AWS_REGION
PROJECT_TAG=${PROJECT_TAG:-ebs-trim-bench}   # Project tag on the snapshots
RUN="trimbench-$FS-$TRIM-$(date +%Y%m%d-%H%M%S)"
MNT=/mnt/$RUN   # one mount point per run, so two runs can share an instance
LOG="./$RUN.log"
BLOCK=524288   # EBS snapshot block size, 512 KiB

die() { echo "ERROR: $*" >&2; exit 1; }
log() { echo "[$(date +%H:%M:%S)] $*" | tee -a "$LOG" >&2; }

# ---------- safety checks ----------
[[ $EUID -eq 0 ]] || die "run as root (sudo)"
for c in aws jq fio; do command -v "$c" >/dev/null || die "$c is missing"; done
[[ -b $DEV ]] || die "$DEV is not a block device"
case $FS in ext4|xfs) ;; *) die "fs must be ext4 or xfs" ;; esac
case $TRIM in fstrim|discard|none) ;; *) die "trim must be fstrim, discard or none" ;; esac
(( DELETE * 2 <= FILES )) || die "delete must be at most files/2"

if grep -q . <<<"$(lsblk -nro MOUNTPOINT "$DEV")"; then
  die "$DEV (or a partition on it) is mounted. Use a blank, unmounted test volume."
fi
# On Nitro, the NVMe serial is the volume ID without the dash.
SERIAL=$(lsblk -dno SERIAL "$DEV" | tr -d ' ')
[[ $SERIAL == "${VOL_ID/-/}" ]] || die "$DEV serial '$SERIAL' does not match $VOL_ID"

# DISC-MAX 0B = the device does not accept TRIM (TrimOnAttach off, or not reattached yet).
DISC_MAX=$(lsblk -dno DISC-MAX "$DEV" | tr -d ' ')
log "lsblk -D DISC-MAX for $DEV: $DISC_MAX"
if [[ $TRIM != none && $DISC_MAX == 0B ]]; then
  die "TRIM mode '$TRIM' but the device does not accept TRIM. Enable TrimOnAttach, then detach and reattach."
fi

echo "About to WIPE $DEV ($VOL_ID), write $FILES x $FILE_GIB GiB and create 2 snapshots."
read -r -p "Type 'wipe' to continue: " ok
[[ $ok == wipe ]] || die "cancelled"

# ---------- helpers ----------
DEVNAME=$(basename "$(readlink -f "$DEV")")
discard_bytes() { # field 14 of /sys/block/<dev>/stat = discarded 512-byte sectors
  awk '{ printf "%d", $14 * 512 }' "/sys/block/$DEVNAME/stat"
}

gib() { awk -v b="$1" 'BEGIN { printf "%.2f", b / 1073741824 }'; }

flush() {
  sync
  case $TRIM in
    fstrim)
      local t0 t1
      t0=$(date +%s.%N)
      # Do not trust the "N GiB trimmed" line: on XFS it reports the range, not bytes sent.
      fstrim -v "$MNT" >>"$LOG" 2>&1 || log "fstrim failed"
      t1=$(date +%s.%N)
      log "fstrim took $(awk -v a="$t0" -v b="$t1" 'BEGIN { printf "%.2f", b - a }') s" ;;
    discard)
      sleep 50 ;;   # online discard is async; let it land before the snapshot
    none) ;;
  esac
  sync
}

snap() { # snap <label> -> prints snapshot id
  local label=$1 id state
  id=$(aws ec2 create-snapshot --volume-id "$VOL_ID" --description "$RUN $label" \
        --tag-specifications "ResourceType=snapshot,Tags=[{Key=Name,Value=$RUN-$label},{Key=Project,Value=$PROJECT_TAG}]" \
        --query SnapshotId --output text)
  log "snapshot $label: $id started"
  while :; do
    state=$(aws ec2 describe-snapshots --snapshot-ids "$id" --query 'Snapshots[0].State' --output text)
    [[ $state == completed ]] && break
    [[ $state == error ]] && die "$id failed"
    sleep 30
  done
  log "snapshot $label: $id completed"
  echo "$id"
}

count_full() { # count_full <snap> -> blocks the snapshot holds
  local tok="" n=0 resp
  while :; do
    resp=$(aws ebs list-snapshot-blocks --no-paginate --snapshot-id "$1" \
            --max-results 10000 ${tok:+--next-token "$tok"} --output json)
    n=$(( n + $(jq '.Blocks | length' <<<"$resp") ))
    tok=$(jq -r '.NextToken // empty' <<<"$resp")
    [[ -z $tok ]] && break
  done
  echo "$n"
}

count_changed() { # count_changed <A> <B> -> "new_data left_out"
  # A changed block with a SecondBlockToken holds new data in B.
  # One without it is in A but not in B: it left the snapshot (trimmed or never written).
  local tok="" d=0 g=0 resp
  while :; do
    resp=$(aws ebs list-changed-blocks --no-paginate --first-snapshot-id "$1" \
            --second-snapshot-id "$2" --max-results 10000 ${tok:+--next-token "$tok"} --output json)
    d=$(( d + $(jq '[.ChangedBlocks[] | select(.SecondBlockToken)] | length' <<<"$resp") ))
    g=$(( g + $(jq '[.ChangedBlocks[] | select(.SecondBlockToken | not)] | length' <<<"$resp") ))
    tok=$(jq -r '.NextToken // empty' <<<"$resp")
    [[ -z $tok ]] && break
  done
  echo "$d $g"
}

perf() { # perf <label>: 4k randwrite, 4k randread, 1M seq write; 60 s each
  local name rw bs
  # Write the whole test file first. Otherwise fio only preallocates it, and the read test
  # reads unwritten space: ext4 returns zeros without touching the disk (IOPS above the limit).
  if [[ ! -f $MNT/perf.dat ]]; then
    fio --name=prep --filename="$MNT/perf.dat" --size=4G --rw=write --bs=1M --iodepth=16 \
        --direct=1 --ioengine=libaio --refill_buffers --output-format=terse >/dev/null
  fi
  for t in randwrite4k:randwrite:4k randread4k:randread:4k seqwrite1m:write:1M; do
    IFS=: read -r name rw bs <<<"$t"
    fio --name="$name" --filename="$MNT/perf.dat" --size=4G --rw="$rw" --bs="$bs" --iodepth=32 \
        --direct=1 --ioengine=libaio --time_based --runtime=60 --ramp_time=5 --refill_buffers \
        --randrepeat=0 --group_reporting --output-format=json \
      | jq -r --arg l "$1" --arg n "$name" \
          '.jobs[0] | (if .read.iops > 0 then .read else .write end)
           | "perf \($l) \($n): \(.iops | floor) IOPS, \(.bw_bytes / 1048576 | floor) MiB/s"' \
      | tee -a "$LOG"
  done
}

# ---------- test ----------
log "run=$RUN volume=$VOL_ID dev=$DEV fs=$FS trim=$TRIM files=$FILES x ${FILE_GIB} GiB delete=$DELETE"

# No discard at mkfs, so every arm starts the same. ext4: write inode tables now, not later.
if [[ $FS == ext4 ]]; then
  mkfs.ext4 -F -q -T largefile -E nodiscard,lazy_itable_init=0,lazy_journal_init=0 "$DEV"
else
  mkfs.xfs -f -q -K "$DEV"
fi
mkdir -p "$MNT"
OPTS=noatime
[[ $TRIM == discard ]] && OPTS=noatime,discard
mount -o "$OPTS" "$DEV" "$MNT"
trap 'umount "$MNT" 2>/dev/null && rmdir "$MNT" || true' EXIT

# One file after another, random data (nothing compresses), preallocated, 1 MiB direct writes.
for i in $(seq -w 1 "$FILES"); do
  fio --name="f$i" --filename="$MNT/f$i" --rw=write --bs=1M --size="${FILE_GIB}G" \
      --ioengine=libaio --iodepth=16 --direct=1 --fallocate=native --refill_buffers \
      --output-format=terse >/dev/null
done
log "wrote $FILES files, $(gib "$(df -B1 --output=used "$MNT" | tail -1)") GiB used"
# The fio test file (4 GiB) is written before snapshot A, so it is in both snapshots.
if [[ $PERF == 1 ]]; then perf after-write; fi
flush
A=$(snap A-written)

# Delete every other file: f01, f03, ... so the holes do not touch.
D0=$(discard_bytes)
for i in $(seq 1 2 $(( DELETE * 2 ))); do rm -f "$MNT/f$(printf "%0${#FILES}d" "$i")"; done
log "deleted $DELETE files, $(( DELETE * FILE_GIB )) GiB"
flush
D1=$(discard_bytes)
log "discard sent by the OS: $(gib $(( D1 - D0 ))) GiB"
B=$(snap B-deleted)
if [[ $PERF == 1 ]]; then perf after-delete; fi   # after B, so its writes are not in B

# ---------- report ----------
FULL_A=$(count_full "$A")
FULL_B=$(count_full "$B")
read -r NEW LEFT < <(count_changed "$A" "$B")
API_B=$(aws ec2 describe-snapshots --snapshot-ids "$B" --query 'Snapshots[0].FullSnapshotSizeInBytes' --output text)
{
  echo
  echo "Result: $RUN"
  echo "  snapshot A (after write)   $A  full $(gib $(( FULL_A * BLOCK ))) GiB"
  echo "  snapshot B (after delete)  $B  full $(gib $(( FULL_B * BLOCK ))) GiB  (FullSnapshotSizeInBytes: $API_B)"
  echo "  deleted                    $(( DELETE * FILE_GIB )) GiB"
  echo "  discard sent by the OS     $(gib $(( D1 - D0 ))) GiB"
  echo "  GiB freed in B (A, not B)  $(gib $(( LEFT * BLOCK ))) GiB"
  echo "  new data in B vs A         $(gib $(( NEW * BLOCK ))) GiB"
  echo
  echo "Snapshots are tagged Project=$PROJECT_TAG. They cost money until deleted:"
  echo "  aws ec2 delete-snapshot --snapshot-id $A; aws ec2 delete-snapshot --snapshot-id $B"
} | tee -a "$LOG"

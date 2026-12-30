#!/usr/bin/env bash
# Test 1, step 1 (on the instance): make ext4 on the gp3a volume and write N GiB of random data.
#   VOL=vol-0123 GIB=300 bash t1-fill.sh            # new file system, files f01..f30
#   VOL=vol-0123 GIB=100 FIRST=11 bash t1-fill.sh   # add f11..f20 to the mounted file system
# Device names change between boots, so the device is found by its NVMe serial (volume ID, no dash).
set -euo pipefail
VOL=${VOL:?volume id}; GIB=${GIB:-300}; FIRST=${FIRST:-}; MNT=${MNT:-/mnt/t1}
command -v fio >/dev/null || dnf install -y -q fio jq >/dev/null
DEV=/dev/$(lsblk -dno NAME,SERIAL | awk -v s="${VOL/-/}" '$2==s{print $1}')
lsblk -D -o NAME,SERIAL,DISC-GRAN,DISC-MAX "$DEV"
if [ -z "$FIRST" ]; then
  mkfs.ext4 -q -F "$DEV"          # default mkfs: discards the whole device first (TRIM is on for gp3a)
  mkdir -p "$MNT"; mount -o noatime "$DEV" "$MNT"; FIRST=1
fi
date -u +"fill start %FT%TZ"
for i in $(seq -w "$FIRST" $((FIRST + GIB / 10 - 1))); do
  i=$(printf %02d $((10#$i)))
  fio --name=f$i --filename="$MNT/f$i" --size=10G --rw=write --bs=1M --direct=1 --ioengine=libaio \
      --iodepth=16 --fallocate=native --refill_buffers --randrepeat=0 --output-format=terse >/dev/null
done
sync
date -u +"fill end %FT%TZ"
df -B1 --output=used,size "$MNT"

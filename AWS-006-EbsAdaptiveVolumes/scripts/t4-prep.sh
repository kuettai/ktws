#!/usr/bin/env bash
# Test 4, step 1 (on the instance): put a known amount of data on a gp3a volume before the snapshot.
# Writes 5 x 10 GiB, deletes 2 of them, runs fstrim, and saves checksums of the 3 left.
#   VOL=vol-0123 bash t4-prep.sh
set -euo pipefail
VOL=${VOL:?volume id}; MNT=${MNT:-/mnt/t4}
DEV=/dev/$(lsblk -dno NAME,SERIAL | awk -v s="${VOL/-/}" '$2==s{print $1}')
mkfs.ext4 -q -F "$DEV"
mkdir -p "$MNT"; mount -o noatime "$DEV" "$MNT"
date -u +"write start %FT%TZ"
for i in 1 2 3 4 5; do
  fio --name=f$i --filename="$MNT/f$i" --size=10G --rw=write --bs=1M --direct=1 --ioengine=libaio \
      --iodepth=16 --fallocate=native --refill_buffers --randrepeat=0 --output-format=terse >/dev/null
done
sync; date -u +"write end %FT%TZ"
rm "$MNT/f2" "$MNT/f4"; sync
DISC0=$(awk '{print $14}' /sys/block/${DEV#/dev/}/stat)
fstrim -v "$MNT"
DISC1=$(awk '{print $14}' /sys/block/${DEV#/dev/}/stat)
echo "discarded by fstrim: $(( (DISC1 - DISC0) * 512 / 1048576 )) MiB"
(cd "$MNT" && sha256sum f1 f3 f5) | tee /opt/aws006/t4.sha256
df -B1 --output=used,size "$MNT"
umount "$MNT"; sync
date -u +"ready for snapshot %FT%TZ"

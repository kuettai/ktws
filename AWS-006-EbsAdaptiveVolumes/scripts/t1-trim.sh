#!/usr/bin/env bash
# Test 1, step 2 (on the instance): delete files, then fstrim, and print what the OS really discarded.
#   VOL=vol-0123 FILES="f11 f12 ..." bash t1-trim.sh
set -euo pipefail
VOL=${VOL:?volume id}; MNT=${MNT:-/mnt/t1}
DEV=$(lsblk -dno NAME,SERIAL | awk -v s="${VOL/-/}" '$2==s{print $1}')
date -u +"delete start %FT%TZ"
(cd "$MNT" && rm -f $FILES); sync
D0=$(awk '{print $14}' /sys/block/$DEV/stat)
time fstrim "$MNT"
D1=$(awk '{print $14}' /sys/block/$DEV/stat)
date -u +"trim end %FT%TZ"
echo "discarded: $(( (D1 - D0) * 512 / 1048576 )) MiB"
df -B1 --output=used,size "$MNT"

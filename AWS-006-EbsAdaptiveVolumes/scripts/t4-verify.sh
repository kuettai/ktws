#!/usr/bin/env bash
# Test 4, step 3 (on the instance): read the files on each restored volume, then check checksums.
# A volume made from a snapshot loads its blocks on first read, so the first read time is the
# restore (initialization) speed. Both volumes are read at the same time; each has its own limits.
#   VOLS="vol-restored-gp3a vol-restored-gp3" bash t4-verify.sh
# A plain sha256sum (one reader, small queue) read only about 5 MB/s from a fresh restore, so we
# first read the 3 files with fio: 3 readers, queue depth 32 each, direct I/O.
set -euo pipefail
dev(){ echo /dev/$(lsblk -dno NAME,SERIAL | awk -v s="${1/-/}" '$2==s{print $1}'); }
for VOL in $VOLS; do
  MNT=/mnt/$VOL; mkdir -p "$MNT"; mountpoint -q "$MNT" || mount -o ro,noload "$(dev $VOL)" "$MNT"
done
for VOL in $VOLS; do
  ( M=/mnt/$VOL; S=$(date +%s)
    fio --rw=read --bs=1M --iodepth=32 --direct=1 --ioengine=libaio --group_reporting --readonly \
        --output-format=json --output=/opt/aws006/t4-init-$VOL.json \
        --name=f1 --filename=$M/f1 --name=f3 --filename=$M/f3 --name=f5 --filename=$M/f5
    E=$(date +%s)
    echo "$VOL: first read of 30 GiB in $((E - S)) s, $(jq '.jobs[0].read.bw_bytes/1e6|floor' /opt/aws006/t4-init-$VOL.json) MB/s"
  ) &
done
wait
for VOL in $VOLS; do
  S=$(date +%s); (cd /mnt/$VOL && sha256sum -c /opt/aws006/t4.sha256); E=$(date +%s)
  echo "$VOL: second read (checksums) in $((E - S)) s"
  umount /mnt/$VOL
done

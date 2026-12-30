#!/usr/bin/env bash
# Test 3 (on the instance): same fio suite on the raw device of each volume. No file system.
#   VOLS="vol-gp3 vol-gp3a" ROUNDS=2 bash t3-speed.sh      # round 2 runs the volumes in reverse order
# Writes one JSON per test to /opt/aws006/t3/ and a summary table to stdout.
# Warning: this overwrites the volumes. Use blank test volumes only.
set -euo pipefail
VOLS=${VOLS:?two volume ids}; ROUNDS=${ROUNDS:-2}; OUT=/opt/aws006/t3
mkdir -p $OUT
dev(){ echo /dev/$(lsblk -dno NAME,SERIAL | awk -v s="${1/-/}" '$2==s{print $1}'); }
F="--direct=1 --ioengine=libaio --group_reporting --output-format=json --randrepeat=0"
suite(){ # $1 volume, $2 round
  local v=$1 r=$2 d; d=$(dev $1)
  t(){ local n=$1; shift; fio --name=$n --filename=$d $F "$@" > $OUT/$v-r$r-$n.json; }
  if [ "$r" = 1 ]; then  # first touch only happens once per volume
    t read-unwritten-4k-qd1 --rw=randread --bs=4k --iodepth=1 --offset=200G --size=64G --time_based --runtime=30
    t seqwrite-1m-first   --rw=write --bs=1M --iodepth=32 --offset=0 --size=64G
  fi
  t seqwrite-1m       --rw=write    --bs=1M --iodepth=32 --offset=0 --size=64G --time_based --runtime=60
  t seqread-1m        --rw=read     --bs=1M --iodepth=32 --offset=0 --size=64G --time_based --runtime=60
  t randwrite-4k-qd64 --rw=randwrite --bs=4k --iodepth=16 --numjobs=4 --offset=0 --size=64G --time_based --runtime=60
  t randread-4k-qd64  --rw=randread  --bs=4k --iodepth=16 --numjobs=4 --offset=0 --size=64G --time_based --runtime=60
  t randwrite-4k-qd1  --rw=randwrite --bs=4k --iodepth=1 --offset=0 --size=64G --time_based --runtime=30
  t randread-4k-qd1   --rw=randread  --bs=4k --iodepth=1 --offset=0 --size=64G --time_based --runtime=30
}
set -- $VOLS
for r in $(seq 1 $ROUNDS); do
  if [ $((r % 2)) = 1 ]; then order="$1 $2"; else order="$2 $1"; fi
  for v in $order; do date -u +"round $r $v start %FT%TZ"; suite $v $r; done
done
date -u +"done %FT%TZ"
# Summary: one line per JSON. IOPS, MB/s, p50 and p99 completion latency in microseconds.
for f in $OUT/*.json; do
  jq -r --arg f "$(basename $f .json)" '.jobs[0] as $j | ($j.read.io_bytes > 0) as $rd
    | (if $rd then $j.read else $j.write end) as $x
    | [$f, ($x.iops|floor), ($x.bw_bytes/1e6|floor), ($x.clat_ns.percentile["50.000000"]/1000|floor),
       ($x.clat_ns.percentile["99.000000"]/1000|floor), ($j.error)] | @tsv' $f
done

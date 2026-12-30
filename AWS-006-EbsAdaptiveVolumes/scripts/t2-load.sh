#!/usr/bin/env bash
# Test 2 (on the instance): steady I/O on a volume while it is changed gp3 -> gp3a (and back).
#   VOL=vol-0123 bash t2-load.sh prefill   # write 64 GiB so the change has data to move
#   VOL=vol-0123 bash t2-load.sh start     # start the steady load in the background
#   bash t2-load.sh stop                    # stop it; fio writes its JSON with any errors
# The load: 4 KiB random, 70% read, fixed at 4,000 IOPS, logged once a second.
set -euo pipefail
OUT=/opt/aws006/t2; mkdir -p $OUT; cd $OUT
dev(){ echo /dev/$(lsblk -dno NAME,SERIAL | awk -v s="${VOL/-/}" '$2==s{print $1}'); }
case $1 in
  prefill)
    fio --name=prefill --filename=$(dev) --rw=write --bs=1M --iodepth=32 --direct=1 --ioengine=libaio \
        --size=64G --output-format=terse >/dev/null; echo prefill done ;;
  start)
    nohup fio --name=steady --filename=$(dev) --rw=randrw --rwmixread=70 --bs=4k --iodepth=16 --direct=1 \
      --ioengine=libaio --size=64G --rate_iops=2800,1200 --time_based --runtime=4h \
      --write_iops_log=steady --write_lat_log=steady --log_avg_msec=1000 --per_job_logs=0 \
      --output-format=json --output=steady.json >/dev/null 2>steady.err &
    echo $! > fio.pid; date -u +"load start %FT%TZ" ;;
  stop)
    kill -INT "$(cat fio.pid)"; sleep 5; date -u +"load stop %FT%TZ"
    # fio puts "terminating on signal" above the JSON, so skip to the first "{".
    sed -n '/^{/,$p' steady.json | jq '.jobs[0] | {error, read_iops: .read.iops, write_iops: .write.iops,
        read_p99_us: (.read.clat_ns.percentile["99.000000"]/1000), write_p99_us: (.write.clat_ns.percentile["99.000000"]/1000),
        read_max_us: (.read.clat_ns.max/1000), write_max_us: (.write.clat_ns.max/1000)}'
    cat steady.err; dmesg | grep -i -E 'nvme|i/o error|blk_update' | tail -5 || true ;;
esac

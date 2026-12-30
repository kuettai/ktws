#!/usr/bin/env bash
# perf-bench.sh - fio on two raw EBS devices, same tests, arms alternated. Runs ON the instance as root.
# THE DEVICES ARE OVERWRITTEN. Use new blank test volumes only.
#
# Usage: sudo ./perf-bench.sh <label1>=<volume-id1> <label2>=<volume-id2> [rounds] [runtime-s] [size]
#   e.g. sudo ./perf-bench.sh maz=vol-0aaa gp3=vol-0bbb 2 60 16G
# Each device is picked by its NVMe serial (the volume ID without the dash), never by its name.
# Output: one JSON line per test in ./perf.jsonl, and a summary table on stdout.
set -euo pipefail
ROUNDS=${3:-2}; RT=${4:-60}; SIZE=${5:-16G}
declare -A DEV
for arg in "$1" "$2"; do
  l=${arg%%=*}; v=${arg#*=}
  d=$(lsblk -dnpo NAME,SERIAL | awk -v s="${v/-/}" '$2==s {print $1}')
  [[ -b $d ]] || { echo "no device with serial ${v/-/}" >&2; exit 1; }
  [[ -z $(lsblk -nro MOUNTPOINT "$d" | tr -d '\n') ]] || { echo "$d is mounted" >&2; exit 1; }
  DEV[$l]=$d; echo "$l = $v = $d"
done

# Write the test range once, so reads hit written blocks (not never-written space).
# PREFILL=0 skips it on a second run over the same volumes.
for l in "${!DEV[@]}"; do
  [[ ${PREFILL:-1} == 0 ]] && break
  fio --name=prefill --filename="${DEV[$l]}" --size="$SIZE" --rw=write --bs=1M --iodepth=16 \
      --direct=1 --ioengine=libaio --refill_buffers --output-format=terse >/dev/null
  echo "prefilled $l"
done

# name:rw:bs:iodepth. Override with TESTS="..." and OUT=file for an extra run.
TESTS=${TESTS:-"randwrite4k_qd1:randwrite:4k:1 randwrite4k_qd32:randwrite:4k:32 randread4k_qd1:randread:4k:1 randread4k_qd32:randread:4k:32 seqwrite1m_qd16:write:1M:16"}
OUT=${OUT:-./perf.jsonl}
: > "$OUT"
for r in $(seq 1 "$ROUNDS"); do
  for t in $TESTS; do
    IFS=: read -r name rw bs qd <<<"$t"
    # Alternate which arm goes first each round, so drift over time hits both arms.
    arms=$( ((r % 2)) && echo "${!DEV[@]}" || echo "${!DEV[@]}" | tr ' ' '\n' | tac | tr '\n' ' ')
    for l in $arms; do
      fio --name="$name" --filename="${DEV[$l]}" --size="$SIZE" --rw="$rw" --bs="$bs" --iodepth="$qd" \
          --direct=1 --ioengine=libaio --time_based --runtime="$RT" --ramp_time=5 --refill_buffers \
          --randrepeat=0 --norandommap --percentile_list=50:99:99.9 --output-format=json \
        | jq -c --arg l "$l" --arg n "$name" --argjson r "$r" \
            '.jobs[0] | (if .read.iops > 0 then .read else .write end) as $x
             | {arm:$l, test:$n, round:$r, iops:($x.iops|floor), mbs:($x.bw_bytes/1e6*100|floor/100),
                p50_us:($x.clat_ns.percentile["50.000000"]/1000), p99_us:($x.clat_ns.percentile["99.000000"]/1000),
                p999_us:($x.clat_ns.percentile["99.900000"]/1000), mean_us:($x.clat_ns.mean/1000|floor)}' \
        | tee -a "$OUT"
    done
  done
done

echo "== mean over rounds"
jq -rs 'group_by(.test + .arm) | map({t:.[0].test, a:.[0].arm,
  iops:(map(.iops)|add/length|floor), mbs:(map(.mbs)|add/length*10|floor/10),
  p50:(map(.p50_us)|add/length|floor), p99:(map(.p99_us)|add/length|floor), p999:(map(.p999_us)|add/length|floor)})
  | sort_by(.t) | .[] | "\(.t)\t\(.a)\tIOPS \(.iops)\tMB/s \(.mbs)\tp50 \(.p50)us\tp99 \(.p99)us\tp99.9 \(.p999)us"' "$OUT"

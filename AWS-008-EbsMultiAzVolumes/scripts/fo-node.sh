#!/usr/bin/env bash
# fo-node.sh - instance side of the failover test. Runs ON an instance as root, from /root/aws008
# (seqwriter.py and seqcheck.py next to it). The device is picked by its NVMe serial.
#
#   fo-node.sh prep     <vol-id>          mkfs.ext4 (WIPES the volume) and mount at /mnt/fo
#   fo-node.sh start    <vol-id> [start]  mount if needed, start the writer in the background
#   fo-node.sh stop                       stop the writer, sync, unmount (planned failover)
#   fo-node.sh takeover <vol-id> [write-s] [wait-s]
#        background loop: try to mount every 0.2 s until the volume is active here, then
#        check the records on disk and start the writer at last+1. Logs times to takeover.log.
#   fo-node.sh report                     print ack log tail, takeover log, stalls, errors
set -uo pipefail
cd /root/aws008 || exit 1
MNT=/mnt/fo
dev() { lsblk -dnpo NAME,SERIAL | awk -v s="${1/-/}" '$2==s {print $1}'; }
now() { date +%s.%N; }

case ${1:?command} in
prep)
  d=$(dev "$2"); [[ -b $d ]] || { echo "no device for $2"; exit 1; }
  mkfs.ext4 -F -q -E nodiscard "$d" && mkdir -p $MNT && mount -o noatime "$d" $MNT && df -h $MNT ;;
start)
  d=$(dev "$2"); mountpoint -q $MNT || { mkdir -p $MNT; mount -o noatime "$d" $MNT; }
  nohup python3 seqwriter.py $MNT/records.dat acks.log --start "${3:-1}" > writer.out 2>&1 &
  echo $! > writer.pid; sleep 1; tail -2 acks.log ;;
stop)
  kill "$(cat writer.pid)" 2>/dev/null; sleep 0.5; sync; umount $MNT && echo "unmounted"
  grep '^ack' acks.log | tail -1 ;;
takeover)
  vol=$2; ws=${3:-60}; wait_s=${4:-600}
  # A file system left over from an earlier round (writer died on I/O errors) blocks the mount.
  if mountpoint -q $MNT; then umount $MNT 2>/dev/null || umount -l $MNT; fi
  cat > takeover.run <<EOF
d=\$(lsblk -dnpo NAME,SERIAL | awk -v s="${vol/-/}" '\$2==s {print \$1}')
echo "armed \$(date +%s.%N) dev=\$d" >> takeover.log
mkdir -p $MNT; t_end=\$(( \$(date +%s) + $wait_s ))
until timeout 5 mount -o noatime "\$d" $MNT 2>/dev/null; do
  (( \$(date +%s) > t_end )) && { echo "gave up \$(date +%s.%N)" >> takeover.log; exit 1; }
  sleep 0.2
done
echo "mounted \$(date +%s.%N)" >> takeover.log
python3 seqcheck.py $MNT/records.dat > check_at_takeover.json; cat check_at_takeover.json >> takeover.log
last=\$(python3 -c 'import json;print(json.load(open("check_at_takeover.json")).get("last",0))')
python3 seqwriter.py $MNT/records.dat acks.log --start \$((last+1)) --max-seconds $ws > writer.out 2>&1 &
echo \$! > writer.pid
echo "writer-started \$(date +%s.%N) from \$((last+1))" >> takeover.log
EOF
  nohup bash takeover.run > /dev/null 2>&1 &
  sleep 1; cat takeover.log ;;
report)
  echo "--- takeover.log"; cat takeover.log 2>/dev/null
  echo "--- acks.log: starts, ends, stalls, errors"; grep -v '^ack' acks.log 2>/dev/null
  echo "--- first and last ack of each writer run"
  awk '$1=="start"{if(f)print "run", f, l; f=""; next} $1=="ack"{if(!f)f=$2" @"$3; l=$2" @"$3} END{if(f)print "run", f, l}' acks.log 2>/dev/null
  echo "--- writer.out"; cat writer.out 2>/dev/null
  echo "--- dmesg nvme"; dmesg | grep -iE 'nvme|ext4|I/O error' | tail -8 ;;
esac

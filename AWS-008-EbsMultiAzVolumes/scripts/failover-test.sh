#!/usr/bin/env bash
# failover-test.sh - one failover round of a multi-AZ volume, from your laptop. Needs kit.env
# (from infra-up.sh), ssm-run.sh, and fo-node.sh/seqwriter.py/seqcheck.py on both instances
# (deploy them with: ./failover-test.sh deploy).
#
#   ./failover-test.sh deploy
#   ./failover-test.sh round <mode> <vol-id> <from-instance> <to-instance> <source-az-id>
#      mode  live     writer keeps running on <from> while you call FailoverVolumes
#            planned  stop the writer and unmount on <from> first, then fail over by instance ID
#            crash    force-stop <from> while it writes (like losing the AZ), wait until it is
#                     stopped, then fail over
# <to> must already have the volume attached (the standby attachment). It is armed first: it
# tries to mount every 0.2 s, and starts writing at last+1 as soon as the mount works.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
. ./kit.env
ssm() { bash "$here/ssm-run.sh" "$@"; }
now() { date +%s.%N; }
tmp=$(mktemp -d)

if [[ $1 == deploy ]]; then
  {
    echo "mkdir -p /root/aws008 && cd /root/aws008"
    for f in fo-node.sh seqwriter.py seqcheck.py; do
      echo "echo $(base64 -w0 "$here/$f") | base64 -d > $f"
    done
    echo "chmod +x fo-node.sh seqwriter.py seqcheck.py; ls -l"
  } > "$tmp/deploy.sh"
  for i in $I_A $I_B; do ssm "$i" "$tmp/deploy.sh" 60; done
  exit
fi

[[ $1 == round ]] || { echo "usage: deploy | round ..."; exit 1; }
MODE=$2; VOL=$3; FROM=$4; TO=$5; SRC=$6
node() { local i=$1; shift; echo "cd /root/aws008 && ./fo-node.sh $* 2>&1" > "$tmp/c.sh"; ssm "$i" "$tmp/c.sh" 120; }
nodeon() { local i=$1; shift; echo "cd /root/aws008 && $*" > "$tmp/c.sh"; ssm "$i" "$tmp/c.sh" 120; }

echo "== arm takeover on $TO"
nodeon "$TO" "rm -f takeover.log; ./fo-node.sh takeover $VOL 60 600"
case $MODE in
  planned) echo "== planned: stop writer, unmount on $FROM"; node "$FROM" stop ;;
  crash)
    echo "== crash: force-stop $FROM $(now)"
    aws ec2 stop-instances --region "$R" --instance-ids "$FROM" --force --query 'StoppingInstances[0].CurrentState.Name'
    aws ec2 wait instance-stopped --region "$R" --instance-ids "$FROM"; echo "stopped $(now)" ;;
  live) echo "== live: writer keeps running on $FROM" ;;
esac

T0=$(now)
if [[ $MODE == planned ]]; then
  aws ec2 failover-volumes --region "$R" --instance-id "$FROM" --source-active-availability-zone-id "$SRC" --output json
else
  aws ec2 failover-volumes --region "$R" --volume-id "$VOL" --source-active-availability-zone-id "$SRC" --output json
fi
T_API=$(now)
while :; do
  az=$(aws ec2 describe-volumes --region "$R" --volume-ids "$VOL" --query 'Volumes[0].AvailabilityZoneId' --output text)
  [[ $az != "$SRC" ]] && break; sleep 0.5
done
T1=$(now)
echo "failover_call=$T0 api_returned=$T_API describe_shows_swap=$T1 (active now $az)"
echo "api_s=$(awk -v a="$T0" -v b="$T_API" 'BEGIN{printf "%.2f", b-a}') swap_seen_s=$(awk -v a="$T0" -v b="$T1" 'BEGIN{printf "%.2f", b-a}')"
sleep 75   # let the new writer run (60 s) and finish
echo "== report $TO"; node "$TO" report
if [[ $MODE != crash ]]; then echo "== report $FROM"; node "$FROM" report; fi
echo "T0=$T0" > "last-round-$MODE.env"

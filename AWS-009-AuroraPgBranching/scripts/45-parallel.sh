#!/usr/bin/env bash
# Runs ON the load client. N branches at once (one per developer or agent), each timed to first
# query, then all deleted. Env: CLUSTER, N (default 5), MAXACU
set -euo pipefail
source /tmp/lib-client.sh
: "${N:=5}"
t0=$(now)
for k in $(seq 1 "$N"); do create_branch "$CLUSTER" "agent-$k" > "/tmp/par-$k.json" 2>/dev/null & done
wait
cat /tmp/par-*.json
echo "{\"parallel\":$N,\"all_ready_s\":$(since "$t0")}"
t1=$(now)
for k in $(seq 1 "$N"); do delete_branch "$CLUSTER" "agent-$k" >/dev/null 2>&1 & done
wait
echo "{\"parallel_delete\":$N,\"all_gone_s\":$(since "$t1")}"

#!/usr/bin/env bash
# Runs ON the load client. Test 4 baseline, "the old way": a private copy for one developer as
#   (a) snapshot -> restore to a new cluster + one provisioned writer, and
#   (b) an Aurora clone (copy-on-write) + one provisioned writer,
# timed from the API call to the first query. Leaves the copies running for 50-old-way-delete.
# Env: CLUSTER, SUBNETS (DB subnet group), SG, CLASS (default db.r7g.large)
set -euo pipefail
source /tmp/lib-client.sh
: "${CLASS:=db.r7g.large}"
A=(--region "$REGION"); TG=(--tags Key=Project,Value="$TAG")
waitc() { aws rds wait db-cluster-available "${A[@]}" --db-cluster-identifier "$1"; }
waiti() { while [ "$(aws rds describe-db-instances "${A[@]}" --db-instance-identifier "$1" --query 'DBInstances[0].DBInstanceStatus' --output text)" != available ]; do sleep 10; done; }
firstq() { local h; h=$(cluster_host "$1"); until psql -h "$h" -Atqc 'select 1' >/dev/null 2>&1; do sleep 2; done
  psql -h "$h" -Atqc "select count(*), sum(total) from orders where order_id between (select min(order_id) from orders)+1000000 and (select min(order_id) from orders)+1100000" >/dev/null; }

SNAP="$CLUSTER-snap"; RS="$CLUSTER-restored"; CL="$CLUSTER-clone"
(
  t0=$(now)
  aws rds create-db-cluster-snapshot "${A[@]}" --db-cluster-identifier "$CLUSTER" --db-cluster-snapshot-identifier "$SNAP" "${TG[@]}" >/dev/null
  aws rds wait db-cluster-snapshot-available "${A[@]}" --db-cluster-snapshot-identifier "$SNAP"
  t_snap=$(since "$t0"); t1=$(now)
  aws rds restore-db-cluster-from-snapshot "${A[@]}" --db-cluster-identifier "$RS" --snapshot-identifier "$SNAP" \
    --engine aurora-postgresql --db-subnet-group-name "$SUBNETS" --vpc-security-group-ids "$SG" "${TG[@]}" >/dev/null
  waitc "$RS"; t_cl=$(since "$t1")
  aws rds create-db-instance "${A[@]}" --db-instance-identifier "$RS-w1" --db-cluster-identifier "$RS" \
    --engine aurora-postgresql --db-instance-class "$CLASS" "${TG[@]}" >/dev/null
  waiti "$RS-w1"; t_inst=$(since "$t1"); firstq "$RS"
  echo "{\"way\":\"snapshot_restore\",\"cluster\":\"$CLUSTER\",\"t_snapshot\":$t_snap,\"t_restore_cluster\":$t_cl,\"t_restore_writer_available\":$t_inst,\"t_restore_first_query\":$(since "$t1"),\"t_total_incl_snapshot\":$(since "$t0")}"
) &
(
  t0=$(now)
  aws rds restore-db-cluster-to-point-in-time "${A[@]}" --db-cluster-identifier "$CL" --source-db-cluster-identifier "$CLUSTER" \
    --restore-type copy-on-write --use-latest-restorable-time --db-subnet-group-name "$SUBNETS" --vpc-security-group-ids "$SG" "${TG[@]}" >/dev/null
  waitc "$CL"; t_cl=$(since "$t0")
  aws rds create-db-instance "${A[@]}" --db-instance-identifier "$CL-w1" --db-cluster-identifier "$CL" \
    --engine aurora-postgresql --db-instance-class "$CLASS" "${TG[@]}" >/dev/null
  waiti "$CL-w1"; t_inst=$(since "$t0"); firstq "$CL"
  echo "{\"way\":\"clone\",\"cluster\":\"$CLUSTER\",\"t_clone_cluster\":$t_cl,\"t_writer_available\":$t_inst,\"t_first_query\":$(since "$t0")}"
) &
wait

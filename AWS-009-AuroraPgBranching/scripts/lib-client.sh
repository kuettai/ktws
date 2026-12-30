# Sourced ON the load client. Common helpers.
export PATH=/usr/local/bin:$PATH PGSSLMODE=require PGUSER=postgres PGDATABASE=retail PGCONNECT_TIMEOUT=3
PGPASSWORD=$(aws secretsmanager get-secret-value --region "$REGION" --secret-id "$SECRET_ID" --query SecretString --output text)
export PGPASSWORD
now() { date +%s.%N; }
since() { awk -v a="$1" -v b="$(now)" 'BEGIN{printf "%.1f", b-a}'; }
cluster_host() { aws rds describe-db-clusters --region "$REGION" --db-cluster-identifier "$1" --query 'DBClusters[0].Endpoint' --output text; }
branch_json() { aws rds describe-branches --region "$REGION" --db-cluster-identifier "$1" --branch-name "$2" --query 'Branches[0]' --output json 2>/dev/null || echo null; }

# create_branch CLUSTER NAME -> prints timings; sets B_HOST, B_ARN
#   t_api: CreateBranch returned; t_avail: DescribeBranches says available;
#   t_conn: first successful `select 1`; t_q: first real query on parent data finished.
create_branch() {
  local cl=$1 name=$2 t0 out st ep="" t_api t_avail="" t_conn="" t_q
  t0=$(now)
  out=$(aws rds create-branch --region "$REGION" --source-db-cluster-identifier "$cl" --branch-name "$name" \
        --ttl-seconds "${TTL:-7200}" --scaling-configuration "MaxCapacity=${MAXACU:-8},SecondsUntilAutoPause=300" \
        --tags Key=Project,Value="$TAG" --output json)
  t_api=$(since "$t0")
  echo "$out" | jq -c '.Branch // . | {Status,Endpoint,TtlSeconds,ScalingConfiguration}' >&2
  B_ARN=$(echo "$out" | jq -r '(.Branch // .).BranchArn')
  while :; do
    j=$(branch_json "$cl" "$name"); st=$(echo "$j" | jq -r .Status); ep=$(echo "$j" | jq -r '.Endpoint // empty')
    if [ -n "$ep" ] && [ -z "$t_conn" ] && psql -h "$ep" -Atqc 'select 1' >/dev/null 2>&1; then t_conn=$(since "$t0"); fi
    [ "$st" = available ] && [ -z "$t_avail" ] && t_avail=$(since "$t0")
    [ -n "$t_avail" ] && [ -n "$t_conn" ] && break
    sleep 2
  done
  B_HOST=$ep
  psql -h "$ep" -Atqc "select count(*), sum(total) from orders where order_id between (select min(order_id) from orders)+1000000 and (select min(order_id) from orders)+1100000" >/dev/null
  t_q=$(since "$t0")
  echo "{\"cluster\":\"$cl\",\"branch\":\"$name\",\"t_api\":$t_api,\"t_available\":$t_avail,\"t_connect\":$t_conn,\"t_first_query\":$t_q}"
}

delete_branch() {  # delete_branch CLUSTER NAME -> seconds until DescribeBranches no longer lists it
  local cl=$1 name=$2 t0
  t0=$(now)
  # The user guide shows `delete-branch --branch-arn`; CLI 2.44 wants the cluster id + branch name.
  aws rds delete-branch --region "$REGION" --db-cluster-identifier "$cl" --branch-name "$name" --output json | jq -c '(.Branch // .) | {Status}' >&2
  while [ "$(branch_json "$cl" "$name" | jq -r '.Status // "gone"')" != gone ]; do sleep 3; done
  echo "{\"deleted\":\"$name\",\"t_delete\":$(since "$t0")}"
}

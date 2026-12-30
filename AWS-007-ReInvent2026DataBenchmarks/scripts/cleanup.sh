#!/usr/bin/env bash
# Deletes every AWS resource the re:Invent recap benchmarks created in us-east-1
# (tag Project=reinvent-recap-bench). Uses the same bucket names as common.sh, so set the same
# STAGE_BUCKET / FILES_BUCKET / B1_TABLE_BUCKET / B3_TABLE_BUCKET values you used for setup.
# It cannot be undone: tables, buckets (all object versions), the Aurora cluster (no final
# snapshot) and the file system are gone afterwards. The KMS key is scheduled for deletion in 7 days.
# Every command names its resource and --region us-east-1 literally. Nothing relies on word splitting.
. "$(dirname "$0")/common.sh"
set +e   # keep going when one resource is already gone
echo "Account $ACCOUNT, region us-east-1. This deletes all benchmark resources listed in scripts/cleanup.sh."
read -r -p "Type 'delete reinvent-recap-bench' to continue: " ans
[ "$ans" = "delete reinvent-recap-bench" ] || { echo "aborted"; exit 1; }

empty_versioned_bucket() {  # deletes every object version and delete marker, then the bucket
  local b="$1"
  aws s3api head-bucket --region us-east-1 --bucket "$b" 2>/dev/null || return 0
  python3 - "$b" <<'EOF'
import json, subprocess, sys
b = sys.argv[1]
while True:
    out = subprocess.run(["aws", "s3api", "list-object-versions", "--region", "us-east-1", "--bucket", b,
                          "--max-items", "1000", "--output", "json"], capture_output=True, text=True, check=True).stdout
    d = json.loads(out or "{}")
    objs = [{"Key": o["Key"], "VersionId": o["VersionId"]} for o in d.get("Versions", []) + d.get("DeleteMarkers", [])]
    if not objs:
        break
    subprocess.run(["aws", "s3api", "delete-objects", "--region", "us-east-1", "--bucket", b,
                    "--delete", json.dumps({"Objects": objs, "Quiet": True})], check=True)
EOF
  aws s3api delete-bucket --region us-east-1 --bucket "$b"
}

delete_table_bucket() {  # deletes all tables, namespaces, then the table bucket
  local arn="$1" ns t
  aws s3tables get-table-bucket --region us-east-1 --table-bucket-arn "$arn" >/dev/null 2>&1 || return 0
  aws s3tables list-namespaces --region us-east-1 --table-bucket-arn "$arn" --query 'namespaces[].namespace[0]' --output text | tr "\t" "\n" | while IFS= read -r ns; do { [ -n "$ns" ] && [ "$ns" != None ]; } || continue
    aws s3tables list-tables --region us-east-1 --table-bucket-arn "$arn" --namespace "$ns" --query 'tables[].name' --output text | tr "\t" "\n" | while IFS= read -r t; do { [ -n "$t" ] && [ "$t" != None ]; } || continue
      aws s3tables delete-table --region us-east-1 --table-bucket-arn "$arn" --namespace "$ns" --name "$t"
    done
    aws s3tables delete-namespace --region us-east-1 --table-bucket-arn "$arn" --namespace "$ns"
  done
  aws s3tables delete-table-bucket --region us-east-1 --table-bucket-arn "$arn"
}

delete_role() {  # detaches managed policies, deletes inline policies, deletes the role
  local r="$1" p
  aws iam get-role --role-name "$r" >/dev/null 2>&1 || return 0
  aws iam list-attached-role-policies --role-name "$r" --query 'AttachedPolicies[].PolicyArn' --output text | tr "\t" "\n" | while IFS= read -r p; do { [ -n "$p" ] && [ "$p" != None ]; } || continue
    aws iam detach-role-policy --role-name "$r" --policy-arn "$p"
  done
  aws iam list-role-policies --role-name "$r" --query 'PolicyNames[]' --output text | tr "\t" "\n" | while IFS= read -r p; do { [ -n "$p" ] && [ "$p" != None ]; } || continue
    aws iam delete-role-policy --role-name "$r" --policy-name "$p"
  done
  aws iam delete-role --role-name "$r"
}

echo "== Bench 3: Aurora -> S3 Tables"
INT=$(aws rds describe-integrations --region us-east-1 --query "Integrations[?IntegrationName=='rrb-b3-integration'].IntegrationArn | [0]" --output text)
if [ "$INT" != "None" ]; then
  aws rds delete-integration --region us-east-1 --integration-identifier "$INT" >/dev/null
  while [ "$(aws rds describe-integrations --region us-east-1 --query "length(Integrations[?IntegrationName=='rrb-b3-integration'])" --output text)" != "0" ]; do sleep 20; done
fi
if aws rds describe-db-clusters --region us-east-1 --db-cluster-identifier rrb-b3-aurora >/dev/null 2>&1; then
  if [ "$(aws rds describe-db-clusters --region us-east-1 --db-cluster-identifier rrb-b3-aurora --query 'DBClusters[0].Status' --output text)" = "stopped" ]; then
    aws rds start-db-cluster --region us-east-1 --db-cluster-identifier rrb-b3-aurora >/dev/null
    aws rds wait db-instance-available --region us-east-1 --db-instance-identifier rrb-b3-aurora-1
  fi
  aws rds delete-db-instance --region us-east-1 --db-instance-identifier rrb-b3-aurora-1 >/dev/null
  aws rds wait db-instance-deleted --region us-east-1 --db-instance-identifier rrb-b3-aurora-1
  aws rds delete-db-cluster --region us-east-1 --db-cluster-identifier rrb-b3-aurora --skip-final-snapshot >/dev/null
  while aws rds describe-db-clusters --region us-east-1 --db-cluster-identifier rrb-b3-aurora >/dev/null 2>&1; do sleep 20; done
fi
aws rds delete-db-cluster-parameter-group --region us-east-1 --db-cluster-parameter-group-name rrb-b3-params 2>/dev/null
aws rds delete-db-subnet-group --region us-east-1 --db-subnet-group-name rrb-b3-subnets 2>/dev/null
delete_table_bucket "arn:aws:s3tables:us-east-1:$ACCOUNT:bucket/$B3_TABLE_BUCKET"
KEY=$(aws kms list-aliases --region us-east-1 --query "Aliases[?AliasName=='alias/rrb-b3-export'].TargetKeyId | [0]" --output text)
if [ "$KEY" != "None" ]; then
  aws kms delete-alias --region us-east-1 --alias-name alias/rrb-b3-export
  aws kms schedule-key-deletion --region us-east-1 --key-id "$KEY" --pending-window-in-days 7 >/dev/null
fi
delete_role rrb-b3-export

echo "== Bench 1: PutRows vs Firehose"
aws firehose delete-delivery-stream --region us-east-1 --delivery-stream-name rrb-b1-iceberg 2>/dev/null
aws lambda delete-function --region us-east-1 --function-name rrb-b1-producer 2>/dev/null
aws logs delete-log-group --region us-east-1 --log-group-name /aws/lambda/rrb-b1-producer 2>/dev/null
delete_table_bucket "arn:aws:s3tables:us-east-1:$ACCOUNT:bucket/$B1_TABLE_BUCKET"
delete_role rrb-b1-firehose
delete_role rrb-b1-producer

echo "== Bench 2: S3 Files"
RT=$(aws bedrock-agentcore-control list-agent-runtimes --region us-east-1 --query "agentRuntimes[?agentRuntimeName=='rrb_b2_public'].agentRuntimeId | [0]" --output text 2>/dev/null)
if [ -n "$RT" ] && [ "$RT" != "None" ]; then
  aws bedrock-agentcore-control delete-agent-runtime --region us-east-1 --agent-runtime-id "$RT" >/dev/null
  # wait until the runtime is gone: it holds the S3 Files access point deleted below
  while aws bedrock-agentcore-control get-agent-runtime --region us-east-1 --agent-runtime-id "$RT" >/dev/null 2>&1; do sleep 10; done
  aws logs delete-log-group --region us-east-1 --log-group-name "/aws/bedrock-agentcore/runtimes/$RT-DEFAULT" 2>/dev/null
fi
aws lambda delete-function --region us-east-1 --function-name rrb-b2-vpc-reader 2>/dev/null
aws logs delete-log-group --region us-east-1 --log-group-name /aws/lambda/rrb-b2-vpc-reader 2>/dev/null
FS=$(aws s3files list-file-systems --region us-east-1 --query "fileSystems[?bucket=='arn:aws:s3:::$FILES_BUCKET'].fileSystemId | [0]" --output text)
if [ -n "$FS" ] && [ "$FS" != "None" ]; then
  aws s3files list-mount-targets --region us-east-1 --file-system-id "$FS" --query 'mountTargets[].mountTargetId' --output text | tr "\t" "\n" | while IFS= read -r mt; do { [ -n "$mt" ] && [ "$mt" != None ]; } || continue
    aws s3files delete-mount-target --region us-east-1 --mount-target-id "$mt"
  done
  aws s3files list-access-points --region us-east-1 --file-system-id "$FS" --query 'accessPoints[].accessPointId' --output text | tr "\t" "\n" | while IFS= read -r ap; do { [ -n "$ap" ] && [ "$ap" != None ]; } || continue
    aws s3files delete-access-point --region us-east-1 --access-point-id "$ap"
  done
  while [ "$(aws s3files list-mount-targets --region us-east-1 --file-system-id "$FS" --query 'length(mountTargets)' --output text)" != "0" ]; do sleep 15; done
  aws s3files delete-file-system --region us-east-1 --file-system-id "$FS"
fi
# Lambda VPC network interfaces can take up to ~20 minutes to release after the function is deleted.
VPC=$(aws ec2 describe-vpcs --region us-east-1 --filters Name=is-default,Values=true --query 'Vpcs[0].VpcId' --output text)
for name in rrb-b2-mounttarget rrb-b2-lambda rrb-b3-aurora; do
  SG=$(aws ec2 describe-security-groups --region us-east-1 --filters "Name=group-name,Values=$name" "Name=vpc-id,Values=$VPC" --query 'SecurityGroups[0].GroupId' --output text)
  { [ -z "$SG" ] || [ "$SG" = "None" ]; } && continue
  for i in {1..40}; do
    aws ec2 delete-security-group --region us-east-1 --group-id "$SG" 2>/dev/null && break
    echo "waiting for $name ($SG) network interfaces to release..."; sleep 30
  done
done
aws ec2 describe-vpc-endpoints --region us-east-1 --filters Name=tag:Project,Values=reinvent-recap-bench --query 'VpcEndpoints[].VpcEndpointId' --output text | tr "\t" "\n" | while IFS= read -r ep; do { [ -n "$ep" ] && [ "$ep" != None ]; } || continue
  aws ec2 delete-vpc-endpoints --region us-east-1 --vpc-endpoint-ids "$ep" >/dev/null
done
delete_role rrb-b2-agent
delete_role rrb-b2-lambda
delete_role rrb-b2-s3files
empty_versioned_bucket "$FILES_BUCKET"

echo "== Bench 4: Athena engine v3 vs DuckDB"
for wg in rrb-b4-prep rrb-b4-v3 rrb-b4-duckdb; do
  aws athena delete-work-group --region us-east-1 --work-group "$wg" --recursive-delete-option 2>/dev/null
done
for db in rrb_tpch_raw rrb_tpch_sf10 rrb_tpch_sf100; do
  aws glue delete-database --region us-east-1 --name "$db" 2>/dev/null
done

echo "== Shared staging bucket (Athena results, TPC-H Parquet, Aurora exports, Firehose errors)"
empty_versioned_bucket "$STAGE_BUCKET"

echo "== Left over (should be empty):"
aws resourcegroupstaggingapi get-resources --region us-east-1 --tag-filters Key=Project,Values=reinvent-recap-bench --query 'ResourceTagMappingList[].ResourceARN' --output text
echo "done"

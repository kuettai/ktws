#!/usr/bin/env bash
# Bench 3 setup: Aurora PostgreSQL Serverless v2 + table bucket + Aurora -> S3 Tables integration (new path)
# and a KMS key + IAM role for Aurora export to S3 (old path). Re-runnable: skips what exists.
# Connects with the RDS Data API, so the cluster needs no public access and no inbound rule.
. "$(dirname "$0")/../common.sh"
B=3
CL=rrb-b3-aurora
INST=rrb-b3-aurora-1
PG=rrb-b3-params
SNG=rrb-b3-subnets
TB="$B3_TABLE_BUCKET"
DB=benchdb
OUT="$BENCH_DIR/3-aurora-s3tables/state.env"
ensure_stage_bucket

VPC=$(aws ec2 describe-vpcs --region us-east-1 --filters Name=is-default,Values=true --query 'Vpcs[0].VpcId' --output text)
SUBNETS=$(aws ec2 describe-subnets --region us-east-1 --filters Name=vpc-id,Values="$VPC" \
          --query 'Subnets[?AvailabilityZone!=`us-east-1e`].SubnetId' --output text)

# 1. security group with no inbound rules (Data API needs none)
SG=$(aws ec2 describe-security-groups --region us-east-1 --filters Name=group-name,Values=rrb-b3-aurora Name=vpc-id,Values="$VPC" --query 'SecurityGroups[0].GroupId' --output text)
if [ "$SG" = "None" ]; then
  SG=$(aws ec2 create-security-group --region us-east-1 --group-name rrb-b3-aurora --vpc-id "$VPC" \
       --description "bench3 aurora, no inbound" \
       --tag-specifications "ResourceType=security-group,Tags=[{Key=Project,Value=$PROJECT},{Key=Bench,Value=$B}]" \
       --query GroupId --output text)
fi

# 2. subnet group + parameter group (logical replication on, as the integration needs)
aws rds describe-db-subnet-groups --region us-east-1 --db-subnet-group-name "$SNG" >/dev/null 2>&1 || \
  aws rds create-db-subnet-group --region us-east-1 --db-subnet-group-name "$SNG" \
    --db-subnet-group-description "bench3" --subnet-ids $SUBNETS --tags $(tags_kv $B) >/dev/null
if ! aws rds describe-db-cluster-parameter-groups --region us-east-1 --db-cluster-parameter-group-name "$PG" >/dev/null 2>&1; then
  aws rds create-db-cluster-parameter-group --region us-east-1 --db-cluster-parameter-group-name "$PG" \
    --db-parameter-group-family aurora-postgresql18 --description "bench3 s3 tables integration" --tags $(tags_kv $B) >/dev/null
  aws rds modify-db-cluster-parameter-group --region us-east-1 --db-cluster-parameter-group-name "$PG" --parameters \
    "ParameterName=rds.logical_replication,ParameterValue=1,ApplyMethod=pending-reboot" \
    "ParameterName=aurora.enhanced_logical_replication,ParameterValue=1,ApplyMethod=pending-reboot" \
    "ParameterName=aurora.logical_replication_backup,ParameterValue=0,ApplyMethod=pending-reboot" \
    "ParameterName=aurora.logical_replication_globaldb,ParameterValue=0,ApplyMethod=pending-reboot" >/dev/null
fi

# 3. cluster + one serverless instance
T0=$(date +%s)
if ! aws rds describe-db-clusters --region us-east-1 --db-cluster-identifier "$CL" >/dev/null 2>&1; then
  aws rds create-db-cluster --region us-east-1 --db-cluster-identifier "$CL" --engine aurora-postgresql \
    --engine-version 18.6 --master-username pgadmin --manage-master-user-password --database-name "$DB" \
    --db-subnet-group-name "$SNG" --vpc-security-group-ids "$SG" --db-cluster-parameter-group-name "$PG" \
    --serverless-v2-scaling-configuration MinCapacity=0.5,MaxCapacity=4 --enable-http-endpoint \
    --storage-encrypted --backup-retention-period 1 --tags $(tags_kv $B) >/dev/null
  aws rds create-db-instance --region us-east-1 --db-instance-identifier "$INST" --db-cluster-identifier "$CL" \
    --engine aurora-postgresql --db-instance-class db.serverless --tags $(tags_kv $B) >/dev/null
fi
aws rds wait db-instance-available --region us-east-1 --db-instance-identifier "$INST"
# reboot once so the pending-reboot parameters apply
PEND=$(aws rds describe-db-clusters --region us-east-1 --db-cluster-identifier "$CL" --query 'DBClusters[0].DBClusterMembers[0].DBClusterParameterGroupStatus' --output text)
if [ "$PEND" != "in-sync" ]; then
  aws rds reboot-db-instance --region us-east-1 --db-instance-identifier "$INST" >/dev/null
  sleep 30
  aws rds wait db-instance-available --region us-east-1 --db-instance-identifier "$INST"
fi
log "cluster ready after $(( $(date +%s) - T0 )) s"

CL_ARN=$(aws rds describe-db-clusters --region us-east-1 --db-cluster-identifier "$CL" --query 'DBClusters[0].DBClusterArn' --output text)
SECRET=$(aws rds describe-db-clusters --region us-east-1 --db-cluster-identifier "$CL" --query 'DBClusters[0].MasterUserSecret.SecretArn' --output text)

# 4. target table bucket + resource policy for the integration's service principal
TB_ARN="arn:aws:s3tables:us-east-1:$ACCOUNT:bucket/$TB"
aws s3tables get-table-bucket --region us-east-1 --table-bucket-arn "$TB_ARN" >/dev/null 2>&1 || \
  aws s3tables create-table-bucket --region us-east-1 --name "$TB" --tags "$(tags_map $B)" >/dev/null
cat > "$WORK/b3-tb-policy.json" <<EOF
{"Version":"2012-10-17","Statement":[
 {"Sid":"IntegrationBucket","Effect":"Allow","Principal":{"Service":"export.rds.amazonaws.com"},
  "Action":["s3tables:GetTableBucket","s3tables:CreateNamespace","s3tables:GetNamespace","s3tables:ListNamespaces","s3tables:CreateTable","s3tables:ListTables"],
  "Resource":"$TB_ARN",
  "Condition":{"StringEquals":{"aws:SourceAccount":"$ACCOUNT"},"ArnEquals":{"aws:SourceArn":"$CL_ARN"}}},
 {"Sid":"IntegrationTables","Effect":"Allow","Principal":{"Service":"export.rds.amazonaws.com"},
  "Action":["s3tables:GetTable","s3tables:GetTableMetadataLocation","s3tables:UpdateTableMetadataLocation","s3tables:GetTableData","s3tables:PutTableData","s3tables:DeleteTable","s3tables:RenameTable","s3tables:GetTableMaintenanceConfiguration","s3tables:PutTableMaintenanceConfiguration"],
  "Resource":"$TB_ARN/table/*",
  "Condition":{"StringEquals":{"aws:SourceAccount":"$ACCOUNT"},"ArnEquals":{"aws:SourceArn":"$CL_ARN"}}}]}
EOF
aws s3tables put-table-bucket-policy --region us-east-1 --table-bucket-arn "$TB_ARN" --resource-policy "file://$WORK/b3-tb-policy.json"

# 5. source table (primary key required)
sql() { aws rds-data execute-statement --region us-east-1 --resource-arn "$CL_ARN" --secret-arn "$SECRET" --database "$DB" --sql "$1" "${@:2}"; }
sql "CREATE TABLE IF NOT EXISTS public.orders (order_id BIGINT PRIMARY KEY, store_id INT NOT NULL, sku TEXT NOT NULL, qty INT NOT NULL, amount NUMERIC(10,2) NOT NULL, customer_email TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now())" >/dev/null
sql "INSERT INTO public.orders (order_id,store_id,sku,qty,amount,customer_email) SELECT g, 1+(g%1000), 'SKU-'||(g%5000), 1+(g%5), round((random()*50)::numeric,2), 'user'||g||'@example.com' FROM generate_series(1,100000) g ON CONFLICT DO NOTHING" >/dev/null

# 6. integration (new path): replicate benchdb, drop the PII column at the source
INT_ARN=$(aws rds describe-integrations --region us-east-1 --query "Integrations[?IntegrationName=='rrb-b3-integration'].IntegrationArn" --output text)
if [ -z "$INT_ARN" ]; then
  T1=$(date +%s)
  INT_ARN=$(aws rds create-integration --region us-east-1 --integration-name rrb-b3-integration \
    --source-arn "$CL_ARN" --target-arn "$TB_ARN" --tags $(tags_kv $B) \
    --data-rules '[{"Database":"*","Schema":"*","Table":"*","Properties":{"TargetPrefix":"bench","ExcludeColumns":["*"]}},{"Database":"benchdb","Schema":"public","Table":"*","Properties":{"IncludeColumns":["*"]}},{"Database":"*","Schema":"*","Table":"*","Properties":{"ExcludeColumns":["customer_email"]}}]' \
    --query IntegrationArn --output text)
  while [ "$(aws rds describe-integrations --region us-east-1 --integration-identifier "$INT_ARN" --query 'Integrations[0].Status' --output text)" = "creating" ]; do sleep 30; done
  echo "integration_create_to_active_s=$(( $(date +%s) - T1 ))" >> "$OUT.timings"
fi
aws rds describe-integrations --region us-east-1 --integration-identifier "$INT_ARN" --query 'Integrations[0].[Status,Errors]' --output text

# 7. old path: KMS key + IAM role for Aurora export to S3 (Parquet)
KEY=$(aws kms list-aliases --region us-east-1 --query "Aliases[?AliasName=='alias/rrb-b3-export'].TargetKeyId" --output text)
if [ -z "$KEY" ]; then
  KEY=$(aws kms create-key --region us-east-1 --description "bench3 aurora export" \
        --tags TagKey=Project,TagValue=$PROJECT TagKey=Bench,TagValue=$B --query KeyMetadata.KeyId --output text)
  aws kms create-alias --region us-east-1 --alias-name alias/rrb-b3-export --target-key-id "$KEY"
fi
if ! aws iam get-role --role-name rrb-b3-export >/dev/null 2>&1; then
  aws iam create-role --role-name rrb-b3-export --tags $(tags_kv $B) \
    --assume-role-policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"export.rds.amazonaws.com"},"Action":"sts:AssumeRole"}]}' >/dev/null
  aws iam put-role-policy --role-name rrb-b3-export --policy-name s3 --policy-document \
    "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Action\":[\"s3:PutObject*\",\"s3:ListBucket\",\"s3:GetObject*\",\"s3:DeleteObject*\",\"s3:GetBucketLocation\"],\"Resource\":[\"arn:aws:s3:::$STAGE_BUCKET\",\"arn:aws:s3:::$STAGE_BUCKET/b3-export/*\"]}]}"
fi

cat > "$OUT" <<EOF
CL_ARN=$CL_ARN
SECRET=$SECRET
TB_ARN=$TB_ARN
INT_ARN=$INT_ARN
KMS_KEY=$KEY
EXPORT_ROLE=arn:aws:iam::$ACCOUNT:role/rrb-b3-export
EOF
log "bench3 setup done: $OUT"

#!/usr/bin/env bash
# Bench 1 setup: table bucket $B1_TABLE_BUCKET (default rrb-b1-events), namespace "bench", two identical Iceberg tables:
#   events_putrows  (new path: S3 Tables PutRows)
#   events_firehose (old path: Amazon Data Firehose -> Apache Iceberg Tables destination)
# plus one producer Lambda (in-Region, so client network is the same for both paths).
# Needs: table buckets integrated with AWS analytics services in us-east-1 (s3tablescatalog exists).
. "$(dirname "$0")/../common.sh"
B=1
TB="$B1_TABLE_BUCKET"
TB_ARN="arn:aws:s3tables:us-east-1:$ACCOUNT:bucket/$TB"
HERE="$BENCH_DIR/1-putrows"
ensure_stage_bucket; ensure_venv

aws s3tables get-table-bucket --region us-east-1 --table-bucket-arn "$TB_ARN" >/dev/null 2>&1 || \
  aws s3tables create-table-bucket --region us-east-1 --name "$TB" --tags "$(tags_map $B)" >/dev/null
aws s3tables get-namespace --region us-east-1 --table-bucket-arn "$TB_ARN" --namespace bench >/dev/null 2>&1 || \
  aws s3tables create-namespace --region us-east-1 --table-bucket-arn "$TB_ARN" --namespace bench >/dev/null
SCHEMA='{"iceberg":{"schema":{"fields":[
 {"name":"event_id","type":"string","required":true},
 {"name":"store_id","type":"int","required":true},
 {"name":"customer_id","type":"long"},
 {"name":"sku","type":"string","required":true},
 {"name":"qty","type":"int","required":true},
 {"name":"amount","type":"decimal(10,2)","required":true},
 {"name":"event_type","type":"string","required":true},
 {"name":"event_ts","type":"timestamptz","required":true}]}}}'
for t in events_putrows events_firehose; do
  aws s3tables get-table --region us-east-1 --table-bucket-arn "$TB_ARN" --namespace bench --name "$t" >/dev/null 2>&1 || \
    aws s3tables create-table --region us-east-1 --table-bucket-arn "$TB_ARN" --namespace bench --name "$t" \
      --format ICEBERG --metadata "$SCHEMA" --tags "$(tags_map $B)" >/dev/null
done

trust() { echo "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Principal\":{\"Service\":\"$1\"},\"Action\":\"sts:AssumeRole\"}]}"; }

# Firehose role + stream (old path). Buffer interval 0 s = Firehose's fastest delivery setting.
FROLE=rrb-b1-firehose
if ! aws iam get-role --role-name $FROLE >/dev/null 2>&1; then
  aws iam create-role --role-name $FROLE --tags $(tags_kv $B) --assume-role-policy-document "$(trust firehose.amazonaws.com)" >/dev/null
  aws iam put-role-policy --role-name $FROLE --policy-name bench1 --policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[
   {\"Effect\":\"Allow\",\"Action\":[\"glue:GetTable\",\"glue:GetDatabase\",\"glue:UpdateTable\"],\"Resource\":[\"arn:aws:glue:us-east-1:$ACCOUNT:catalog/s3tablescatalog/*\",\"arn:aws:glue:us-east-1:$ACCOUNT:catalog/s3tablescatalog\",\"arn:aws:glue:us-east-1:$ACCOUNT:catalog\",\"arn:aws:glue:us-east-1:$ACCOUNT:database/*\",\"arn:aws:glue:us-east-1:$ACCOUNT:table/*/*\"]},
   {\"Effect\":\"Allow\",\"Action\":[\"s3tables:*\"],\"Resource\":[\"$TB_ARN\",\"$TB_ARN/*\"]},
   {\"Effect\":\"Allow\",\"Action\":[\"lakeformation:GetDataAccess\"],\"Resource\":\"*\"},
   {\"Effect\":\"Allow\",\"Action\":[\"s3:AbortMultipartUpload\",\"s3:GetBucketLocation\",\"s3:GetObject\",\"s3:ListBucket\",\"s3:ListBucketMultipartUploads\",\"s3:PutObject\"],\"Resource\":[\"arn:aws:s3:::$STAGE_BUCKET\",\"arn:aws:s3:::$STAGE_BUCKET/b1-firehose/*\"]},
   {\"Effect\":\"Allow\",\"Action\":[\"logs:PutLogEvents\",\"logs:CreateLogStream\"],\"Resource\":\"*\"}]}"
  sleep 15
fi
if ! aws firehose describe-delivery-stream --region us-east-1 --delivery-stream-name rrb-b1-iceberg >/dev/null 2>&1; then
  aws firehose create-delivery-stream --region us-east-1 --delivery-stream-name rrb-b1-iceberg \
    --delivery-stream-type DirectPut --tags Key=Project,Value=$PROJECT Key=Bench,Value=$B \
    --iceberg-destination-configuration "{
      \"RoleARN\":\"arn:aws:iam::$ACCOUNT:role/$FROLE\",
      \"CatalogConfiguration\":{\"CatalogARN\":\"arn:aws:glue:us-east-1:$ACCOUNT:catalog/s3tablescatalog/$TB\"},
      \"DestinationTableConfigurationList\":[{\"DestinationDatabaseName\":\"bench\",\"DestinationTableName\":\"events_firehose\"}],
      \"BufferingHints\":{\"IntervalInSeconds\":0,\"SizeInMBs\":128},
      \"RetryOptions\":{\"DurationInSeconds\":300},
      \"S3BackupMode\":\"FailedDataOnly\",
      \"S3Configuration\":{\"RoleARN\":\"arn:aws:iam::$ACCOUNT:role/$FROLE\",\"BucketARN\":\"arn:aws:s3:::$STAGE_BUCKET\",\"Prefix\":\"b1-firehose/errors/\",\"ErrorOutputPrefix\":\"b1-firehose/errors2/\"}}" >/dev/null
fi

# Producer Lambda (Python 3.13, 3008 MB). Bundles a current boto3: the runtime's copy predates PutRows.
LROLE=rrb-b1-producer
if ! aws iam get-role --role-name $LROLE >/dev/null 2>&1; then
  aws iam create-role --role-name $LROLE --tags $(tags_kv $B) --assume-role-policy-document "$(trust lambda.amazonaws.com)" >/dev/null
  aws iam attach-role-policy --role-name $LROLE --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
  aws iam put-role-policy --role-name $LROLE --policy-name bench1 --policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[
   {\"Effect\":\"Allow\",\"Action\":[\"s3tables:PutTableData\",\"s3tables:GetTableData\",\"s3tables:GetTableMetadataLocation\",\"s3tables:UpdateTableMetadataLocation\",\"s3tables:GetChannel\"],\"Resource\":\"$TB_ARN/table/*\"},
   {\"Effect\":\"Allow\",\"Action\":[\"firehose:PutRecordBatch\"],\"Resource\":\"arn:aws:firehose:us-east-1:$ACCOUNT:deliverystream/rrb-b1-iceberg\"}]}"
  sleep 15
fi
PKG="$WORK/b1-pkg"; rm -rf "$PKG"; mkdir -p "$PKG"
"$WORK/venv/bin/pip" -q install --target "$PKG" boto3
cp "$HERE/producer/handler.py" "$PKG/"
(cd "$PKG" && "$PY" -c "import shutil; shutil.make_archive('../b1-producer','zip','.')")
if aws lambda get-function --region us-east-1 --function-name rrb-b1-producer >/dev/null 2>&1; then
  aws lambda update-function-code --region us-east-1 --function-name rrb-b1-producer --zip-file "fileb://$WORK/b1-producer.zip" >/dev/null
else
  aws lambda create-function --region us-east-1 --function-name rrb-b1-producer --runtime python3.13 \
    --handler handler.handler --role "arn:aws:iam::$ACCOUNT:role/$LROLE" --memory-size 3008 --timeout 900 \
    --zip-file "fileb://$WORK/b1-producer.zip" --tags "Project=$PROJECT,Bench=$B" >/dev/null
fi
aws lambda wait function-updated-v2 --region us-east-1 --function-name rrb-b1-producer
aws firehose describe-delivery-stream --region us-east-1 --delivery-stream-name rrb-b1-iceberg --query 'DeliveryStreamDescription.DeliveryStreamStatus' --output text
echo "TB_ARN=$TB_ARN" > "$HERE/state.env"
log "bench1 setup done"

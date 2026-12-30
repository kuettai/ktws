#!/usr/bin/env bash
# Bench 2 setup.
#   shared: versioned S3 bucket, S3 Files file system + access point (/agent, uid/gid 1000)
#   old path (VPC): 2 security groups + NFS rule, a mount target per used AZ, Lambda in the VPC
#   new path (no VPC): IAM role with s3files + s3files-endpoint actions, AgentCore Runtime
#     with networkMode PUBLIC and platform version V2. The agent code zip is built from code/
#     and uploaded to the staging bucket.
# Every step's wall time goes to setup_steps.csv.  usage: ./setup.sh [old|new|both]
. "$(dirname "$0")/../common.sh"
B=2; WHICH=${1:-both}
HERE="$BENCH_DIR/2-s3files"; ensure_venv
FSB="$FILES_BUCKET"
STEPS="$HERE/setup_steps.csv"; [ -f "$STEPS" ] || echo "run_utc,path,step,seconds" > "$STEPS"
step() { local _p=$1 _s=$2; shift 2; local _t=$(now_ms); "$@"; echo "$(date -u +%FT%TZ),$_p,$_s,$(awk "BEGIN{print ($(now_ms)-$_t)/1000}")" >> "$STEPS"; }
trust() { echo "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Principal\":{\"Service\":\"$1\"},\"Action\":\"sts:AssumeRole\"}]}"; }

# ---------- shared: bucket + file system + access point ----------
if ! aws s3api head-bucket --region us-east-1 --bucket "$FSB" >/dev/null 2>&1; then
  aws s3api create-bucket --region us-east-1 --bucket "$FSB" >/dev/null
  aws s3api put-bucket-tagging --region us-east-1 --bucket "$FSB" --tagging "TagSet=[{Key=Project,Value=$PROJECT},{Key=Bench,Value=$B}]"
  aws s3api put-public-access-block --region us-east-1 --bucket "$FSB" \
    --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
  aws s3api put-bucket-versioning --region us-east-1 --bucket "$FSB" --versioning-configuration Status=Enabled
fi
if ! aws iam get-role --role-name rrb-b2-s3files >/dev/null 2>&1; then
  aws iam create-role --role-name rrb-b2-s3files --tags $(tags_kv $B) --assume-role-policy-document \
    "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Principal\":{\"Service\":\"elasticfilesystem.amazonaws.com\"},\"Action\":\"sts:AssumeRole\",\"Condition\":{\"StringEquals\":{\"aws:SourceAccount\":\"$ACCOUNT\"},\"ArnLike\":{\"aws:SourceArn\":\"arn:aws:s3files:us-east-1:$ACCOUNT:file-system/*\"}}}]}" >/dev/null
  aws iam put-role-policy --role-name rrb-b2-s3files --policy-name bucket --policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[
    {\"Effect\":\"Allow\",\"Action\":[\"s3:ListBucket\",\"s3:ListBucketVersions\"],\"Resource\":\"arn:aws:s3:::$FSB\"},
    {\"Effect\":\"Allow\",\"Action\":[\"s3:AbortMultipartUpload\",\"s3:DeleteObject*\",\"s3:GetObject*\",\"s3:List*\",\"s3:PutObject*\"],\"Resource\":\"arn:aws:s3:::$FSB/*\"},
    {\"Effect\":\"Allow\",\"Action\":[\"events:DeleteRule\",\"events:DisableRule\",\"events:EnableRule\",\"events:PutRule\",\"events:PutTargets\",\"events:RemoveTargets\"],\"Condition\":{\"StringEquals\":{\"events:ManagedBy\":\"elasticfilesystem.amazonaws.com\"}},\"Resource\":\"arn:aws:events:*:*:rule/DO-NOT-DELETE-S3-Files*\"},
    {\"Effect\":\"Allow\",\"Action\":[\"events:DescribeRule\",\"events:ListRuleNamesByTarget\",\"events:ListRules\",\"events:ListTargetsByRule\"],\"Resource\":\"arn:aws:events:*:*:rule/*\"}]}"
  sleep 15
fi
FS=$(aws s3files list-file-systems --region us-east-1 --query "fileSystems[?bucket=='arn:aws:s3:::$FSB'].fileSystemId | [0]" --output text 2>/dev/null || echo None)
if [ "$FS" = "None" ] || [ -z "$FS" ]; then
  mkfs() {
    FS=$(aws s3files create-file-system --region us-east-1 --bucket "arn:aws:s3:::$FSB" --prefix fs/ \
         --role-arn "arn:aws:iam::$ACCOUNT:role/rrb-b2-s3files" --tags "key=Project,value=$PROJECT" "key=Bench,value=$B" \
         --query fileSystemId --output text)
    until [ "$(aws s3files get-file-system --region us-east-1 --file-system-id "$FS" --query status --output text)" = "available" ]; do sleep 5; done
  }
  step shared create_file_system mkfs
fi
AP=$(aws s3files list-access-points --region us-east-1 --file-system-id "$FS" --query 'accessPoints[0].accessPointArn' --output text 2>/dev/null || echo None)
if [ "$AP" = "None" ] || [ -z "$AP" ]; then
  mkap() {
    AP=$(aws s3files create-access-point --region us-east-1 --file-system-id "$FS" --posix-user uid=1000,gid=1000 \
      --root-directory 'path=/agent,creationPermissions={ownerUid=1000,ownerGid=1000,permissions=755}' \
      --tags "key=Project,value=$PROJECT" "key=Bench,value=$B" --query accessPointArn --output text)
    until [ "$(aws s3files get-access-point --region us-east-1 --access-point-id "${AP##*/}" --query status --output text 2>/dev/null)" = "available" ]; do sleep 3; done
  }
  step shared create_access_point mkap
fi
FS_ARN="arn:aws:s3files:us-east-1:$ACCOUNT:file-system/$FS"
echo "FSB=$FSB" > "$HERE/state.env"; echo "FS=$FS" >> "$HERE/state.env"; echo "AP=$AP" >> "$HERE/state.env"

# ---------- old path: VPC networking + Lambda in the VPC ----------
if [ "$WHICH" != new ]; then
  VPC=$(aws ec2 describe-vpcs --region us-east-1 --filters Name=is-default,Values=true --query 'Vpcs[0].VpcId' --output text)
  SUBS=$(aws ec2 describe-subnets --region us-east-1 --filters Name=vpc-id,Values="$VPC" Name=availability-zone,Values=us-east-1a,us-east-1b --query 'Subnets[].SubnetId' --output text)
  sg() {  # sg <name>
    local id; id=$(aws ec2 describe-security-groups --region us-east-1 --filters Name=group-name,Values="$1" Name=vpc-id,Values="$VPC" --query 'SecurityGroups[0].GroupId' --output text)
    [ "$id" != None ] && { echo "$id"; return; }
    aws ec2 create-security-group --region us-east-1 --group-name "$1" --vpc-id "$VPC" --description "bench2 $1" \
      --tag-specifications "ResourceType=security-group,Tags=[{Key=Project,Value=$PROJECT},{Key=Bench,Value=$B}]" --query GroupId --output text
  }
  mksg() {
    SG_L=$(sg rrb-b2-lambda); SG_M=$(sg rrb-b2-mounttarget)
    aws ec2 authorize-security-group-ingress --region us-east-1 --group-id "$SG_M" --protocol tcp --port 2049 --source-group "$SG_L" >/dev/null 2>&1 || true
  }
  step old security_groups_and_nfs_rule mksg
  mkmt() {
    for sub in $SUBS; do
      if [ -z "$(aws s3files list-mount-targets --region us-east-1 --file-system-id "$FS" --query "mountTargets[?subnetId=='$sub'].mountTargetId" --output text)" ]; then
        aws s3files create-mount-target --region us-east-1 --file-system-id "$FS" --subnet-id "$sub" --security-groups "$SG_M" >/dev/null
      fi
    done
    until [ "$(aws s3files list-mount-targets --region us-east-1 --file-system-id "$FS" --query "length(mountTargets[?status!='available'])" --output text)" = "0" ]; do sleep 10; done
  }
  step old mount_targets_2_az_until_available mkmt
  # Lambda's S3 Files direct reads (default for >= 512 MB memory) stream from S3, so a VPC function
  # with no internet route needs an S3 gateway endpoint; without one the mount times out
  # (S3FilesMountTimeoutException, seen 7 Dec 2026).
  mkvpce() {
    if [ "$(aws ec2 describe-vpc-endpoints --region us-east-1 --filters Name=vpc-id,Values="$VPC" Name=service-name,Values=com.amazonaws.us-east-1.s3 --query 'length(VpcEndpoints)' --output text)" = "0" ]; then
      RTB=$(aws ec2 describe-route-tables --region us-east-1 --filters Name=vpc-id,Values="$VPC" Name=association.main,Values=true --query 'RouteTables[0].RouteTableId' --output text)
      aws ec2 create-vpc-endpoint --region us-east-1 --vpc-id "$VPC" --vpc-endpoint-type Gateway \
        --service-name com.amazonaws.us-east-1.s3 --route-table-ids "$RTB" \
        --tag-specifications "ResourceType=vpc-endpoint,Tags=[{Key=Project,Value=$PROJECT},{Key=Bench,Value=$B},{Key=Name,Value=rrb-b2-s3-gateway}]" >/dev/null
    fi
  }
  step old s3_gateway_endpoint mkvpce
  if ! aws iam get-role --role-name rrb-b2-lambda >/dev/null 2>&1; then
    aws iam create-role --role-name rrb-b2-lambda --tags $(tags_kv $B) --assume-role-policy-document "$(trust lambda.amazonaws.com)" >/dev/null
    aws iam attach-role-policy --role-name rrb-b2-lambda --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaVPCAccessExecutionRole
    aws iam put-role-policy --role-name rrb-b2-lambda --policy-name s3files --policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[
      {\"Effect\":\"Allow\",\"Action\":[\"s3files:ClientMount\",\"s3files:ClientWrite\",\"s3files:ClientRootAccess\",\"s3files:GetAccessPoint\"],\"Resource\":[\"$FS_ARN\",\"$FS_ARN/*\"]},
      {\"Effect\":\"Allow\",\"Action\":[\"s3:GetObject\",\"s3:GetObjectVersion\",\"s3:ListBucket\"],\"Resource\":[\"arn:aws:s3:::$FSB\",\"arn:aws:s3:::$FSB/*\"]}]}"
    sleep 15
  fi
  PKG="$WORK/b2-lambda"; rm -rf "$PKG"; mkdir -p "$PKG"; cp "$HERE/code/fsbench.py" "$HERE/code/lambda_handler.py" "$PKG/"
  (cd "$PKG" && "$PY" -c "import shutil; shutil.make_archive('../b2-lambda','zip','.')")
  mkfn() {
    if ! aws lambda get-function --region us-east-1 --function-name rrb-b2-vpc-reader >/dev/null 2>&1; then
      aws lambda create-function --region us-east-1 --function-name rrb-b2-vpc-reader --runtime python3.13 \
        --handler lambda_handler.handler --role "arn:aws:iam::$ACCOUNT:role/rrb-b2-lambda" --memory-size 2048 --timeout 900 \
        --zip-file "fileb://$WORK/b2-lambda.zip" --tags "Project=$PROJECT,Bench=$B" \
        --vpc-config "SubnetIds=$(echo $SUBS | tr ' ' ','),SecurityGroupIds=$SG_L" \
        --file-system-configs "Arn=$AP,LocalMountPath=/mnt/data" >/dev/null
    fi
    aws lambda wait function-active-v2 --region us-east-1 --function-name rrb-b2-vpc-reader
  }
  step old lambda_create_in_vpc_until_active mkfn
fi

# ---------- new path: AgentCore Runtime, networkMode PUBLIC ----------
if [ "$WHICH" != old ]; then
  ZIPKEY=code/b2/agent.zip
  # AgentCore Runtime code zip: main.py + fsbench.py at the zip root.
  ensure_stage_bucket
  if ! aws s3api head-object --region us-east-1 --bucket "$STAGE_BUCKET" --key "$ZIPKEY" >/dev/null 2>&1; then
    APKG="$WORK/b2-agent"; rm -rf "$APKG"; mkdir -p "$APKG"; cp "$HERE/code/main.py" "$HERE/code/fsbench.py" "$APKG/"
    (cd "$APKG" && "$PY" -c "import shutil; shutil.make_archive('../b2-agent','zip','.')")
    aws s3 cp "$WORK/b2-agent.zip" "s3://$STAGE_BUCKET/$ZIPKEY" --region us-east-1 >/dev/null
  fi
  mkrole() {
  if ! aws iam get-role --role-name rrb-b2-agent >/dev/null 2>&1; then
    aws iam create-role --role-name rrb-b2-agent --tags $(tags_kv $B) --assume-role-policy-document "$(trust bedrock-agentcore.amazonaws.com)" >/dev/null
    aws iam put-role-policy --role-name rrb-b2-agent --policy-name s3files-endpoint --policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[
      {\"Effect\":\"Allow\",\"Action\":[\"s3files:CreateMountSession\"],\"Resource\":\"$FS_ARN\"},
      {\"Effect\":\"Allow\",\"Action\":[\"s3files:ClientMount\",\"s3files:ClientWrite\",\"s3files-endpoint:ClientMount\",\"s3files-endpoint:ClientWrite\"],\"Resource\":\"$FS_ARN\"},
      {\"Effect\":\"Allow\",\"Action\":[\"s3files:GetAccessPoint\"],\"Resource\":[\"$FS_ARN\",\"$AP\"]},
      {\"Effect\":\"Allow\",\"Action\":[\"s3:GetObject\"],\"Resource\":\"arn:aws:s3:::$STAGE_BUCKET/$ZIPKEY\"},
      {\"Effect\":\"Allow\",\"Action\":[\"s3:GetObject\",\"s3:GetObjectVersion\",\"s3:ListBucket\"],\"Resource\":[\"arn:aws:s3:::$FSB\",\"arn:aws:s3:::$FSB/*\"]},
      {\"Effect\":\"Allow\",\"Action\":[\"logs:CreateLogGroup\",\"logs:CreateLogStream\",\"logs:PutLogEvents\",\"logs:DescribeLogStreams\",\"logs:DescribeLogGroups\"],\"Resource\":\"*\"}]}"
    sleep 15
  fi
  }
  step new iam_role_s3files_endpoint mkrole
  mkrt() {
    RT=$(aws bedrock-agentcore-control list-agent-runtimes --region us-east-1 --query "agentRuntimes[?agentRuntimeName=='rrb_b2_public'].agentRuntimeArn | [0]" --output text)
    if [ "$RT" = None ]; then
      RT=$(aws bedrock-agentcore-control create-agent-runtime --region us-east-1 --agent-runtime-name rrb_b2_public \
        --agent-runtime-artifact "{\"codeConfiguration\":{\"code\":{\"s3\":{\"bucket\":\"$STAGE_BUCKET\",\"prefix\":\"$ZIPKEY\"}},\"runtime\":\"PYTHON_3_13\",\"entryPoint\":[\"main.py\"]}}" \
        --role-arn "arn:aws:iam::$ACCOUNT:role/rrb-b2-agent" --network-configuration '{"networkMode":"PUBLIC"}' --platform-version V2 \
        --filesystem-configurations "[{\"s3FilesAccessPoint\":{\"accessPointArn\":\"$AP\",\"mountPath\":\"/mnt/data\"}}]" \
        --tags "{\"Project\":\"$PROJECT\",\"Bench\":\"$B\"}" --query agentRuntimeArn --output text)
    fi
    while :; do
      s=$(aws bedrock-agentcore-control get-agent-runtime --region us-east-1 --agent-runtime-id "${RT##*/}" --query status --output text)
      [ "$s" = READY ] && break
      case "$s" in *FAILED*) aws bedrock-agentcore-control get-agent-runtime --region us-east-1 --agent-runtime-id "${RT##*/}" --query failureReason --output text >&2; exit 4;; esac
      sleep 5
    done
    grep -q "^RT=" "$HERE/state.env" || echo "RT=$RT" >> "$HERE/state.env"
  }
  step new agentcore_runtime_public_until_ready mkrt
fi
log "bench2 setup ($WHICH) done"

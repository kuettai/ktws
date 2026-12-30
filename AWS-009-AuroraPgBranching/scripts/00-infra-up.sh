#!/usr/bin/env bash
# Build the test bed: a private VPC (no internet), VPC endpoints, one EC2 load client
# reached by SSM, a master-password secret, and two Aurora PostgreSQL 17 parent clusters.
# Every resource gets the tag Project=$TAG. IDs go to $STATE (a shell file other scripts source).
#
# Usage: REGION=us-east-2 STATE=./state.env ./00-infra-up.sh
set -euo pipefail
: "${REGION:=us-east-2}"          # branching preview: us-east-2, eu-central-1, ap-south-1
: "${TAG:=ktws-live-aws009}"
: "${STATE:=./state.env}"
: "${ENGINE_VERSION:=17.12}"
: "${PARENT_CLASS_SMALL:=db.r7g.large}"   # 10 GB parent
: "${PARENT_CLASS_BIG:=db.r7g.xlarge}"    # 100 GB parent (faster bulk load)
: "${CLIENT_TYPE:=c7g.xlarge}"
A=(--region "$REGION")
T="Key=Project,Value=$TAG"
tagspec() { echo "ResourceType=$1,Tags=[{Key=Project,Value=$TAG},{Key=Name,Value=$TAG-$2}]"; }
save() { echo "$1=$2" >> "$STATE"; export "$1=$2"; }
: > "$STATE"; save REGION "$REGION"; save TAG "$TAG"

AZ1=$(aws ec2 describe-availability-zones "${A[@]}" --query 'AvailabilityZones[0].ZoneName' --output text)
AZ2=$(aws ec2 describe-availability-zones "${A[@]}" --query 'AvailabilityZones[1].ZoneName' --output text)

VPC=$(aws ec2 create-vpc "${A[@]}" --cidr-block 10.90.0.0/16 --tag-specifications "$(tagspec vpc vpc)" --query Vpc.VpcId --output text)
save VPC "$VPC"
aws ec2 modify-vpc-attribute "${A[@]}" --vpc-id "$VPC" --enable-dns-hostnames
aws ec2 modify-vpc-attribute "${A[@]}" --vpc-id "$VPC" --enable-dns-support
SUB1=$(aws ec2 create-subnet "${A[@]}" --vpc-id "$VPC" --cidr-block 10.90.1.0/24 --availability-zone "$AZ1" --tag-specifications "$(tagspec subnet a)" --query Subnet.SubnetId --output text)
SUB2=$(aws ec2 create-subnet "${A[@]}" --vpc-id "$VPC" --cidr-block 10.90.2.0/24 --availability-zone "$AZ2" --tag-specifications "$(tagspec subnet b)" --query Subnet.SubnetId --output text)
save SUB1 "$SUB1"; save SUB2 "$SUB2"
RTB=$(aws ec2 describe-route-tables "${A[@]}" --filters Name=vpc-id,Values="$VPC" --query 'RouteTables[0].RouteTableId' --output text)
aws ec2 create-tags "${A[@]}" --resources "$RTB" --tags "$T"
save RTB "$RTB"

# One security group for everything: members may talk to each other (Postgres 5432, HTTPS 443).
SG=$(aws ec2 create-security-group "${A[@]}" --vpc-id "$VPC" --group-name "$TAG-sg" --description "$TAG internal only" \
  --tag-specifications "$(tagspec security-group sg)" --query GroupId --output text)
save SG "$SG"
aws ec2 authorize-security-group-ingress "${A[@]}" --group-id "$SG" \
  --ip-permissions "IpProtocol=tcp,FromPort=5432,ToPort=5432,UserIdGroupPairs=[{GroupId=$SG}]" \
                   "IpProtocol=tcp,FromPort=443,ToPort=443,UserIdGroupPairs=[{GroupId=$SG}]" >/dev/null

# Endpoints: SSM (3), RDS API (branch calls from the client), Secrets Manager; S3 gateway for dnf + logs.
EPS=""
for svc in ssm ssmmessages ec2messages rds secretsmanager; do
  id=$(aws ec2 create-vpc-endpoint "${A[@]}" --vpc-id "$VPC" --vpc-endpoint-type Interface \
    --service-name "com.amazonaws.$REGION.$svc" --subnet-ids "$SUB1" --security-group-ids "$SG" \
    --private-dns-enabled --tag-specifications "$(tagspec vpc-endpoint "$svc")" --query VpcEndpoint.VpcEndpointId --output text)
  EPS="$EPS $id"
done
id=$(aws ec2 create-vpc-endpoint "${A[@]}" --vpc-id "$VPC" --vpc-endpoint-type Gateway \
  --service-name "com.amazonaws.$REGION.s3" --route-table-ids "$RTB" \
  --tag-specifications "$(tagspec vpc-endpoint s3)" --query VpcEndpoint.VpcEndpointId --output text)
save EPS "\"${EPS# } $id\""

# Logs bucket (private, tagged).
ACCT=$(aws sts get-caller-identity --query Account --output text)
BUCKET="$TAG-$(echo "$ACCT$REGION" | sha1sum | cut -c1-10)"
aws s3api create-bucket "${A[@]}" --bucket "$BUCKET" --create-bucket-configuration LocationConstraint="$REGION" >/dev/null
aws s3api put-public-access-block "${A[@]}" --bucket "$BUCKET" --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-tagging "${A[@]}" --bucket "$BUCKET" --tagging "TagSet=[{Key=Project,Value=$TAG}]"
save BUCKET "$BUCKET"

# Master password in Secrets Manager (never in a script or a log).
PW=$(python3 -c 'import secrets,string;a=string.ascii_letters+string.digits;print("".join(secrets.choice(a) for _ in range(32)))')
SECRET_ARN=$(aws secretsmanager create-secret "${A[@]}" --name "$TAG-master" --secret-string "$PW" --tags "$T" --query ARN --output text)
save SECRET_ID "$TAG-master"

# EC2 role: SSM core + only what the load client needs.
ROLE="$TAG-client"
aws iam create-role --role-name "$ROLE" --tags "$T" --assume-role-policy-document \
  '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ec2.amazonaws.com"},"Action":"sts:AssumeRole"}]}' >/dev/null
aws iam attach-role-policy --role-name "$ROLE" --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
aws iam put-role-policy --role-name "$ROLE" --policy-name client --policy-document "$(cat <<EOF
{"Version":"2012-10-17","Statement":[
 {"Effect":"Allow","Action":["rds:CreateBranch","rds:DeleteBranch","rds:DescribeBranches","rds:DescribeDBClusters","rds:DescribeDBInstances","rds:AddTagsToResource",
   "rds:CreateDBClusterSnapshot","rds:DescribeDBClusterSnapshots","rds:RestoreDBClusterFromSnapshot","rds:RestoreDBClusterToPointInTime","rds:CreateDBInstance"],"Resource":"*"},
 {"Effect":"Allow","Action":"secretsmanager:GetSecretValue","Resource":"$SECRET_ARN"},
 {"Effect":"Allow","Action":["s3:PutObject","s3:GetObject","s3:ListBucket"],"Resource":["arn:aws:s3:::$BUCKET","arn:aws:s3:::$BUCKET/*"]}]}
EOF
)"
aws iam create-instance-profile --instance-profile-name "$ROLE" --tags "$T" >/dev/null
aws iam add-role-to-instance-profile --instance-profile-name "$ROLE" --role-name "$ROLE"
save ROLE "$ROLE"
sleep 15   # instance profile propagation

AMI=$(aws ssm get-parameter "${A[@]}" --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64 --query Parameter.Value --output text)
IID=$(aws ec2 run-instances "${A[@]}" --image-id "$AMI" --instance-type "$CLIENT_TYPE" --subnet-id "$SUB1" \
  --security-group-ids "$SG" --iam-instance-profile Name="$ROLE" --metadata-options HttpTokens=required \
  --block-device-mappings 'DeviceName=/dev/xvda,Ebs={VolumeSize=30,VolumeType=gp3,Encrypted=true}' \
  --tag-specifications "$(tagspec instance client)" "$(tagspec volume client)" --query 'Instances[0].InstanceId' --output text)
save IID "$IID"

# Aurora: subnet group, then two parents with one writer each.
aws rds create-db-subnet-group "${A[@]}" --db-subnet-group-name "$TAG-subnets" --db-subnet-group-description "$TAG" \
  --subnet-ids "$SUB1" "$SUB2" --tags "$T" >/dev/null
# Do NOT pass --storage-encrypted: in the preview, CreateBranch refuses a cluster encrypted with
# aws/rds or a customer managed key (InvalidBranchSource). Without the flag the cluster is still
# encrypted at rest, with an AWS owned key (StorageEncryptionType=sse-rds), and branching works.
for p in p10 p100; do
  cl="$TAG-$p"; cls=$PARENT_CLASS_SMALL; [ "$p" = p100 ] && cls=$PARENT_CLASS_BIG
  aws rds create-db-cluster "${A[@]}" --db-cluster-identifier "$cl" --engine aurora-postgresql --engine-version "$ENGINE_VERSION" \
    --master-username postgres --master-user-password "$PW" --db-subnet-group-name "$TAG-subnets" \
    --vpc-security-group-ids "$SG" --backup-retention-period 1 --database-name retail \
    --tags "$T" >/dev/null
  aws rds create-db-instance "${A[@]}" --db-instance-identifier "$cl-w1" --db-cluster-identifier "$cl" \
    --engine aurora-postgresql --db-instance-class "$cls" --tags "$T" >/dev/null
done
save P10 "$TAG-p10"; save P100 "$TAG-p100"
echo "infra requested; state in $STATE"

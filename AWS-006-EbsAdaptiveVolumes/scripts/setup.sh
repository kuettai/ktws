#!/usr/bin/env bash
# Create the test kit: SSM role, security group, VPC endpoints for SSM + S3, one instance.
# Everything gets the tag Project=$TAG so teardown.sh can find it.
#   REGION=us-east-1 AZ=us-east-1a ./setup.sh
# Prints the IDs as shell variables; save them: ./setup.sh | tee kit.env
set -euo pipefail
REGION=${REGION:-us-east-1}
AZ=${AZ:-us-east-1a}
TAG=${TAG:-ktws-live-aws006}
ITYPE=${ITYPE:-c7g.12xlarge}
ROLE=ktws-aws006-ssm
R="--region $REGION"
T="{Key=Project,Value=$TAG}"

VPC=$(aws ec2 describe-vpcs $R --filters Name=is-default,Values=true --query 'Vpcs[0].VpcId' --output text)
SUBNET=$(aws ec2 describe-subnets $R --filters Name=vpc-id,Values=$VPC Name=availability-zone,Values=$AZ \
  --query 'Subnets[0].SubnetId' --output text)
RTB=$(aws ec2 describe-route-tables $R --filters Name=vpc-id,Values=$VPC Name=association.main,Values=true \
  --query 'RouteTables[0].RouteTableId' --output text)

# 1. Instance role: SSM only. Snapshots and metrics are read from the laptop, not the instance.
if ! aws iam get-role --role-name $ROLE >/dev/null 2>&1; then
  aws iam create-role --role-name $ROLE --tags Key=Project,Value=$TAG --assume-role-policy-document \
    '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ec2.amazonaws.com"},"Action":"sts:AssumeRole"}]}' >/dev/null
  aws iam attach-role-policy --role-name $ROLE --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
  aws iam create-instance-profile --instance-profile-name $ROLE --tags Key=Project,Value=$TAG >/dev/null
  aws iam add-role-to-instance-profile --instance-profile-name $ROLE --role-name $ROLE
  sleep 15   # instance profile takes a moment to be usable
fi

# 2. Security groups: instance (no inbound), endpoints (443 from the instance group only).
SG_I=$(aws ec2 create-security-group $R --vpc-id $VPC --group-name aws006-instance --description "aws006 instance, no inbound" \
  --tag-specifications "ResourceType=security-group,Tags=[$T]" --query GroupId --output text)
SG_E=$(aws ec2 create-security-group $R --vpc-id $VPC --group-name aws006-endpoints --description "aws006 endpoints, 443 from instance" \
  --tag-specifications "ResourceType=security-group,Tags=[$T]" --query GroupId --output text)
aws ec2 authorize-security-group-ingress $R --group-id $SG_E --protocol tcp --port 443 --source-group $SG_I >/dev/null

# 3. Endpoints. The account blocks inbound internet (VPC Block Public Access), so SSM needs them.
EPS=""
for svc in ssm ssmmessages ec2messages; do
  EPS="$EPS $(aws ec2 create-vpc-endpoint $R --vpc-id $VPC --vpc-endpoint-type Interface \
    --service-name com.amazonaws.$REGION.$svc --subnet-ids $SUBNET --security-group-ids $SG_E --private-dns-enabled \
    --tag-specifications "ResourceType=vpc-endpoint,Tags=[$T]" --query VpcEndpoint.VpcEndpointId --output text)"
done
EPS="$EPS $(aws ec2 create-vpc-endpoint $R --vpc-id $VPC --vpc-endpoint-type Gateway \
  --service-name com.amazonaws.$REGION.s3 --route-table-ids $RTB \
  --tag-specifications "ResourceType=vpc-endpoint,Tags=[$T]" --query VpcEndpoint.VpcEndpointId --output text)"

# 4. Instance: Amazon Linux 2023 arm64, gp3 root.
AMI=$(aws ssm get-parameter $R --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64 \
  --query Parameter.Value --output text)
IID=$(aws ec2 run-instances $R --image-id $AMI --instance-type $ITYPE --subnet-id $SUBNET \
  --security-group-ids $SG_I --iam-instance-profile Name=$ROLE --metadata-options HttpTokens=required \
  --block-device-mappings 'DeviceName=/dev/xvda,Ebs={VolumeSize=30,VolumeType=gp3,DeleteOnTermination=true}' \
  --tag-specifications "ResourceType=instance,Tags=[$T,{Key=Name,Value=aws006-bench}]" "ResourceType=volume,Tags=[$T]" \
  --query 'Instances[0].InstanceId' --output text)

cat <<EOF
REGION=$REGION
AZ=$AZ
VPC=$VPC
SUBNET=$SUBNET
SG_I=$SG_I
SG_E=$SG_E
EPS="$(echo $EPS)"
AMI=$AMI
IID=$IID
EOF

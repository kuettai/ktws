#!/usr/bin/env bash
# infra-up.sh - build the test kit for the EBS multi-AZ benchmark. Runs on your laptop.
#
# Makes: one VPC, two private subnets (one per AZ), a security group, SSM interface endpoints
# (ssm, ssmmessages, ec2messages) and an S3 gateway endpoint (so dnf can install fio),
# an instance role with AmazonSSMManagedInstanceCore, and two instances: one in the active AZ,
# one in the standby AZ. No public IPs, no inbound ports from the internet.
# Everything is tagged Project=$PROJECT_TAG. Writes the IDs to ./kit.env.
#
# Usage: R=us-east-1 AZ_A=use1-az1 AZ_B=use1-az2 ./infra-up.sh
set -euo pipefail
R=${R:-us-east-1}
AZ_A=${AZ_A:-use1-az1}       # active AZ (ID, not name)
AZ_B=${AZ_B:-use1-az2}       # standby AZ
TYPE=${TYPE:-m7i.2xlarge}
PROJECT_TAG=${PROJECT_TAG:-ktws-live-aws008}
ROLE=${ROLE:-ktws-aws008-ssm}
T="Key=Project,Value=$PROJECT_TAG"
tags() { echo "ResourceType=$1,Tags=[{$T},{Key=Name,Value=$2}]"; }
ec2() { aws ec2 --region "$R" "$@"; }

VPC=$(ec2 create-vpc --cidr-block 10.80.0.0/16 --tag-specifications "$(tags vpc aws008)" --query Vpc.VpcId --output text)
ec2 modify-vpc-attribute --vpc-id "$VPC" --enable-dns-hostnames
SUB_A=$(ec2 create-subnet --vpc-id "$VPC" --cidr-block 10.80.1.0/24 --availability-zone-id "$AZ_A" \
  --tag-specifications "$(tags subnet aws008-a)" --query Subnet.SubnetId --output text)
SUB_B=$(ec2 create-subnet --vpc-id "$VPC" --cidr-block 10.80.2.0/24 --availability-zone-id "$AZ_B" \
  --tag-specifications "$(tags subnet aws008-b)" --query Subnet.SubnetId --output text)
RT=$(ec2 describe-route-tables --filters Name=vpc-id,Values="$VPC" --query 'RouteTables[0].RouteTableId' --output text)
ec2 create-tags --resources "$RT" --tags "$T"

SG=$(ec2 create-security-group --vpc-id "$VPC" --group-name aws008-sg --description "aws008 instances and endpoints" \
  --tag-specifications "$(tags security-group aws008-sg)" --query GroupId --output text)
# HTTPS from inside the group only (instances -> endpoints). Default egress stays open (VPC only, no IGW).
ec2 authorize-security-group-ingress --group-id "$SG" --protocol tcp --port 443 --source-group "$SG" >/dev/null
# ICMP inside the group only, to ping the standby instance for the zone-to-zone round trip.
ec2 authorize-security-group-ingress --group-id "$SG" \
  --ip-permissions "IpProtocol=icmp,FromPort=-1,ToPort=-1,UserIdGroupPairs=[{GroupId=$SG}]" >/dev/null

for s in ssm ssmmessages ec2messages; do
  ec2 create-vpc-endpoint --vpc-id "$VPC" --vpc-endpoint-type Interface --service-name "com.amazonaws.$R.$s" \
    --subnet-ids "$SUB_A" "$SUB_B" --security-group-ids "$SG" --private-dns-enabled \
    --tag-specifications "$(tags vpc-endpoint aws008-$s)" --query VpcEndpoint.VpcEndpointId --output text
done
ec2 create-vpc-endpoint --vpc-id "$VPC" --vpc-endpoint-type Gateway --service-name "com.amazonaws.$R.s3" \
  --route-table-ids "$RT" --tag-specifications "$(tags vpc-endpoint aws008-s3)" --query VpcEndpoint.VpcEndpointId --output text

aws iam create-role --role-name "$ROLE" --tags "$T" --assume-role-policy-document \
  '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ec2.amazonaws.com"},"Action":"sts:AssumeRole"}]}' >/dev/null
aws iam attach-role-policy --role-name "$ROLE" --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
aws iam create-instance-profile --instance-profile-name "$ROLE" --tags "$T" >/dev/null
aws iam add-role-to-instance-profile --instance-profile-name "$ROLE" --role-name "$ROLE"
sleep 15   # instance profile propagation

AMI=$(aws ssm get-parameter --region "$R" --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64 \
  --query Parameter.Value --output text)
run() { # run <subnet> <name>
  ec2 run-instances --image-id "$AMI" --instance-type "$TYPE" --subnet-id "$1" --security-group-ids "$SG" \
    --iam-instance-profile Name="$ROLE" --metadata-options HttpTokens=required \
    --user-data $'#!/bin/bash\ndnf install -y fio jq nvme-cli python3' \
    --tag-specifications "$(tags instance "$2")" "$(tags volume "$2-root")" --query 'Instances[0].InstanceId' --output text
}
I_A=$(run "$SUB_A" aws008-active)
I_B=$(run "$SUB_B" aws008-standby)
cat > kit.env <<EOF
R=$R
AZ_A=$AZ_A
AZ_B=$AZ_B
VPC=$VPC
SUB_A=$SUB_A
SUB_B=$SUB_B
SG=$SG
RT=$RT
ROLE=$ROLE
I_A=$I_A
I_B=$I_B
EOF
cat kit.env

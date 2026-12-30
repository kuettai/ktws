#!/usr/bin/env bash
# Deletes everything 00-infra-up.sh and the tests made, then checks by tag and by ID.
# Only touches resources tagged Project=$TAG or named $TAG-*. Usage: STATE=./state.env ./90-teardown.sh
set -uo pipefail
source "${STATE:-./state.env}"
A=(--region "$REGION")
clusters() { aws rds describe-db-clusters "${A[@]}" --query "DBClusters[?starts_with(DBClusterIdentifier,'$TAG-')].DBClusterIdentifier" --output text; }

# 1. branches (on every one of our clusters)
for c in $(clusters); do
  for b in $(aws rds describe-branches "${A[@]}" --db-cluster-identifier "$c" --query 'Branches[].BranchName' --output text); do
    echo "delete branch $c/$b"; aws rds delete-branch "${A[@]}" --db-cluster-identifier "$c" --branch-name "$b" >/dev/null
  done
done
while [ -n "$(aws rds describe-branches "${A[@]}" --query "Branches[?Status!='deleted'].BranchName" --output text)" ]; do sleep 15; done
# 2. instances, then clusters (no final snapshot: synthetic data)
for i in $(aws rds describe-db-instances "${A[@]}" --query "DBInstances[?starts_with(DBInstanceIdentifier,'$TAG-')].DBInstanceIdentifier" --output text); do
  echo "delete instance $i"; aws rds delete-db-instance "${A[@]}" --db-instance-identifier "$i" --skip-final-snapshot >/dev/null
done
for c in $(clusters); do
  aws rds modify-db-cluster "${A[@]}" --db-cluster-identifier "$c" --no-deletion-protection >/dev/null 2>&1
  echo "delete cluster $c"; aws rds delete-db-cluster "${A[@]}" --db-cluster-identifier "$c" --skip-final-snapshot >/dev/null
done
# 3. manual snapshots
for s in $(aws rds describe-db-cluster-snapshots "${A[@]}" --snapshot-type manual --query "DBClusterSnapshots[?starts_with(DBClusterSnapshotIdentifier,'$TAG-')].DBClusterSnapshotIdentifier" --output text); do
  echo "delete snapshot $s"; aws rds delete-db-cluster-snapshot "${A[@]}" --db-cluster-snapshot-identifier "$s" >/dev/null
done
# 4. EC2 client
aws ec2 terminate-instances "${A[@]}" --instance-ids "$IID" >/dev/null && aws ec2 wait instance-terminated "${A[@]}" --instance-ids "$IID"
# 5. wait for clusters to go, then the subnet group
while [ -n "$(clusters)" ]; do sleep 30; done
aws rds delete-db-subnet-group "${A[@]}" --db-subnet-group-name "$TAG-subnets"
# 6. endpoints, SG, subnets, VPC
eval "eps=($EPS)"; aws ec2 delete-vpc-endpoints "${A[@]}" --vpc-endpoint-ids "${eps[@]}" >/dev/null
while [ "$(aws ec2 describe-vpc-endpoints "${A[@]}" --filters Name=vpc-id,Values="$VPC" --query "length(VpcEndpoints[?State!='deleted'])")" != 0 ]; do sleep 10; done
for n in $(seq 1 20); do aws ec2 delete-security-group "${A[@]}" --group-id "$SG" 2>/dev/null && break; sleep 15; done
aws ec2 delete-subnet "${A[@]}" --subnet-id "$SUB1"; aws ec2 delete-subnet "${A[@]}" --subnet-id "$SUB2"
aws ec2 delete-vpc "${A[@]}" --vpc-id "$VPC"
# 7. secret, bucket, IAM
aws secretsmanager delete-secret "${A[@]}" --secret-id "$SECRET_ID" --force-delete-without-recovery >/dev/null
aws s3 rm "${A[@]}" --recursive --quiet "s3://$BUCKET" && aws s3api delete-bucket "${A[@]}" --bucket "$BUCKET"
aws iam remove-role-from-instance-profile --instance-profile-name "$ROLE" --role-name "$ROLE"
aws iam delete-instance-profile --instance-profile-name "$ROLE"
aws iam detach-role-policy --role-name "$ROLE" --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
aws iam delete-role-policy --role-name "$ROLE" --policy-name client
aws iam delete-role --role-name "$ROLE"

echo "=== verify (all should be empty)"
echo "tagged: $(aws resourcegroupstaggingapi get-resources "${A[@]}" --tag-filters Key=Project,Values="$TAG" --query 'ResourceTagMappingList[].ResourceARN' --output text)"
echo "branches: $(aws rds describe-branches "${A[@]}" --query "Branches[?Status!='deleted'].BranchName" --output text)"
echo "clusters: $(clusters)"
echo "snapshots: $(aws rds describe-db-cluster-snapshots "${A[@]}" --query "DBClusterSnapshots[?starts_with(DBClusterSnapshotIdentifier,'$TAG-')].DBClusterSnapshotIdentifier" --output text)"
echo "instance: $(aws ec2 describe-instances "${A[@]}" --instance-ids "$IID" --query 'Reservations[].Instances[].State.Name' --output text)"
echo "vpc: $(aws ec2 describe-vpcs "${A[@]}" --filters Name=vpc-id,Values="$VPC" --query 'Vpcs[].VpcId' --output text)"
echo "secret: $(aws secretsmanager list-secrets "${A[@]}" --filters Key=name,Values="$SECRET_ID" --query 'SecretList[].Name' --output text)"
echo "bucket: $(aws s3api head-bucket --bucket "$BUCKET" 2>&1 | grep -c 'Not Found\|404' | sed 's/1/gone/')"
echo "role: $(aws iam get-role --role-name "$ROLE" 2>&1 | grep -c NoSuchEntity | sed 's/1/gone/')"

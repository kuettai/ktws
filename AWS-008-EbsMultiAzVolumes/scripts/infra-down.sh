#!/usr/bin/env bash
# infra-down.sh - delete everything infra-up.sh and the tests made. Reads ./kit.env.
# Deletes only resources that carry the tag Project=$PROJECT_TAG, then lists what is left by tag.
# Usage: ./infra-down.sh
set -uo pipefail
. ./kit.env
PROJECT_TAG=${PROJECT_TAG:-ktws-live-aws008}
ec2() { aws ec2 --region "$R" "$@"; }
F="Name=tag:Project,Values=$PROJECT_TAG"

ids=$(ec2 describe-instances --filters "$F" Name=instance-state-name,Values=pending,running,stopping,stopped \
  --query 'Reservations[].Instances[].InstanceId' --output text)
if [[ -n $ids ]]; then
  ec2 terminate-instances --instance-ids $ids --query 'TerminatingInstances[].InstanceId' --output text
  ec2 wait instance-terminated --instance-ids $ids
fi
for v in $(ec2 describe-volumes --filters "$F" --query 'Volumes[].VolumeId' --output text); do
  ec2 delete-volume --volume-id "$v" && echo "deleted $v"
done
eps=$(ec2 describe-vpc-endpoints --filters "$F" --query 'VpcEndpoints[?State!=`deleted`].VpcEndpointId' --output text)
[[ -n $eps ]] && ec2 delete-vpc-endpoints --vpc-endpoint-ids $eps --query 'Unsuccessful' --output text
for _ in $(seq 1 30); do   # interface endpoints hold network interfaces in the subnets for a while
  n=$(ec2 describe-vpc-endpoints --filters "$F" --query 'length(VpcEndpoints[?State!=`deleted`])')
  [[ $n == 0 ]] && break; sleep 10
done
for sg in $(ec2 describe-security-groups --filters "$F" --query 'SecurityGroups[].GroupId' --output text); do
  ec2 delete-security-group --group-id "$sg" && echo "deleted $sg"
done
for s in $(ec2 describe-subnets --filters "$F" --query 'Subnets[].SubnetId' --output text); do
  ec2 delete-subnet --subnet-id "$s" && echo "deleted $s"
done
for v in $(ec2 describe-vpcs --filters "$F" --query 'Vpcs[].VpcId' --output text); do
  ec2 delete-vpc --vpc-id "$v" && echo "deleted $v"
done
aws iam remove-role-from-instance-profile --instance-profile-name "$ROLE" --role-name "$ROLE"
aws iam delete-instance-profile --instance-profile-name "$ROLE"
aws iam detach-role-policy --role-name "$ROLE" --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
aws iam delete-role --role-name "$ROLE" && echo "deleted role $ROLE"

echo "== left by tag (terminated instances show for about an hour)"
aws resourcegroupstaggingapi get-resources --region "$R" --tag-filters "Key=Project,Values=$PROJECT_TAG" \
  --query 'ResourceTagMappingList[].ResourceARN' --output text
ec2 describe-instances --filters "$F" --query 'Reservations[].Instances[].[InstanceId,State.Name]' --output text
ec2 describe-volumes --filters "$F" --query 'Volumes[].VolumeId' --output text
ec2 describe-vpc-endpoints --filters "$F" --query 'VpcEndpoints[].[VpcEndpointId,State]' --output text
ec2 describe-vpcs --filters "$F" --query 'Vpcs[].VpcId' --output text
aws iam get-role --role-name "$ROLE" --query Role.RoleName --output text 2>&1 | tail -1

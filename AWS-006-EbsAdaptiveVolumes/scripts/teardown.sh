#!/usr/bin/env bash
# Delete everything tagged Project=$TAG, then check that nothing is left.
#   REGION=us-east-1 ./teardown.sh
# Only touches resources that carry the tag (plus the role setup.sh made, by its fixed name).
set -uo pipefail
REGION=${REGION:-us-east-1}; TAG=${TAG:-ktws-live-aws006}; ROLE=ktws-aws006-ssm
R="--region $REGION"; F="Name=tag:Project,Values=$TAG"

IIDS=$(aws ec2 describe-instances $R --filters $F Name=instance-state-name,Values=pending,running,stopping,stopped \
  --query 'Reservations[].Instances[].InstanceId' --output text)
if [ -n "$IIDS" ]; then
  echo "terminate $IIDS"; aws ec2 terminate-instances $R --instance-ids $IIDS >/dev/null
  aws ec2 wait instance-terminated $R --instance-ids $IIDS
fi
for v in $(aws ec2 describe-volumes $R --filters $F --query 'Volumes[].VolumeId' --output text); do
  aws ec2 detach-volume $R --volume-id "$v" --force >/dev/null 2>&1 || true
  aws ec2 wait volume-available $R --volume-ids "$v" 2>/dev/null
  echo "delete $v"; aws ec2 delete-volume $R --volume-id "$v"
done
for s in $(aws ec2 describe-snapshots $R --owner-ids self --filters $F --query 'Snapshots[].SnapshotId' --output text); do
  echo "delete $s"; aws ec2 delete-snapshot $R --snapshot-id "$s"
done
EPS=$(aws ec2 describe-vpc-endpoints $R --filters $F --query 'VpcEndpoints[?State!=`deleted`].VpcEndpointId' --output text)
if [ -n "$EPS" ]; then
  echo "delete $EPS"; aws ec2 delete-vpc-endpoints $R --vpc-endpoint-ids $EPS >/dev/null
  for _ in $(seq 1 30); do
    [ -z "$(aws ec2 describe-vpc-endpoints $R --vpc-endpoint-ids $EPS --query 'VpcEndpoints[?State!=`deleted`].VpcEndpointId' --output text 2>/dev/null)" ] && break
    sleep 10
  done
fi
for g in $(aws ec2 describe-security-groups $R --filters $F --query 'SecurityGroups[].GroupId' --output text); do
  aws ec2 revoke-security-group-ingress $R --group-id "$g" \
    --ip-permissions "$(aws ec2 describe-security-groups $R --group-ids "$g" --query 'SecurityGroups[0].IpPermissions' --output json)" >/dev/null 2>&1 || true
done
for g in $(aws ec2 describe-security-groups $R --filters $F --query 'SecurityGroups[].GroupId' --output text); do
  echo "delete $g"; aws ec2 delete-security-group $R --group-id "$g"
done
if aws iam get-role --role-name $ROLE >/dev/null 2>&1; then
  aws iam remove-role-from-instance-profile --instance-profile-name $ROLE --role-name $ROLE 2>/dev/null
  aws iam delete-instance-profile --instance-profile-name $ROLE 2>/dev/null
  aws iam detach-role-policy --role-name $ROLE --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore 2>/dev/null
  echo "delete role $ROLE"; aws iam delete-role --role-name $ROLE
fi

echo "--- left with the tag (should be empty):"
aws ec2 describe-instances $R --filters $F Name=instance-state-name,Values=pending,running,stopping,stopped --query 'Reservations[].Instances[].InstanceId' --output text
aws ec2 describe-volumes $R --filters $F --query 'Volumes[].VolumeId' --output text
aws ec2 describe-snapshots $R --owner-ids self --filters $F --query 'Snapshots[].SnapshotId' --output text
aws ec2 describe-vpc-endpoints $R --filters $F --query 'VpcEndpoints[?State!=`deleted`].VpcEndpointId' --output text
aws ec2 describe-security-groups $R --filters $F --query 'SecurityGroups[].GroupId' --output text
aws iam get-role --role-name $ROLE >/dev/null 2>&1 && echo "role $ROLE still there"
echo "--- end"

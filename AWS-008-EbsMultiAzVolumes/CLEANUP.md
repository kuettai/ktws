# Clean up

Run from the folder that holds `kit.env`:

```bash
./scripts/infra-down.sh
```

It deletes only resources tagged `Project=ktws-live-aws008`, in this order: instances (and waits
until terminated), volumes, VPC endpoints (and waits until they are gone), security group, subnets,
VPC, then the instance profile and role `ktws-aws008-ssm`. A multi-AZ volume is attached in two
zones; terminating both instances frees both attachments.

Then check by tag and by ID:

```bash
aws ec2 describe-volumes --region us-east-1 --filters Name=tag:Project,Values=ktws-live-aws008 --query 'Volumes[].VolumeId'
aws ec2 describe-vpc-endpoints --region us-east-1 --filters Name=tag:Project,Values=ktws-live-aws008 --query 'VpcEndpoints[].VpcEndpointId'
aws ec2 describe-vpcs --region us-east-1 --filters Name=tag:Project,Values=ktws-live-aws008 --query 'Vpcs[].VpcId'
aws ec2 describe-instances --region us-east-1 --filters Name=tag:Project,Values=ktws-live-aws008 \
  --query 'Reservations[].Instances[].[InstanceId,State.Name]'
aws iam get-role --role-name ktws-aws008-ssm   # expect NoSuchEntity
```

Terminated instances stay visible for about an hour. `resourcegroupstaggingapi get-resources`
lags behind: in our run it still listed deleted volumes and endpoints minutes after
`describe-volumes` and `describe-vpc-endpoints` by ID said `NotFound`. Trust the by-ID calls.

The test makes no snapshots. If you took any, delete them too:

```bash
aws ec2 describe-snapshots --region us-east-1 --owner-ids self \
  --filters Name=tag:Project,Values=ktws-live-aws008 --query 'Snapshots[].SnapshotId'
```

What costs money while the kit is up, us-east-1 list prices: each m7i.2xlarge $0.4032 an hour;
the 16,000 IOPS / 1,000 MB/s speed volumes about $0.30 (multi-AZ) and $0.15 (gp3) an hour;
each interface endpoint $0.01 an hour per zone.

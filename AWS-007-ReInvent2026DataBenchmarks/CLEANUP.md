# Cleanup

[scripts/cleanup.sh](scripts/cleanup.sh) deletes everything the benchmarks made in us-east-1.
Back to the overview: [README.md](README.md).

**It cannot be undone.** Tables, buckets (every object version), the Aurora cluster (no final
snapshot) and the file system are gone afterwards. The KMS key is scheduled for deletion in 7 days.
It asks you to type `delete reinvent-recap-bench` first.

Set the same bucket variables you used for setup (see [METHOD.md](METHOD.md#bucket-names)), then:

```bash
cd scripts
./cleanup.sh
```

## What it removes, in order

| Step | Resources |
|---|---|
| Bench 3 | integration, Aurora instance and cluster (started first if stopped), parameter group, subnet group, table bucket, KMS alias + key, export role |
| Bench 1 | Firehose stream, producer Lambda and its log group, table bucket, 2 IAM roles |
| Bench 2 | AgentCore Runtime (waits until it is gone), VPC Lambda, mount targets, access point, file system, 3 security groups, the tagged S3 gateway endpoint, 3 IAM roles, files bucket |
| Bench 4 | 3 Athena workgroups, 3 Glue databases |
| Shared | staging bucket (Athena results, TPC-H Parquet, exports, Firehose errors) |

- The security groups can wait up to ~20 minutes: Lambda VPC network interfaces take time to release after the function is deleted. The script retries.
- At the end it lists anything still tagged `Project=reinvent-recap-bench`. Expect an empty list.

## Check it yourself

```bash
aws resourcegroupstaggingapi get-resources --region us-east-1 \
  --tag-filters Key=Project,Values=reinvent-recap-bench \
  --query 'ResourceTagMappingList[].ResourceARN' --output text
aws rds describe-db-clusters --region us-east-1 --db-cluster-identifier rrb-b3-aurora   # expect: DBClusterNotFoundFault
```

If you keep anything, remember that **AWS starts a stopped Aurora cluster again after 7 days**.

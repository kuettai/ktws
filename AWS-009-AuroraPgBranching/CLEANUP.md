# Cleanup

[scripts/90-teardown.sh](scripts/90-teardown.sh) deletes, in order:

1. Every branch on every `ktws-live-aws009-*` cluster (`aws rds delete-branch`), and waits until none is left.
2. Every `ktws-live-aws009-*` DB instance and cluster, with `--skip-final-snapshot` (synthetic data). This includes the restored and cloned copies from test 4.
3. Every manual cluster snapshot named `ktws-live-aws009-*`.
4. The EC2 load client.
5. The DB subnet group, once the clusters are gone.
6. The VPC endpoints, the security group, the subnets and the VPC.
7. The secret (no recovery window), the logs bucket, the instance profile and the IAM role.

Then it checks, and every line should be empty or `gone`:

```bash
aws resourcegroupstaggingapi get-resources --region us-east-2 \
  --tag-filters Key=Project,Values=ktws-live-aws009 --query 'ResourceTagMappingList[].ResourceARN'
aws rds describe-branches --region us-east-2 --query "Branches[].BranchName"
aws rds describe-db-clusters --region us-east-2 \
  --query "DBClusters[?starts_with(DBClusterIdentifier,'ktws-live-aws009-')].DBClusterIdentifier"
```

The tagging API can list a deleted resource for a while. Check each one by its ID before you
worry.

**Do not stop the parents instead of deleting them.** A stopped Aurora cluster starts again by
itself after 7 days and bills from then on. A branch you forget is deleted when its TTL ends,
but the parent is not.

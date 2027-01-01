# Cleanup

**This deletes every Quick asset in the account.** Run it only in the test account. Use the same
shell variables as [STEPS.md](STEPS.md).

Pre-check, list what will go:

```bash
aws quicksight list-users --aws-account-id $ACCT --namespace $NS --region $AWS_REGION --query 'UserList[].UserName'
aws resourcegroupstaggingapi get-resources --region $AWS_REGION \
  --tag-filters Key=Project,Values=ktws-live-quick-entra --query 'ResourceTagMappingList[].ResourceARN'
```

1. **Quick subscription** (removes users, groups, SSO settings and all assets):

   ```bash
   aws quicksight update-account-settings --aws-account-id $ACCT --region $AWS_REGION \
     --default-namespace $NS --no-termination-protection-enabled
   aws quicksight delete-account-subscription --aws-account-id $ACCT --region $AWS_REGION
   ```

2. **IAM and S3:**

   ```bash
   aws iam delete-role-policy --role-name $ROLE --policy-name QuickAuthor
   aws iam delete-role --role-name $ROLE
   aws iam delete-role-policy --role-name $S3ROLE --policy-name S3ReadTestBucket
   aws iam delete-role --role-name $S3ROLE
   aws iam delete-saml-provider --saml-provider-arn arn:aws:iam::$ACCT:saml-provider/$SAML_PROVIDER
   aws s3 rb s3://$BUCKET --force --region $AWS_REGION
   ```

3. **[HUMAN] Entra:** set `fed1` and `fed3` per-user MFA to Disabled (or delete the Conditional Access
   policy), delete the enterprise app, delete the two users, and turn security defaults back on if
   the tenant has no Conditional Access.

4. **Local files:** `entra-metadata.xml`, `trust.json`, `perm.json` and the CSV.

Post-check:

```bash
aws quicksight describe-account-subscription --aws-account-id $ACCT --region $AWS_REGION \
  --query 'AccountInfo.AccountSubscriptionStatus'     # UNSUBSCRIBED or not found
aws iam list-saml-providers --region $AWS_REGION --query 'SAMLProviderList[].Arn'   # EntraID gone
aws resourcegroupstaggingapi get-resources --region $AWS_REGION \
  --tag-filters Key=Project,Values=ktws-live-quick-entra --query 'ResourceTagMappingList[].ResourceARN'   # []
```

**What our run left:** at the time of writing, nothing had been cleaned up yet. Still in place: the
Quick subscription with 4 users (2 IAM admins, fed1, fed3) and the test assets, SSO ON, group `grpA`,
roles `QuickFed` and `QuickS3ReadTest`, the SAML provider, the S3 bucket, and in Entra the app and
the two users. Cleanup waits for the account owner's go. Cost while kept: about $410/month.

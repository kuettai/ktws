# Cleanup, in order

The order matters. Quick goes first, then the Region, then the key setting, and the key last.
Deleting the key while Identity Center still uses it locks out every user.
Back to the overview: [README.md](README.md).

**Never disable or delete the Quick app in the Identity Center console.** Delete the Quick
subscription instead ([Quick: irreversible actions](https://docs.aws.amazon.com/quicksuite/latest/userguide/setting-up-sso.html)).

## C.1 Delete the Quick subscription

Deleting the subscription destroys all Quick data in all Regions, with no recovery
([delete your Quick account](https://docs.aws.amazon.com/quicksuite/latest/userguide/managing-account-settings.html#closing-account)).
Check the account name first: stop if it is not your test account.

```bash
aws quicksight describe-account-subscription --aws-account-id "$QUICK_ACCOUNT_ID" --region "$TARGET" \
  --query AccountInfo.AccountName --output text
aws quicksight update-account-settings --aws-account-id "$QUICK_ACCOUNT_ID" --region "$TARGET" \
  --default-namespace default --no-termination-protection-enabled
aws quicksight delete-account-subscription --aws-account-id "$QUICK_ACCOUNT_ID" --region "$TARGET"
```

## C.2 Remove us-east-1 from Identity Center

First check that no app **created from** us-east-1 is left
([remove a Region](https://docs.aws.amazon.com/singlesignon/latest/userguide/remove-region.html)).
Use `CreatedFrom`: the total count also includes apps copied from the home Region.

```bash
aws sso-admin list-applications --instance-arn "$IDC_ARN" --region "$TARGET" \
  --query "length(Applications[?CreatedFrom=='$TARGET'])"          # expect: 0
aws sso-admin remove-region --instance-arn "$IDC_ARN" --region-name "$TARGET" --region "$PRIMARY"
aws sso-admin list-regions --instance-arn "$IDC_ARN" --region "$PRIMARY" \
  --query 'Regions[].RegionName' --output text                     # expect: ap-southeast-5 only
```

External IdP: remove the us-east-1 ACS URL, or keep it if you may add the Region back.

## C.3 Put Identity Center back on the AWS owned key

```bash
aws sso-admin update-instance --instance-arn "$IDC_ARN" --region "$PRIMARY" \
  --encryption-configuration KeyType=AWS_OWNED_KMS_KEY
aws sso-admin describe-instance --instance-arn "$IDC_ARN" --region "$PRIMARY" \
  --query 'EncryptionConfigurationDetails.[KeyType,EncryptionStatus]' --output text
# expect: AWS_OWNED_KMS_KEY  ENABLED. If not, stop and do not touch the key.
```

([customer managed keys](https://docs.aws.amazon.com/singlesignon/latest/userguide/identity-center-customer-managed-keys.html)).

## C.4 Schedule key deletion: replica first, then primary

Only after C.3 shows `AWS_OWNED_KMS_KEY`
([deleting KMS keys](https://docs.aws.amazon.com/kms/latest/developerguide/deleting-keys.html)).

```bash
aws kms delete-alias --alias-name alias/idc-cmk --region "$TARGET"
aws kms schedule-key-deletion --key-id "$KEY_ID" --pending-window-in-days 7 --region "$TARGET"
aws kms delete-alias --alias-name alias/idc-cmk --region "$PRIMARY"
aws kms schedule-key-deletion --key-id "$KEY_ID" --pending-window-in-days 7 --region "$PRIMARY"
# undo within 7 days: aws kms cancel-key-deletion --key-id "$KEY_ID" --region <each Region>
```

The primary may show `PendingReplicaDeletion` until the replica is gone.

## C.5 Delete test identities and access

In the home Region:

- the account assignment (`sso-admin delete-account-assignment`), then the permission set;
- group memberships, then the two groups (`identitystore delete-group`);
- the test users (`identitystore delete-user`).

Check that the counts are back to what they were before phase S seeded them.

## C.6 Sandbox only: Identity Center and the organization

If you made a sandbox just for this, delete the Identity Center instance in the console
(Settings), then the organization (`aws organizations delete-organization`, once it has no member
accounts). Deleting the organization deletes its organization instance
([enable Identity Center](https://docs.aws.amazon.com/singlesignon/latest/userguide/enable-identity-center.html)).
Never do this in a real organization.

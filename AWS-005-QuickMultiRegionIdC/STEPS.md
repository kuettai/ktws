# Steps, in order

Each step has a check before, an action, and a check after. Run all three. A **gate** phase must
pass before the next phase starts. Do this in a sandbox organization first, never straight in production.

Back to the overview: [README.md](README.md). Traps: [GOTCHAS.md](GOTCHAS.md).

## What ran live

| Step | Result |
|---|---|
| S.1 Create Organization | Worked (about 7 s), then deleted again |
| S.2 Enable ap-southeast-5 | Already enabled, nothing changed |
| S.3 Enable Identity Center org instance | Not done: console only. Trial cancelled here |
| S.4 onward | Not run |

Everything below S.2 comes from the AWS docs and a read-only check of an empty account.

## Variables

```bash
export PRIMARY=ap-southeast-5          # Identity Center home Region
export TARGET=us-east-1                # Region for Quick and the replica
export MGMT_ACCOUNT_ID=<management-account-id>
export QUICK_ACCOUNT_ID=<quick-account-id>   # can be the management account or a member
export QUICK_ADMIN_GROUP=quick-admins
export QUICK_READER_GROUP=quick-readers
export NOTIFY_EMAIL=<your-email>
# filled in by later steps: IDC_ARN, IDSTORE_ID, KEY_ID, KEY_ARN_PRIMARY, KEY_ARN_REPLICA
```

## Phase S: organization and Identity Center (gate)

**S.1 Organization.** Multi-Region needs an organization instance
([prerequisites](https://docs.aws.amazon.com/singlesignon/latest/userguide/multi-region-iam-identity-center.html#multi-region-prerequisites)).
If the account has no organization, create one
([create an organization](https://docs.aws.amazon.com/organizations/latest/userguide/orgs_manage_org_create.html)).
Check first that your company's account rules allow it.

```bash
aws organizations describe-organization --query 'Organization.[Id,FeatureSet]' --output text
aws organizations create-organization --feature-set ALL --region us-east-1   # only if none
```

**S.2 Opt-in Region.** ap-southeast-5 is opt-in. Enable it in every account that needs
Identity Center access ([Identity Center Regions](https://docs.aws.amazon.com/singlesignon/latest/userguide/regions.html)).

```bash
aws account get-region-opt-status --region-name "$PRIMARY" --query RegionOptStatus --output text
aws account enable-region --region-name "$PRIMARY"                           # only if DISABLED
```

**S.3 Identity Center organization instance (console).** Switch the console to Asia Pacific (Malaysia),
open IAM Identity Center, choose **Enable**, organization instance
([enable Identity Center](https://docs.aws.amazon.com/singlesignon/latest/userguide/enable-identity-center.html)).
Do not use `sso-admin create-instance`: it makes account instances and is rejected in a
management account ([CreateInstance](https://docs.aws.amazon.com/singlesignon/latest/APIReference/API_CreateInstance.html)).

```bash
aws sso-admin list-instances --region "$PRIMARY" \
  --query 'Instances[0].[InstanceArn,IdentityStoreId,OwnerAccountId,Status]' --output text
# expect: one instance, OwnerAccountId = management account, ACTIVE. Export IDC_ARN and IDSTORE_ID.
```

**S.4 Test users and groups.** In the home Region, create `$QUICK_ADMIN_GROUP`, `$QUICK_READER_GROUP`,
a test admin user in the admin group, and one permission set assigned to the admin group.
Sign in once at the home portal to set a password and MFA.

```bash
aws identitystore create-group --identity-store-id "$IDSTORE_ID" --display-name "$QUICK_ADMIN_GROUP" --region "$PRIMARY"
aws identitystore create-group --identity-store-id "$IDSTORE_ID" --display-name "$QUICK_READER_GROUP" --region "$PRIMARY"
```

## Phase 0: preflight, read only (gate)

| Check | Command or place | Pass |
|---|---|---|
| Right account | `aws sts get-caller-identity` | management account |
| Starting state | `aws sso-admin describe-instance --instance-arn "$IDC_ARN" --region "$PRIMARY"` | `PrimaryRegion` ap-southeast-5, one Region, `AWS_OWNED_KMS_KEY` |
| Identity source | Console: Settings > Identity source | not Active Directory |
| Apps | `aws sso-admin list-applications --instance-arn "$IDC_ARN" --region "$PRIMARY"` | each app supports a customer managed key ([apps table](https://docs.aws.amazon.com/singlesignon/latest/userguide/awsapps-that-work-with-identity-center.html)) |
| No Quick yet | `aws quicksight describe-account-subscription --aws-account-id "$QUICK_ACCOUNT_ID" --region "$TARGET"` | `ResourceNotFoundException` |
| Regions supported | [AWS Capabilities by Region](https://builder.aws.com/build/capabilities/explore) | both show Multi-Region Support |
| Baseline | count users, groups, permission sets, apps | save the four numbers |
| Sign-in | home Region portal | works |

One account holds only one Quick subscription, and its identity method cannot change
([Quick multi-Region considerations](https://docs.aws.amazon.com/quicksuite/latest/userguide/setting-up-sso.html)).

## Phase 1: multi-Region key in the home Region (gate)

Write `idc-key-policy.json` from the
[baseline KMS key policy](https://docs.aws.amazon.com/singlesignon/latest/userguide/baseline-KMS-key-policy.html).
Quick needs the `AllowOrgPrincipalsViaIdentityCenterAndIdentityStore` and `AllowManagedApps`
statements ([Quick setup](https://docs.aws.amazon.com/quicksuite/latest/userguide/setting-up-sso.html)).

```bash
aws kms create-key --region "$PRIMARY" --multi-region --key-spec SYMMETRIC_DEFAULT \
  --key-usage ENCRYPT_DECRYPT --description "IAM Identity Center key (multi-Region)" \
  --policy file://idc-key-policy.json --query 'KeyMetadata.[KeyId,Arn]' --output text
# export KEY_ID and KEY_ARN_PRIMARY
aws kms create-alias --region "$PRIMARY" --alias-name alias/idc-cmk --target-key-id "$KEY_ID"
aws kms describe-key --key-id "$KEY_ID" --region "$PRIMARY" \
  --query 'KeyMetadata.[KeyState,MultiRegion,MultiRegionConfiguration.MultiRegionKeyType]' --output text
# expect: Enabled  True  PRIMARY
```

Stop if `MultiRegion` is `False`: a single-Region key cannot be converted
([customer managed keys](https://docs.aws.amazon.com/singlesignon/latest/userguide/identity-center-customer-managed-keys.html)).

## Phase 2: replica key in us-east-1 (gate)

KMS does not copy key policies between Regions, so pass the same policy again
([replicate](https://docs.aws.amazon.com/singlesignon/latest/userguide/replicate-to-additional-region.html)).

```bash
aws kms replicate-key --key-id "$KEY_ID" --replica-region "$TARGET" --region "$PRIMARY" \
  --policy file://idc-key-policy.json --description "IAM Identity Center key replica" \
  --query ReplicaKeyMetadata.Arn --output text          # export KEY_ARN_REPLICA
aws kms create-alias --region "$TARGET" --alias-name alias/idc-cmk --target-key-id "$KEY_ID"
aws kms describe-key --key-id "$KEY_ID" --region "$TARGET" \
  --query 'KeyMetadata.[KeyState,MultiRegionConfiguration.MultiRegionKeyType]' --output text
# expect: Enabled  REPLICA
```

Then compare both policies with `aws kms get-key-policy` in each Region. They must be the same.

## Phase 3: delegated admin key access (optional)

Only if Identity Center has a delegated admin account. Its admins need IAM permission on the key too.
Use the IAM policy on the [baseline key policy page](https://docs.aws.amazon.com/singlesignon/latest/userguide/baseline-KMS-key-policy.html),
with a `*` Region so it covers both keys.

## Phase 4: switch Identity Center to the new key (gate)

The riskiest step: from now on Identity Center depends on this key. Identity Center tests the key
first and keeps the old one if the test fails
([customer managed keys](https://docs.aws.amazon.com/singlesignon/latest/userguide/identity-center-customer-managed-keys.html)).

```bash
aws sso-admin update-instance --instance-arn "$IDC_ARN" --region "$PRIMARY" \
  --encryption-configuration KeyType=CUSTOMER_MANAGED_KEY,KmsKeyArn="$KEY_ARN_PRIMARY"
aws sso-admin describe-instance --instance-arn "$IDC_ARN" --region "$PRIMARY" \
  --query 'EncryptionConfigurationDetails.[KeyType,EncryptionStatus,EncryptionStatusReason]' --output text
# expect: CUSTOMER_MANAGED_KEY  ENABLED   (poll while UPDATING)
```

Then: the four baseline counts are unchanged, and home-portal sign-in still works.
To see the key in use, search CloudTrail by event source, not by key ARN (see [GOTCHAS.md](GOTCHAS.md#7-cloudtrail-search-by-key-may-return-nothing)).

## Phase 5: add us-east-1 (gate)

```bash
aws sso-admin add-region --instance-arn "$IDC_ARN" --region-name "$TARGET" --region "$PRIMARY"
aws sso-admin describe-region --instance-arn "$IDC_ARN" --region-name "$TARGET" --region "$PRIMARY" \
  --query '[RegionName,Status,IsPrimaryRegion]' --output text
# expect: us-east-1  ACTIVE  False   (poll while ADDING)
```

([replicate](https://docs.aws.amazon.com/singlesignon/latest/userguide/replicate-to-additional-region.html)).
Then: run the four counts with `--region "$TARGET"`. They must match the baseline.
In the console (Settings > Management > Regions), note the us-east-1 access portal URL.
Sign in there in a fresh private window: only tokens issued after replication work across Regions.

## Phase 6: second ACS URL in your IdP (optional)

Only for an external IdP such as Okta or Microsoft Entra ID. Add the us-east-1 ACS URL and keep
the home Region one first. With the Identity Center directory, skip this
([workforce access](https://docs.aws.amazon.com/singlesignon/latest/userguide/multi-region-workforce-access.html)).

## Phase 7: create Quick in us-east-1 (gate)

```bash
aws identitystore get-group-id --identity-store-id "$IDSTORE_ID" --region "$TARGET" \
  --alternate-identifier '{"UniqueAttribute":{"AttributePath":"displayName","AttributeValue":"'"$QUICK_ADMIN_GROUP"'"}}'
aws quicksight create-account-subscription --region "$TARGET" \
  --aws-account-id "$QUICK_ACCOUNT_ID" --account-name "<quick-account-name>" \
  --notification-email "$NOTIFY_EMAIL" --edition ENTERPRISE \
  --authentication-method IAM_IDENTITY_CENTER --iam-identity-center-instance-arn "$IDC_ARN" \
  --admin-group "$QUICK_ADMIN_GROUP" --reader-group "$QUICK_READER_GROUP"
aws quicksight describe-account-subscription --aws-account-id "$QUICK_ACCOUNT_ID" --region "$TARGET" \
  --query 'AccountInfo.AccountSubscriptionStatus' --output text      # expect: ACCOUNT_CREATED
aws quicksight list-namespaces --aws-account-id "$QUICK_ACCOUNT_ID" --region "$TARGET" \
  --query 'Namespaces[].[CapacityRegion,CreationStatus]' --output text   # expect: us-east-1  CREATED
```

`--region` must be an active Identity Center additional Region and a Quick signup Region
([Quick multi-Region setup](https://docs.aws.amazon.com/quicksuite/latest/userguide/setting-up-sso.html)).
The Quick app then shows in `sso-admin list-applications` in us-east-1, and also in the home Region,
because app data copies across Regions.

## Phase 8: tests

Expected results from the docs. None of these has been run.

| Test | Expect |
|---|---|
| Open Quick from the us-east-1 portal | Quick loads with admin rights |
| Sign in at the home portal, then open Quick | no second password prompt |
| Create a user in the home Region | appears in us-east-1 (time it) |
| Add the user to `$QUICK_READER_GROUP` | user opens Quick as a reader |
| `identitystore create-user` in us-east-1 | refused: Identity Store is read only there ([APIs](https://docs.aws.amazon.com/singlesignon/latest/userguide/api-support-in-additional-regions.html)) |
| Quick app assignments | managed in us-east-1 only; test assignments, never app attributes |
| Sign out in one portal | the other portal asks to sign in again |
| Who can disable or delete the key | only break-glass roles (`iam simulate-principal-policy`) |

## Phase C: cleanup

See [CLEANUP.md](CLEANUP.md). The order matters.

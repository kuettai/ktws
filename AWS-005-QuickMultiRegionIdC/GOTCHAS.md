# Gotchas

Traps found while checking the plan against the AWS docs and an empty account.
Back to the overview: [README.md](README.md).

## 1. Never touch the Quick app in Identity Center

These lock every user out of Quick, and you cannot undo them
([Quick: irreversible actions](https://docs.aws.amazon.com/quicksuite/latest/userguide/setting-up-sso.html)):

- disabling or deleting the Quick app in the Identity Center console;
- editing the Quick app's attributes in Identity Center, for example **requires assignment**;
- deleting the Identity Center instance Quick uses;
- moving the Quick account to an organization that does not hold that instance.

So when you test "can I write here?", test group **assignments** only, never app settings.
To remove Quick, delete the Quick subscription instead (see [CLEANUP.md](CLEANUP.md)).

## 2. Only tokens issued after replication work across Regions

"Only tokens created after you enable multi-Region replication work across all enabled Regions.
Existing tokens are not updated."
([replicate](https://docs.aws.amazon.com/singlesignon/latest/userguide/replicate-to-additional-region.html)).
Users who were signed in before step 5 must sign in again before they try us-east-1 or Quick.

## 3. Apps from the home Region also show in the replica

App data copies to the other enabled Regions, so `sso-admin list-applications` in us-east-1 also
lists apps made in the home Region. Before you remove a Region, check which apps were **created
from** it ([remove a Region](https://docs.aws.amazon.com/singlesignon/latest/userguide/remove-region.html)).
Filter on `CreatedFrom`, not on the total count. The docs do not show the value's format, so print
`CreatedFrom` once before you filter on it:

```bash
aws sso-admin list-applications --instance-arn "$IDC_ARN" --region "$TARGET" \
  --query "Applications[?CreatedFrom=='$TARGET'].[Name,Status]" --output text
```

An app stays tied to the Region it was created in for sign-in
([apps across Regions](https://docs.aws.amazon.com/singlesignon/latest/userguide/multi-region-application-use.html)).
Quick in us-east-1 needs Identity Center in us-east-1.

## 4. An organization instance is console only

`sso-admin create-instance` makes an **account** instance, and is rejected in an Organizations
management account ([CreateInstance](https://docs.aws.amazon.com/singlesignon/latest/APIReference/API_CreateInstance.html)).
Multi-Region needs an **organization** instance
([prerequisites](https://docs.aws.amazon.com/singlesignon/latest/userguide/multi-region-iam-identity-center.html#multi-region-prerequisites)).
Enable it in the console ([enable Identity Center](https://docs.aws.amazon.com/singlesignon/latest/userguide/enable-identity-center.html)).
A script cannot do this step: plan for a person at the console.

## 5. Creating an Organization may be blocked

Some companies manage AWS accounts with their own tooling, which may not allow an account to become
an Organizations management account. Check before you run
[create-organization](https://docs.aws.amazon.com/organizations/latest/userguide/orgs_manage_org_create.html).
In our trial it was allowed and took about 7 seconds.
Note: enabling an organization instance from a standalone account also creates an organization
([enable Identity Center](https://docs.aws.amazon.com/singlesignon/latest/userguide/enable-identity-center.html)).

## 6. Cleanup is more than users

The test set-up also makes two groups, one permission set and its account assignment. Delete those
too, or the next run's pre-checks fail. Order and commands: [CLEANUP.md](CLEANUP.md).

## 7. CloudTrail search by key may return nothing

Searching `cloudtrail lookup-events` with `ResourceName` set to the key ARN may not return the KMS
calls Identity Center makes. Search by event source instead
([LookupAttribute](https://docs.aws.amazon.com/awscloudtrail/latest/APIReference/API_LookupAttribute.html)):

```bash
aws cloudtrail lookup-events --region "$PRIMARY" --max-results 50 \
  --lookup-attributes AttributeKey=EventSource,AttributeValue=kms.amazonaws.com \
  --query 'Events[].[EventTime,EventName,Username]' --output text
```

Look for `Decrypt` or `GenerateDataKeyWithoutPlaintext` after the key switch.
Allow about 15 minutes for CloudTrail delivery.

## Blockers to check first

| If | Then |
|---|---|
| Identity source is Active Directory | multi-Region is not supported ([prerequisites](https://docs.aws.amazon.com/singlesignon/latest/userguide/multi-region-iam-identity-center.html#multi-region-prerequisites)) |
| An app on the instance does not support a customer managed key | blocked until it does or is removed ([apps table](https://docs.aws.amazon.com/singlesignon/latest/userguide/awsapps-that-work-with-identity-center.html)) |
| More than one external IdP | cannot replicate **to** an opt-in Region; us-east-1 is not opt-in ([prerequisites](https://docs.aws.amazon.com/singlesignon/latest/userguide/multi-region-iam-identity-center.html#multi-region-prerequisites)) |
| Quick already exists in the account | cannot move Region or identity method; one subscription per account ([Quick setup](https://docs.aws.amazon.com/quicksuite/latest/userguide/setting-up-sso.html)) |
| Need more than 6 Regions | over the Region quota ([quotas](https://docs.aws.amazon.com/singlesignon/latest/userguide/limits.html)) |

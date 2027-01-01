# Steps: rerun the test

Run this in a **test** AWS account that has no Quick subscription yet, and a test Entra tenant.
Every AWS command passes `--region`. Steps marked **[HUMAN]** need a person in a browser
(passwords, MFA, the Entra admin center, the Quick console). Each step has a pre-check, the action
and a post-check; stop if a check fails.

```bash
export AWS_REGION=us-east-1
export ACCT=$(aws sts get-caller-identity --query Account --output text)   # e.g. 111122223333
export NS=default
export QS_ACCOUNT_NAME=quick-entra-test-$ACCT
export NOTIFY_EMAIL=you@example.com
export BUCKET=quick-entra-test-$ACCT
export SAML_PROVIDER=EntraID ROLE=QuickFed S3ROLE=QuickS3ReadTest
export TENANT_DOMAIN=contoso.onmicrosoft.com                               # your test tenant
export TAG=Key=Project,Value=ktws-live-quick-entra
qsarn() { echo "arn:aws:quicksight:$AWS_REGION:$ACCT:user/$NS/$1"; }
```

## 1. Quick account (IDENTITY_POOL)

```bash
aws quicksight describe-account-subscription --aws-account-id $ACCT --region $AWS_REGION
# expect ResourceNotFoundException "The account does not exist."
aws quicksight create-account-subscription --region $AWS_REGION --aws-account-id $ACCT \
  --edition ENTERPRISE --authentication-method IAM_AND_QUICKSIGHT \
  --account-name $QS_ACCOUNT_NAME --notification-email $NOTIFY_EMAIL
aws quicksight describe-account-subscription --aws-account-id $ACCT --region $AWS_REGION \
  --query 'AccountInfo.[AccountSubscriptionStatus,AuthenticationType,Edition]'
# expect ["ACCOUNT_CREATED","IDENTITY_POOL","ENTERPRISE"] after about 20 s
```

The IAM identity that ran it becomes an `IAM` `ADMIN_PRO` Quick user.

## 2. Password users and a group

```bash
for u in test1 test2 test3; do
  aws quicksight register-user --aws-account-id $ACCT --namespace $NS --region $AWS_REGION \
    --identity-type QUICKSIGHT --user-role AUTHOR --user-name $u --email $NOTIFY_EMAIL --tags $TAG \
    --query UserInvitationUrl --output text
done
aws quicksight create-group --aws-account-id $ACCT --namespace $NS --region $AWS_REGION --group-name grpA
for u in test1 test2 test3; do
  aws quicksight create-group-membership --aws-account-id $ACCT --namespace $NS --region $AWS_REGION \
    --group-name grpA --member-name $u
done
```

**[HUMAN]** Open each invitation URL in a private window and set a password. Then sign in as `test1`:
expect a password prompt and no MFA prompt.

## 3. Test assets

A tiny CSV (`region,sales` / `north,10` / `south,20`) in a tagged bucket, a role Quick can assume to
read it (`S3Parameters.RoleArn`: an API-made account has no `aws-quicksight-service-role-v0`), then
one data source, SPICE dataset, analysis and dashboard per user, each created with owner
`--permissions` for that user and `--tags $TAG`. Check with `scripts/owned.sh <user>` (expect
`db-`, `an-`, `set-`, `src-<user>`).

For the extended move, also make (as `test2`, in the console): a space with a dashboard and a small
text file, an MCP connector (**Customize** > **Connector** > **Create** > **Model Context Protocol**),
a chat agent (**Customize** > **Create**), a topic (**More** > **Data** > **Topics**) and a flow
(**Customize** > **Flows**). By API: `create-space`, `create-action-connector` (GENERIC_HTTP),
`create-agent`, `create-topic`. API-made spaces, connectors, agents and flows start with **no
principals** unless you set permissions. Share a few of fed3's items with test2 as co-owner and
viewer so all roles are covered.

## 4. Entra app and IAM side

**[HUMAN]** In the [Entra admin center](https://entra.microsoft.com), following the
[AWS Single-Account Access tutorial](https://learn.microsoft.com/en-us/entra/identity/saas-apps/amazon-web-service-tutorial):

1. Enterprise apps > New application > **AWS Single-Account Access** > Create.
2. Single sign-on > SAML. Reply URL `https://signin.aws.amazon.com/saml`, Relay State `https://quicksight.aws.amazon.com`. We kept the gallery Identifier `https://signin.aws.amazon.com/saml` and it worked. us-east-1 has no regional SAML endpoint in AWS's SP metadata, so use the global URL.
3. Attributes & Claims (namespace `https://aws.amazon.com/SAML/Attributes`):

| Claim | Source |
|---|---|
| `Role` | constant `arn:aws:iam::111122223333:role/QuickFed,arn:aws:iam::111122223333:saml-provider/EntraID` (your account) |
| `RoleSessionName` | `user.userprincipalname` |
| `SessionDuration` | constant `3600` |
| `PrincipalTag:Email` (new) | `user.userprincipalname` (cloud-only test users have an empty `user.mail`) |

4. Download **Federation Metadata XML** as `entra-metadata.xml`. Assign the users `fed1` and `fed3`.

```bash
aws iam create-saml-provider --name $SAML_PROVIDER --region $AWS_REGION \
  --saml-metadata-document file://entra-metadata.xml --tags $TAG
cat > trust.json <<EOF
{"Version":"2012-10-17","Statement":[{"Effect":"Allow",
 "Principal":{"Federated":"arn:aws:iam::$ACCT:saml-provider/$SAML_PROVIDER"},
 "Action":["sts:AssumeRoleWithSAML","sts:TagSession"],
 "Condition":{"StringEquals":{"SAML:aud":"https://signin.aws.amazon.com/saml"}}}]}
EOF
cat > perm.json <<EOF
{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Action":["quicksight:CreateUser"],
 "Resource":"arn:aws:quicksight::$ACCT:user/\${aws:userid}"}]}
EOF
aws iam create-role --role-name $ROLE --assume-role-policy-document file://trust.json --tags $TAG --region $AWS_REGION
aws iam put-role-policy --role-name $ROLE --policy-name QuickAuthor --policy-document file://perm.json --region $AWS_REGION
```

**[HUMAN]** In Quick as admin: Manage account > Identity > SSO > **Email Syncing for Federated Users** > ON.

## 5. MFA in Entra

**[HUMAN]** Entra ID > Overview > Properties > Manage security defaults > **Disabled**. Then one of:

- **Conditional Access** (needs P1/P2 or a trial): a policy for `fed1`, `fed3`, target the AWS app, Grant > **Require multifactor authentication**, **On**. Not run in our test.
- **Per-user MFA** (what we ran): Users > Per-user MFA > enable `fed1` and `fed3`, then set each to **Enforced**; in service settings untick "remember multifactor authentication".

Each user registers Microsoft Authenticator at `https://aka.ms/mysecurityinfo`. Check the state is
Enforced (or the policy is On) before testing, and test in a fresh private window.

## 6. C1: first federated sign-in

**[HUMAN]** Private window > `https://myapps.microsoft.com` > `fed1` > MFA > the AWS app.

```bash
aws quicksight list-users --aws-account-id $ACCT --namespace $NS --region $AWS_REGION \
  --query "UserList[?contains(UserName,'fed1')].[UserName,IdentityType,Role,Email]"
# expect ["QuickFed/fed1@contoso.onmicrosoft.com","IAM","AUTHOR","fed1@contoso.onmicrosoft.com"]
aws cloudtrail lookup-events --region $AWS_REGION \
  --lookup-attributes AttributeKey=EventName,AttributeValue=AssumeRoleWithSAML --max-results 5
```

Pass if the user exists, the email came from the SAML tag, and Entra's sign-in log shows MFA.

## 7. C3: groups

```bash
FED1="QuickFed/fed1@$TENANT_DOMAIN"
aws quicksight list-user-groups --aws-account-id $ACCT --namespace $NS --region $AWS_REGION \
  --user-name "$FED1" --query 'GroupList[].GroupName'          # expect []
aws quicksight create-group-membership --aws-account-id $ACCT --namespace $NS --region $AWS_REGION \
  --group-name grpA --member-name "$FED1"                        # then expect ["grpA"]
```

## 8. C2: console delete (expect it to fail)

**Do this only on a throwaway user, or copy ownership first.** **[HUMAN]** Quick > Manage account >
Identity > Manage users > `test1` > bin icon. The docs describe a transfer prompt; in our test there
was none. Then check `./scripts/owned.sh "$FED1"` and `describe-dashboard --dashboard-id db-test1`.

## 9. C4: scripted move

**[HUMAN]** `fed3` signs in once through myapps. Then:

```bash
./scripts/owned.sh test3
./scripts/move-all.sh grant test3 "QuickFed/fed3@$TENANT_DOMAIN"
./scripts/owned.sh "QuickFed/fed3@$TENANT_DOMAIN"    # all four, BEFORE delete
aws quicksight delete-user --aws-account-id $ACCT --namespace $NS --region $AWS_REGION --user-name test3
./scripts/owned.sh "QuickFed/fed3@$TENANT_DOMAIN"    # still all four
```

**[HUMAN]** `fed3` opens `db-test3`: rows north 10, south 20.

## 10. C5: SSO and the password path

**[HUMAN]** Quick > Manage account > Identity > SSO: IdP URL = the Entra app's **User access URL**,
IdP parameter `RelayState`, run both test links, Status **ON**. Then, each in a fresh window:

| Test | Expect |
|---|---|
| `https://quicksight.aws.amazon.com`, account name | Entra + MFA |
| `https://quicksight.aws.amazon.com/?enable-sso=0`, account name, `test2`, password | sign-in **works** |

Move test2 with the full run order in [SCRIPTS.md](SCRIPTS.md) (`listall`, `grantall`, `compare.sh`,
`delete-user`, `compare.sh`). Then repeat the `?enable-sso=0` sign-in as `test2`: expect no Quick
password prompt.

Then clean up: [CLEANUP.md](CLEANUP.md).

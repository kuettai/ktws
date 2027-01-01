# Method

## What we asked

| # | Claim |
|---|---|
| C1 | A federated Entra user can sign in to an `IDENTITY_POOL` Quick account, with MFA enforced in Entra. |
| C2 | The console **Delete and transfer resources** action moves a user's dashboards, analyses, datasets and data sources. |
| C3 | Group memberships do not move to the federated user. They must be re-created. |
| C4 | A scripted path (grant permissions, check, then `DeleteUser`) moves the assets. |
| C5 | With Quick-initiated SSO ON, a remaining password user can still sign in with `?enable-sso=0`, so every password user must be deleted. |

## Set-up

| Part | What we used |
|---|---|
| AWS | one test account, us-east-1, AWS CLI 2.43.7, an admin role |
| Quick | new Enterprise subscription, `IDENTITY_POOL` (`--authentication-method IAM_AND_QUICKSIGHT`) |
| Password users | `test1`, `test2`, `test3`, Author, group `grpA` |
| Federated users | `fed1`, `fed3` in an Entra test tenant (here `contoso.onmicrosoft.com`) |
| Entra | gallery app AWS Single-Account Access, SAML, per-user MFA Enforced, security defaults off |
| IAM | SAML provider `EntraID`, role `QuickFed` (`quicksight:CreateUser`), role `QuickS3ReadTest` for S3 data |
| Data | a 2-row made-up CSV (`north,10`, `south,20`) in a tagged bucket |

Every AWS resource carried `Project=ktws-live-quick-entra` (the Quick subscription and the group can't
be tagged). Each step had a pre-check, an action and a post-check, with CloudTrail and
`describe-*` output kept as evidence. A person did every browser step: passwords, MFA, the Entra
admin center and the console checks.

## Paths we tested

- **test1 -> fed1** through the console bin icon (C2).
- **test3 -> fed3** with the first script, `step9-move.sh`: 4 BI asset types, fixed owner sets (C4).
- **test2 -> fed1** with `move-all.sh listall/grantall` and `compare.sh`: 20 assets, all roles, 13
  types (C4 extended, then C5).

How the scripts work: [SCRIPTS.md](SCRIPTS.md). Commands to rerun: [STEPS.md](STEPS.md).

## What we did not test

- **Conditional Access.** The P1/P2 trial would not start in the test tenant, so MFA was per-user MFA.
- **The asset manager's bulk Transfer** in the Quick console ([managing assets](https://docs.aws.amazon.com/quick/latest/userguide/managing-assets.html)).
- Knowledge bases, apps, folders and themes (the script covers the first three; we had none to move).
- More than one namespace, more than a handful of users, or OIDC federation.
- A second Region or a second Quick account.

## Limits of the result

One account, one day, one console version. C2 may be a console change or a defect; the docs still
describe a transfer prompt. The flow edit gap and the connector list gap were each seen once.

# Amazon Quick: move password users to Entra ID SAML with MFA

A short explainer with a live test. Many Amazon Quick (formerly QuickSight) accounts were made with
"Quick-managed users and IAM federation" (`IDENTITY_POOL`). Their Quick-managed users sign in with a
password only: Quick has no MFA setting for them. This page shows how to keep the same Quick account,
add IAM federation through Microsoft Entra ID SAML with MFA, and move each user's dashboards,
datasets, spaces, agents and the rest to the new federated user before deleting the old one.

![Step 4 of the walkthrough: the old password user test2 and the new federated user fed1 on one slab, with dashed grant lines from fed1 to the six kinds of asset test2 owns, and the group tag grpA on both](img/walk-step-4.svg)

*The move in one picture: grant the new user what the old one had, then delete the old one.*

> **Status: live test in a test account, 1 January 2027, us-east-1.** One Quick Enterprise account,
> 3 password users, 2 Entra test users. MFA was enforced with Entra **per-user MFA**, not Conditional
> Access (no P1/P2 trial was offered in the test tenant). All names, IDs and the tenant on this page
> are made up (`111122223333`, `contoso.onmicrosoft.com`). Results: [RESULTS.md](RESULTS.md).
> Rerun: [STEPS.md](STEPS.md). Scripts: [SCRIPTS.md](SCRIPTS.md). Cleanup: [CLEANUP.md](CLEANUP.md).

**Spend:** Quick Enterprise list price, $250 per account per month plus $40 per user per month:
about $530/month at the peak of 7 users, about $410/month (about $0.56/hour) with the 4 users kept
after the test. S3, SPICE and IAM about $0. A Quick user removed mid-month is billed for the full month.

**Leftovers:** at the time of writing the test Quick account, its 4 users and test assets, 2 IAM roles,
the SAML provider, one S3 bucket and the Entra app and users were still in place, waiting for the
owner's go to run [CLEANUP.md](CLEANUP.md). All AWS items carry the tag `Project=ktws-live-quick-entra`.

## The struggle without it

A Quick-managed user is a user name and a password inside Quick. Quick offers MFA through IAM, Active
Directory or an external identity provider, and documents no MFA option for these users
([choosing an identity method](https://docs.aws.amazon.com/quick/latest/userguide/choosing-an-identity-method.html#multi-factor-authentication)).

| | Password users today | With Entra SAML + MFA |
|---|---|---|
| MFA | none | Entra per-user MFA or Conditional Access |
| Lockout, risk checks | not documented | Entra's |
| Leavers | delete in Quick by hand | turn off in Entra |
| Password sign-in | always open | closed once the user is deleted |
| New Quick account needed | - | no, same account |

- **Switching to IAM Identity Center means a new account.** The identity method is fixed at sign-up, and one AWS account holds one Quick subscription. IAM federation is already part of `IDENTITY_POOL`, so it needs no rebuild.
- **The federated user is a new Quick user.** `QuickFed/jane@contoso.onmicrosoft.com` is not linked to the old `jane`. It starts with no assets and no groups.
- **The console delete did not transfer.** The docs describe "Delete and transfer resources". In our test the bin icon deleted the user at once with no prompt; a dashboard and an analysis were lost for good (C2).
- **SSO does not shut the password door.** With Quick-initiated SSO ON, `?enable-sso=0` still lets a password user sign in. Only deleting the user closes it (C5).

## How it works

![Architecture: a browser user signs in at Microsoft Entra ID (tenant contoso.onmicrosoft.com, enterprise app AWS Single-Account Access, per-user MFA Enforced; Conditional Access not tested). Entra sends a SAML assertion with Role, RoleSessionName, SessionDuration 3600 and PrincipalTag:Email to AWS account 111122223333 in us-east-1, where the IAM SAML provider EntraID and role QuickFed (policy quicksight:CreateUser) let AssumeRoleWithSAML open Amazon Quick Enterprise, IDENTITY_POOL. There the federated user QuickFed/fed1 sits next to the password user test2. An admin laptop runs move-all.sh, compare.sh and delete-user against the Quick APIs](img/arch-overview.svg)

*What we built: Entra does the sign-in and MFA; AWS trusts Entra through a SAML provider and one role; Quick makes the federated user on first sign-in.*

1. **Entra ID** gets the gallery app **AWS Single-Account Access**, set to SAML. Its claims send a fixed `Role` (role ARN, provider ARN), `RoleSessionName` = user principal name, `SessionDuration` 3600 and `PrincipalTag:Email` ([Entra tutorial](https://learn.microsoft.com/en-us/entra/identity/saas-apps/amazon-web-service-tutorial)).
2. **MFA happens in Entra,** before any SAML reaches AWS. We used per-user MFA set to Enforced. Conditional Access is the better choice in production (it can target only the AWS app); the AWS side is the same for both.
3. **IAM** gets a SAML provider made from Entra's metadata XML, and a role `QuickFed` that trusts it (`sts:AssumeRoleWithSAML`, `sts:TagSession`) and allows `quicksight:CreateUser` ([SAML for Quick](https://docs.aws.amazon.com/quick/latest/userguide/setting-up-saml-identity-provider.html)).
4. **Quick** creates `QuickFed/<upn>` as an Author on first sign-in. With email syncing ON it takes the email from `PrincipalTag:Email` ([email syncing](https://docs.aws.amazon.com/quick/latest/userguide/jit-email-syncing.html)).
5. **The move** is a script: copy groups, grant the new user the old user's exact action set on every asset, compare, then `delete-user` ([SCRIPTS.md](SCRIPTS.md)).

## The walkthrough

**1.** Before: a password user owns dashboards, analyses, datasets, data sources, spaces and agents.

![Step 1: test2, a password user with a key on its front, linked to six assets; the password sign-in door is open](img/walk-step-1.svg)

**2.** Add the Entra app with SAML and per-user MFA, and the IAM SAML provider and role.

![Step 2: Entra ID tower and an MFA phone send SAML to an IAM card with SAML provider EntraID and role QuickFed](img/walk-step-2.svg)

**3.** The federated user signs in once at Entra with MFA; Quick creates it, empty.

![Step 3: fed1 appears on the slab, created by its first sign-in; it owns nothing and has no group](img/walk-step-3.svg)

**4.** Copy groups, then grant the new user every permission the old one had, per asset.

![Step 4: dashed grant lines from fed1 to all six assets, grpA copied to fed1; owner stays owner, viewer stays viewer](img/walk-step-4.svg)

**5.** Compare: on every asset the new user must hold all of the old user's actions.

![Step 5: a tick over each of the six assets; old is a subset of new on every asset](img/walk-step-5.svg)

**6.** Delete the old user with the API, not the console bin icon.

![Step 6: test2 is a dashed ghost, deleted by API; every asset is linked only to fed1](img/walk-step-6.svg)

**7.** The password path is closed: `?enable-sso=0` now ends at the AWS sign-in page.

![Step 7: the password door is barred and crossed out; fed1 owns the assets](img/walk-step-7.svg)

## The answer

![Results. C1 Entra sign-in with MFA: pass, per-user MFA. C2 console delete offers transfer: FAIL, no prompt, 2 lost. C3 groups must be re-added: pass. C4 script grant then delete: pass, 4 of 4 then 19 of 20. C5 enable-sso=0 after delete is closed: pass, open before delete. Bars: console bin icon on test1 left 0 moved, 2 orphaned, 2 lost; grant then delete-user on test3 moved 4 of 4; the extended move of test2 moved 19 and 1 My Space cannot move](img/results-chart.svg)

*What the docs and our plan expected, against what the live test showed.*

| Claim | Result |
|---|---|
| C1 Entra sign-in with MFA (per-user MFA) | **pass** |
| C2 console delete offers transfer | **FAIL**: no prompt, dashboard and analysis lost, dataset and data source left with no owner |
| C3 groups do not carry over, must be re-added | **pass** |
| C4 script: grant, check, then delete | **pass**: 4 of 4 BI assets, then 19 of 20 assets of all types |
| C5 password sign-in with `?enable-sso=0` | **pass**: works while the user exists, even with SSO ON; closed after delete |

![What moved: 17 assets moved with the same role and work in the console (data sources, datasets, analyses, dashboards, spaces, MCP connector, chat agents, topics v1 and v2); 2 moved by API with a console gap (the flow stays read-only, the API-made HTTP connector is not listed); 1 did not move (the personal My Space)](img/what-moves.svg)

*The extended move of one user: 20 assets where test2 was owner, co-owner or viewer.*

## Gotchas in short

Details: [GOTCHAS.md](GOTCHAS.md).

1. **Do not delete a user from Manage users and expect a transfer.** It deleted at once; lost dashboards and analyses cannot be restored. Orphaned datasets and data sources can be granted back by API.
2. **Personal "My Space" cannot be shared or moved.** It is deleted with the user. Ask users to move files to a shared space first. [space-mig.sh](SCRIPTS.md#space-migsh) copies a Space's items to a new `<name>-mig` Space for the new user; uploaded files have no API and must be re-uploaded.
3. **Flows stay read-only for the new owner,** even with all 13 owner actions. Ask the service team; plan to recreate flows that must be edited.
4. **Search APIs miss things.** An API-made action connector and personal spaces did not show in `search-*`. Use `list-*` calls too.
5. **Console topics are topics v2,** with their own `*-topics-v2` APIs.
6. **Analyses have no viewer role in the API.** Sharing an analysis makes a co-owner.
7. **`delete-user` leaves the old ARN** on most assets' permission lists.
8. **MFA checks:** per-user MFA defaults to Disabled, so confirm Enforced; Entra reuses a fresh MFA in the same browser; use one federated user per browser profile.

## Checklist

- [ ] The Quick account is `IDENTITY_POOL` (`describe-account-subscription` shows `AuthenticationType`).
- [ ] Entra app claims: `Role`, `RoleSessionName`, `SessionDuration`, `PrincipalTag:Email`.
- [ ] MFA really on: Conditional Access policy **On** (not Report-only), or per-user MFA **Enforced**.
- [ ] Email syncing for federated users is ON before the first wave.
- [ ] Each user signed in once through Entra, so the federated Quick user exists.
- [ ] Users moved personal "My Space" files to a shared space.
- [ ] `move-all.sh listall` plus `list-*` calls give the full inventory.
- [ ] `compare.sh` shows `old<=new=True` on every asset before `delete-user`.
- [ ] Old user deleted by API the same billing period.
- [ ] New user checks dashboards, spaces, connectors (Customize > Connectors) and agents (Customize > Agents) in the console.
- [ ] Review IAM principals with `quicksight:*`: they can still open Quick from the AWS console.

## Disclaimer

A personal test, not official AWS guidance. One test account, one Region, one Entra test tenant,
made-up data. The console and APIs may change; the C2 console behaviour and the flow gap should be
confirmed with AWS before you plan a real migration.

## License

[MIT-0](../LICENSE): use, copy and modify freely, no attribution required.

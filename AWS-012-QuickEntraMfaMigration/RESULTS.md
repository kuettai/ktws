# Results

Live test, 1 January 2027, 16:16 to 18:23 UTC, us-east-1, one test AWS account and one Entra test
tenant. Names and IDs below are made up; times are real.

![Results. C1 pass with per-user MFA, C2 FAIL with no transfer prompt and 2 assets lost, C3 pass, C4 pass with 4 of 4 then 19 of 20, C5 pass. Bars: the console bin icon left 0 of 4 assets moved, 2 orphaned, 2 lost; grant then delete-user moved 4 of 4; the extended move of test2 moved 19 of 20, the personal My Space could not move](img/results-chart.svg)

*C1 to C5, and what each delete path left behind.*

## 1. The five claims

| Claim | Result | Evidence |
|---|---|---|
| **C1** Entra user signs in to the `IDENTITY_POOL` account with MFA | **pass** (per-user MFA) | Authenticator prompt at Entra sign-in, then CloudTrail `AssumeRoleWithSAML` 17:16:01Z, no error, role `QuickFed`, provider `EntraID`, session tag `Email`. `describe-user`: `IdentityType IAM`, `Role AUTHOR`, email from the SAML tag, no email prompt. |
| **C2** console "Delete and transfer resources" moves assets | **FAIL** | Manage users > bin icon on `test1` deleted it at once, no transfer prompt or option. CloudTrail `DeleteUser` 17:17:39Z from the console. `db-test1` and `an-test1` gone (`restore-analysis` says not found). `src-test1` and `set-test1` stayed with empty permissions. |
| **C3** groups do not carry over | **pass** | `list-user-groups` for fed1 was `[]`; after `create-group-membership` it was `["grpA"]`. |
| **C4** grant, check, then `delete-user` moves assets | **pass** | `step9-move.sh test3 fed3`: 4 grants, 200 each. fed3 owned all four before and after `delete-user test3` (17:28:54Z). fed3 opened `db-test3` and saw north 10, south 20. |
| **C5** `?enable-sso=0` lets a password user in while SSO is ON | **pass** | SSO ON at 17:34:42Z. Default sign-in went to Entra; `?enable-sso=0` + `test2` + password signed in. After test2 was moved and deleted (18:05:47Z), the same URL showed no Quick password prompt and went to the AWS console sign-in page. |

**MFA scope.** We used Entra **per-user MFA** (Enforced, remember-MFA off, security defaults off).
**Conditional Access was not tested**: the P1/P2 trial could not be started in the test tenant. The
AWS and Quick side is the same for both, because MFA happens before Entra sends the SAML assertion.
Per-user MFA prompts at Entra sign-in for every app in the tenant; Conditional Access can target only
the AWS app.

An earlier fed1 sign-in at 17:09:54Z showed no MFA prompt: per-user MFA was still Disabled and Entra
reused the MFA from Authenticator registration. It is not counted as MFA evidence.

**Recovery after C2.** `update-data-source-permissions` and `update-data-set-permissions
--grant-permissions` gave fed1 the orphaned data source and dataset (6 and 10 owner actions), with the
SPICE data intact. The deleted dashboard and analysis could only be rebuilt.

## 2. The extended move: 20 assets of one user

`move-all.sh listall test2`, then `grantall test2 fed1` (with `EXTRA` for the connector and the
personal space that search missed), `compare.sh`, `delete-user test2`, `compare.sh` again. Group
`grpA` was copied first. Numbers are action counts.

| Asset | Type | Other owner | test2 before | fed1 after | Moved |
|---|---|---|---|---|---|
| src-test2 | data source | - | owner (6) | owner (6) | yes |
| set-test2 | dataset | - | owner (10) | owner (10) | yes |
| set-test1 | dataset | fed1 | viewer (5) | owner (10, already) | yes (skipped) |
| an-test2 | analysis | - | owner (7) | owner (7) | yes |
| an-test3 | analysis | fed3 | co-owner (7) | co-owner (7) | yes |
| db-test2 | dashboard | - | owner (8) | owner (8) | yes |
| db-test3 | dashboard | fed3 | viewer (3) | viewer (3) | yes |
| sp-test2-ui (console) | space | - | owner (14) | owner (14) | yes |
| sp-test2 (API) | space | - | owner (5) | owner (5) | yes |
| sp-fed3 | space | fed3 | co-owner (14) | co-owner (14) | yes |
| sp-fed3v | space | fed3 | viewer (4) | viewer (4) | yes |
| test2 "My Space" | personal space | - | owner (14) | none | **no** |
| mcp-test2-ui (console) | MCP connector | - | owner (6) | owner (6) | yes |
| conn-test2 (API) | action connector | - | owner (6) | owner (6) | yes, but not listed in the console |
| agent-test2-ui (console) | chat agent | - | owner (5) | owner (5) | yes |
| agent-test2 (API) | chat agent | - | owner (5) | owner (5) | yes |
| agent-fed3 | chat agent | fed3 | co-owner (5) | co-owner (5) | yes |
| topic-test2 (API) | topic v1 | - | owner (11) | owner (11) | yes |
| topic-test2-ui (console) | topic v2 | - | owner (6) | owner (6) | yes |
| Text summarizer (console) | flow | - | owner (13) | owner (13) | yes, but read-only in the console |

![What moved: 17 assets with the same role that work in the console, 2 moved by API with a console gap (the flow, the API-made HTTP connector), 1 did not move (My Space)](img/what-moves.svg)

*17 moved cleanly, 2 moved with a console gap, 1 could not move.*

## 3. What fed1 saw in the console

| Check | Result |
|---|---|
| Spaces `sp-test2-ui` (dashboard and file), `sp-fed3` (co-owner), `sp-fed3v` (viewer, no edit or share) | pass |
| Customize > Connectors > `mcp-test2-ui`, editable | pass |
| Customize > Connectors > `conn-test2` | **not listed** |
| Customize > **Agents** tab (not Discover / Browse all): the three agents | found there |
| Topics `topic-test2-ui` and `topic-test2` | pass |
| Dashboard `db-test2` editable; analyses `an-test2`, `an-test3` editable | pass |
| Dashboard `db-test3` as viewer | opens; fed1 holds exactly the 3-action viewer set |
| Flow "Text summarizer" | **opens read-only**; fed1 is its only principal with all 13 owner actions |

Why `conn-test2` is not listed: its owner set, chosen by API when we probed valid sets, has
`CreateActionConnector` where the console-made connector has `ListActionConnectors`. The likely fix
(not verified) is to grant `quicksight:ListActionConnectors` on it. A real migration copies the old
user's set, so a console-made connector keeps `ListActionConnectors`.

## 4. Space copy with space-mig.sh

Second live run, 2 January 2027, 02:55 to 03:15 UTC, us-east-1, a fresh Quick Enterprise account
(IAM and Quick-managed users, no Entra). Two Quick-managed users: `oldu` and `newu`. Space `sp-oldu`,
owned by `oldu`, held a dashboard, a dataset, an S3 knowledge base (one text file) and an HTTP
action connector. How it works: [SCRIPTS.md](SCRIPTS.md#space-migsh).

| Check | Result | Evidence |
|---|---|---|
| Dry run writes nothing | pass | printed 1 `create-space`, 1 add, 1 owner grant, 4 item grants; `newu` still had no Spaces |
| `--apply` makes `sp-oldu-mig` with the same items | **pass** | report `items 4, new 4, same yes`; `list-space-resources` old vs new: identical |
| New user owns it | **pass** | `describe-space-permissions sp-oldu-mig`: `newu` only, 14 actions; `search-spaces` owner `newu`: `sp-oldu-mig` |
| New user can open each item | **pass** | `newu` holds the old user's set on each: dashboard 8, dataset 10, knowledge base 14, connector 6 |
| Dashboard opens as the new user | **pass** | embedded session as `newu`: `db-oldu` shows north 10, south 20 |
| Quick chat sees the copy | **pass** | as `newu`: Add assets > Spaces lists only `sp-oldu-mig`; "what are the sales by region?" on it answered South 20, North 10 from `set-oldu` |
| Rerun is safe | pass | second `--apply` reused the Space; every item "new user already has access" |
| Still works after `delete-user oldu` | **pass** | `sp-oldu-mig` still owned by `newu` with 4 items; `newu` still on the dashboard |
| Old Space untouched | pass | `sp-oldu` kept 4 items and `oldu`'s 5 actions |
| Files uploaded into a Space | **not copyable** | no Space document API; the script only counts them |
| Personal My Space | **not tested** | `oldu` never got one: embedded console and chat sessions did not create it, and a full console sign-in needs the user's password |

Also seen: the knowledge base ingestion ended `FAILED` and the API gives no reason. It does not
change the copy: the new Space points at the same knowledge base. Its `PrimaryOwnerArn` stayed the
deleted `oldu`; there is no API to change it.

## 5. Other findings

- **Password sign-ins are in CloudTrail.** test2's `?enable-sso=0` sign-in logged `signin.amazonaws.com` `CredentialChallenge`, `CredentialVerification` and `UserAuthentication`, `CredentialType PASSWORD`, with the Quick user name and `LoginTo` the Quick start page. Federated sign-ins log `ConsoleLogin` and `AssumeRoleWithSAML`. You can alarm on failed verifications.
- **Stale ARNs.** After `delete-user`, the deleted user's ARN stays on most assets' permission lists (shown as a `null` principal on connectors). It was removed from `sp-fed3v`.
- **IAM principals with Quick permissions** can still open Quick from the AWS console with IAM's own MFA. The account creator became an `IAM` `ADMIN_PRO` Quick user.
- **Billing follows users.** A user removed mid-period is billed for the full period, so in a wave month you pay for old and new users.

# Amazon Quick in another Region with multi-Region IAM Identity Center

A short explainer, not a workshop. It shows how to run Amazon Quick in a Region other than your
IAM Identity Center home Region, by replicating Identity Center to that Region. It gives the
steps in order, the traps, a checklist and the cleanup.

![An engineer at a laptop, with a key and its copy floating above](img/hero.svg)

> **Status: Validated against AWS docs and a read-only account check. Not run end to end.**
>
> In a live trial, only the first step ran: creating the AWS Organization worked. The next step,
> enabling the Identity Center organization instance, is console only, and the trial was
> cancelled there. Everything it created was removed. See [STEPS.md](STEPS.md#what-ran-live).

## The struggle without it

An organization instance of Identity Center lives in one primary Region
([multi-Region Identity Center](https://docs.aws.amazon.com/singlesignon/latest/userguide/multi-region-iam-identity-center.html)).
Quick's agentic features are not offered in Malaysia
([Quick Regions](https://docs.aws.amazon.com/quicksuite/latest/userguide/regions.html)), so Quick
must go to us-east-1, away from your users. Without replication you had to build a second
identity setup.

| | Before | With multi-Region Identity Center |
|---|---|---|
| Identity stores | two (Malaysia + a second one) | one, copied to us-east-1 |
| Users and groups | made twice, kept in sync by hand | changed once, in the home Region |
| Sign-in | two portals or two passwords | one sign-in |
| Offboarding | remove the person twice | remove once |

- **A second Identity Center.** An account instance in us-east-1 works with Quick, but it is bound to one account and one Region, has no multi-account permissions, and cannot be replicated ([instance types](https://docs.aws.amazon.com/singlesignon/latest/userguide/identity-center-instances.html)). Its users are a separate copy of the ones in Malaysia.
- **Or a second organization**, with its own organization instance in us-east-1. That is a whole second set of accounts, users, groups and admins.
- **Or skip Identity Center for Quick**, and use IAM federation or Active Directory instead ([identity methods](https://docs.aws.amazon.com/quick/latest/userguide/choosing-an-identity-method.html)). Quick users then live outside the Identity Center you already run.
- **Every option drifts.** Two places to add, change and remove people means someone is missed. A leaver can keep Quick access after losing everything else.

## The scenario

| Part | Region |
|---|---|
| IAM Identity Center home (primary) Region | ap-southeast-5, Asia Pacific (Malaysia) |
| Identity Center additional Region | us-east-1, US East (N. Virginia) |
| Amazon Quick account | us-east-1 |

The same pattern works for other pairs. In the commands, `$PRIMARY` is your home Region and
`$TARGET` is the Region where Quick goes.

## Why

Quick is offered in ap-southeast-5, but its agentic features (chat, agents, research) are not.
The [Quick Regions page](https://docs.aws.amazon.com/quicksuite/latest/userguide/regions.html)
lists ap-southeast-5 with "Agentic Features: No" and us-east-1 with "Yes". So the Quick account goes
in us-east-1.

Your users live in Identity Center in Malaysia. Quick can use them from us-east-1 only if Identity
Center is also there. Since Quick can be created in an
[Identity Center additional Region](https://docs.aws.amazon.com/quicksuite/latest/userguide/setting-up-sso.html),
the answer is to replicate Identity Center to us-east-1, then create Quick there.

## How multi-Region Identity Center works

![Identity Center home Region in Malaysia, replica and Quick in us-east-1](img/architecture.svg)

1. **A multi-Region KMS key.** Identity Center must be encrypted with a customer managed,
   symmetric, multi-Region KMS key in the same account
   ([prerequisites](https://docs.aws.amazon.com/singlesignon/latest/userguide/multi-region-iam-identity-center.html#multi-region-prerequisites),
   [customer managed keys](https://docs.aws.amazon.com/singlesignon/latest/userguide/identity-center-customer-managed-keys.html)).
   A single-Region key cannot be converted later. You copy the key to us-east-1 with the same key policy
   ([multi-Region keys](https://docs.aws.amazon.com/kms/latest/developerguide/multi-region-keys-overview.html)).

2. **Add the Region.** `sso-admin add-region` copies users, groups, permission sets and settings
   from the home Region to us-east-1. The copy is asynchronous, and the home Region keeps working
   ([replicate to an additional Region](https://docs.aws.amazon.com/singlesignon/latest/userguide/replicate-to-additional-region.html)).
   In us-east-1 the Identity Store is read only: change users and groups in the home Region
   ([APIs in additional Regions](https://docs.aws.amazon.com/singlesignon/latest/userguide/api-support-in-additional-regions.html)).

3. **Create Quick with the CLI in us-east-1.** `quicksight create-account-subscription` with
   `--region us-east-1` makes us-east-1 the Quick capacity Region. This path is CLI only
   ([Quick multi-Region setup](https://docs.aws.amazon.com/quicksuite/latest/userguide/setting-up-sso.html),
   [apps table, footnote 4](https://docs.aws.amazon.com/singlesignon/latest/userguide/awsapps-that-work-with-identity-center.html)).
   Quick then signs users in through Identity Center in us-east-1
   ([apps across Regions](https://docs.aws.amazon.com/singlesignon/latest/userguide/multi-region-application-use.html)).

What copies where:

| Data | Changed in | Copied to |
|---|---|---|
| Users, groups, memberships | home Region | us-east-1 |
| Permission sets, account assignments | home Region | us-east-1 |
| Quick app and its assignments | us-east-1 | home Region |
| Sign-out, session revoke | either | both |

Sources: [replicate](https://docs.aws.amazon.com/singlesignon/latest/userguide/replicate-to-additional-region.html),
[apps across Regions](https://docs.aws.amazon.com/singlesignon/latest/userguide/multi-region-application-use.html),
[workforce access](https://docs.aws.amazon.com/singlesignon/latest/userguide/multi-region-workforce-access.html).

## The steps

![Step map: phases S, 0 to 8, and C](img/step-map.svg)

| Phase | What | Gate |
|---|---|---|
| S | Org, Malaysia opt-in, Identity Center org instance, test users | yes |
| 0 | Read-only preflight | yes |
| 1 | Multi-Region KMS key in the home Region | yes |
| 2 | Replica key in us-east-1, same policy | yes |
| 3 | Key permission for a delegated admin (if any) | optional |
| 4 | Switch Identity Center to the new key | yes |
| 5 | Add us-east-1 to Identity Center | yes |
| 6 | Second ACS URL in your IdP (external IdP only) | optional |
| 7 | Create Quick in us-east-1 | yes |
| 8 | Tests | no |
| C | Cleanup, in order | no |

Commands and checks for each step: [STEPS.md](STEPS.md). Cleanup: [CLEANUP.md](CLEANUP.md).

## Gotchas in short

Details and doc links: [GOTCHAS.md](GOTCHAS.md).

1. **Never change Quick app settings, or disable or delete the Quick app, in Identity Center.** That locks every user out of Quick, for good.
2. **Only tokens issued after replication work across Regions.** Users must sign in again.
3. **Apps copy across Regions.** The home Region's apps also show in us-east-1. Filter on `CreatedFrom`.
4. **An Identity Center organization instance is console only.** `sso-admin create-instance` makes account instances only.
5. **Your company's account rules may block creating an Organization.** Check first.
6. **Cleanup must also remove groups, the permission set and its assignment,** not only users.
7. **CloudTrail search by key ARN may return nothing.** Search by `EventSource=kms.amazonaws.com`.

## Checklist

- [ ] Identity Center is an **organization** instance, not an account instance.
- [ ] Identity source is the Identity Center directory or one external IdP, not Active Directory.
- [ ] Every app on the instance supports a customer managed key (see the [apps table](https://docs.aws.amazon.com/singlesignon/latest/userguide/awsapps-that-work-with-identity-center.html)).
- [ ] Both Regions show "Multi-Region Support" in [AWS Capabilities by Region](https://builder.aws.com/build/capabilities/explore).
- [ ] ap-southeast-5 is enabled in every account that needs it (it is an [opt-in Region](https://docs.aws.amazon.com/singlesignon/latest/userguide/regions.html)).
- [ ] The Quick account has no Quick subscription yet (one per account; the identity method cannot change).
- [ ] Key policy is the [baseline policy](https://docs.aws.amazon.com/singlesignon/latest/userguide/baseline-KMS-key-policy.html), with `AllowOrgPrincipalsViaIdentityCenterAndIdentityStore` and `AllowManagedApps`, on both keys.
- [ ] External IdP only: it accepts a second ACS URL.
- [ ] Users signed in again after step 5.
- [ ] `list-namespaces` in us-east-1 shows `CapacityRegion` us-east-1 and `CREATED`.
- [ ] Nobody edits the Quick app in the Identity Center console.

## Disclaimer

A personal explainer, not official AWS guidance. Read the linked AWS pages before you change a real
Identity Center instance. Practise in a sandbox organization first: every step here changes the
whole instance, for every user.

## License

[MIT-0](../LICENSE): use, copy and modify freely, no attribution required.

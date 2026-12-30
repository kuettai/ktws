# CDK Infrastructure

> Deployed, tested end to end with `infra/scripts/try_api.py e2e` and destroyed once (2026-12-30, us-east-1).

One stack, `RdgDealsStack` (or `RdgDealsStack-<participant>` in a shared account), in [infra/lib/deals-stack.ts](../infra/lib/deals-stack.ts).

| Resource | Name | Notes |
|---|---|---|
| Cognito user pool | `rdg-users` | No self sign-up (admin creates users). Groups `members`, `managers`. Attributes `custom:store_id`, `custom:customer_id` |
| App client | `rdg-app` | No secret, 1-hour tokens. SRP sign-in for the app; admin password sign-in (needs IAM) for `try_api.py` |
| HTTP API | `rdg-api` | Cognito JWT authorizer on all 8 `POST` routes; `$default` stage throttled to 10 requests/s, burst 20. Send the **ID token**: it carries the groups and `custom:*` attributes |
| Lambda | `rdg-api` | Python 3.13, arm64, 512 MB, 30 s, at most 5 at once. Code and synthetic data bundled locally (no Docker) |
| DynamoDB | `rdg-rules` | Rules, one JSON item each. Point-in-time recovery on |
| DynamoDB | `rdg-uses` | Daily uses per rule (`day`, `rule_id`); the cap is a conditional update |
| Log group | `/aws/lambda/rdg-api` | 2 weeks; deleted with the stack |
| IAM | function role | Read/write on the two tables; `bedrock:InvokeModel` on foundation models and this account's inference profiles |

No VPC, no NAT gateway, no always-on servers: idle cost is close to zero.

The 8 Lambda permissions (one per route) depend on each other in a chain, so CloudFormation creates and deletes them one at a time. Deleted all at once, Lambda refused some with `409 concurrent update` and `cdk destroy` failed.

## Parameters (`-c key=value`)

| Key | Default | Meaning |
|---|---|---|
| `region` | your profile's Region | Where to deploy |
| `modelId` | `us.amazon.nova-lite-v1:0` | Bedrock model or inference profile id; pick one you have access to in that Region |
| `participant` | empty | Shared account: suffix for the stack and every resource name |
| `owner` | `workshop` | `Owner` tag |
| `project` | `ktws-aws-003` | `Project` tag |

Every resource is tagged `Project`, `DataClass=synthetic`, `ManagedBy=cdk`, `Owner`.

## Commands

```bash
cd infra
npm ci
npx cdk synth -c region=<region>
npx cdk deploy -c region=<region> -c modelId=<model id>     # sandbox only
cd .. && uv run --project solutions/deals-app python infra/scripts/try_api.py --region <region> e2e && cd infra
npx cdk destroy -c region=<region>
```

```powershell
cd infra
npm ci
npx cdk synth -c region=<region>
npx cdk deploy -c region=<region> -c modelId=<model id>     # sandbox only
cd ..; uv run --project solutions/deals-app python infra/scripts/try_api.py --region <region> e2e; cd infra
npx cdk destroy -c region=<region>
```

`try_api.py` also has `users`, `call <user> <path> [json body]` and `delete-users`; with a participant, pass `--stack RdgDealsStack-<participant>`.

The tables and user pool use `RemovalPolicy.DESTROY`: `cdk destroy` deletes them and their data. That is right for a workshop sandbox and wrong for production.

## Not in this workshop
- Web hosting for the app and console pages (they run locally, M03-M05).
- A sign-in page: the app would use Cognito SRP sign-in; `try_api.py` signs in test users with admin credentials instead.

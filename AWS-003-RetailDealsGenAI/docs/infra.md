# CDK Infrastructure

> **Preview** - `npx cdk synth` passes; the stack has not been deployed end to end yet.

One stack, `RdgDealsStack` (or `RdgDealsStack-<participant>` in a shared account), in [infra/lib/deals-stack.ts](../infra/lib/deals-stack.ts).

| Resource | Name | Notes |
|---|---|---|
| Cognito user pool | `rdg-users` | No self sign-up (admin creates users). Groups `members`, `managers`. Attributes `custom:store_id`, `custom:customer_id` |
| App client | `rdg-app` | No secret, SRP sign-in, 1-hour tokens |
| HTTP API | `rdg-api` | Cognito JWT authorizer on all 8 `POST` routes; `$default` stage throttled to 10 requests/s, burst 20 |
| Lambda | `rdg-api` | Python 3.13, arm64, 512 MB, 30 s, at most 5 at once. Code and synthetic data bundled locally (no Docker) |
| DynamoDB | `rdg-rules` | Rules, one JSON item each. Point-in-time recovery on |
| DynamoDB | `rdg-uses` | Daily uses per rule (`day`, `rule_id`); the cap is a conditional update |
| Log group | `/aws/lambda/rdg-api` | 2 weeks |
| IAM | function role | Read/write on the two tables; `bedrock:InvokeModel` on foundation models and this account's inference profiles |

No VPC, no NAT gateway, no always-on servers: idle cost is close to zero.

## Parameters (`-c key=value`)

| Key | Default | Meaning |
|---|---|---|
| `region` | your profile's Region | Where to deploy |
| `modelId` | `us.amazon.nova-lite-v1:0` | Bedrock model or inference profile id; pick one you have access to in that Region |
| `participant` | empty | Shared account: suffix for the stack and every resource name |
| `owner` | `workshop` | `Owner` tag |

Every resource is tagged `Project=ktws-aws-003`, `DataClass=synthetic`, `ManagedBy=cdk`, `Owner`.

## Commands

```bash
cd infra
npm ci
npx cdk synth -c region=<region>
npx cdk deploy -c region=<region> -c modelId=<model id>     # preview, sandbox only
npx cdk destroy -c region=<region>
```

```powershell
cd infra
npm ci
npx cdk synth -c region=<region>
npx cdk deploy -c region=<region> -c modelId=<model id>     # preview, sandbox only
npx cdk destroy -c region=<region>
```

The tables and user pool use `RemovalPolicy.DESTROY`: `cdk destroy` deletes them and their data. That is right for a workshop sandbox and wrong for production.

## Not in this preview
- A sign-in helper script and test users.
- An end-to-end test against the deployed API.
- Tests for `DynamoRuleStore`.
- Web hosting for the app and console pages.

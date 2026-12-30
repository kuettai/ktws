# D2 M07: Deploy and Wrap-up (45m)

> **Preview** - `npx cdk synth` passes, but this stack has not been deployed end to end yet. Expect to fix things if you deploy.

## Objectives
- Read the AWS architecture for the same app, and run `cdk synth`.
- Know what changes on AWS: sign-in, where identity comes from, where rules live.
- Plan a real-store pilot.

## The stack (`infra/`, `RdgDealsStack`)

```mermaid
flowchart LR
  APP[App / console] -->|Cognito token| API[API Gateway HTTP API<br/>JWT check, throttled]
  API --> FN[Lambda: retail_deals.aws_lambda]
  FN --> RULES[(DynamoDB rules)]
  FN --> USES[(DynamoDB daily uses)]
  FN --> BR[Amazon Bedrock]
  COG[Cognito user pool<br/>no self sign-up] -.-> API
```

| Local demo | On AWS |
|---|---|
| No sign-in, 127.0.0.1 only | Cognito; API Gateway refuses any call without a valid token |
| Approver typed into a form | Approver = the manager's Cognito username, from the token |
| Store id from the request | Manager's store from the token (`custom:store_id`); a body value is ignored |
| Customer id from the request | From the token (`custom:customer_id`) |
| Rules in `data/out/rules.json` | DynamoDB; the daily cap is a conditional update |
| Any model | `bedrock:InvokeModel` only, set by `-c modelId=...` |

Details: [docs/infra.md](../docs/infra.md).

## Steps

1. **Synthesize (10m).** Needs Node.js 22+. The Region is a parameter; nothing in the repo names an account.

    ```bash
    cd infra
    npm ci
    npx cdk synth -c region=<region>
    ```

    ```powershell
    cd infra
    npm ci
    npx cdk synth -c region=<region>
    ```

    Open `cdk.out/RdgDealsStack.template.json` and find: the user pool with `AllowAdminCreateUserOnly: true`, `"AuthorizationType": "JWT"` on all 8 routes, the stage throttle (`DefaultRouteSettings`), and the one `bedrock:InvokeModel` statement.

2. **Read `aws_lambda.py` (15m).** In `solutions/deals-app/src/retail_deals/`. Find `authorize()`: members and managers get different routes, and identity fields are overwritten from the token. The tests in `tests/test_server_and_lambda.py` check that a member cannot approve and that a manager cannot approve for another store.

3. **Optional: deploy to a sandbox (preview).** Only in a sandbox account, with Bedrock model access in that Region.

    ```bash
    export AWS_PROFILE=workshop
    npx cdk bootstrap -c region=<region>       # once per account and Region
    npx cdk deploy -c region=<region> -c modelId=<model id>
    ```

    ```powershell
    $env:AWS_PROFILE = "workshop"
    npx cdk bootstrap -c region=<region>       # once per account and Region
    npx cdk deploy -c region=<region> -c modelId=<model id>
    ```

    Shared account: add `-c participant=<name>` so your stack and resources get their own names. Test users are made by an admin in the Cognito console (groups `members` or `managers`, attributes `custom:store_id` / `custom:customer_id`). A sign-in helper and an end-to-end test are not part of this preview.

4. **Clean up (5m).** If you deployed:

    ```bash
    npx cdk destroy -c region=<region>
    ```

    ```powershell
    npx cdk destroy -c region=<region>
    ```

    This deletes the tables, the user pool and the function. There is no undo.

5. **From demo to pilot (15m).** Discuss as a group, using the table:

    | Before a real pilot | Owner |
    |---|---|
    | Real max discount and margin floor | Pricing |
    | Consent for offers and purchase-history use | Legal / privacy |
    | Store stock and expiry feed, daily or better | Store ops / IT |
    | Who approves AI rules (manager, area manager, HQ) | Operations |
    | 20 test + 20 control stores, paired; 2 weeks baseline + 4-6 weeks live | Analytics |
    | Pass lines written down before day 1 | Business owner |
    | Sign-in hardening, monitoring, cost alarms | Engineering |

## Wrap-up
- The model suggests: it ranks picks (M03) and drafts rules (M04).
- Code decides: candidates, prices, deals, limits, distances and results are plain code, tested without a model.
- A person approves: no rule goes live without a manager.
- Synthetic lift is not lift. Only a real pilot, measured against control stores, can show it.

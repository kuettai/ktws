# D2 M07: Deploy and Wrap-up (45m, 65m with the optional deploy)

> Deployed, tested end to end and destroyed once (2026-12-30, us-east-1). The deploy is optional: sandbox accounts only.

## Objectives
- Read the AWS architecture for the same app, and run `cdk synth`.
- Know what changes on AWS: sign-in, where identity comes from, where rules live.
- Plan a real-store pilot.

![Data flow on AWS. Member member-c0001: 1, signs in to Cognito, group members, custom:customer_id C0001; 2, API Gateway checks the JWT, no token gives 401; 3, authorize() in the Lambda allows member routes only and takes customer_id from the token, POST /home has Bedrock rank the picks; 4, /checkout/confirm takes one daily use with a conditional ADD in DynamoDB; a member calling /rules gets 403. Manager manager-s01: 5, signs in, group managers, custom:store_id S01; 6, API Gateway JWT check, 10 requests per second, burst 20; 7, authorize() overwrites store_id and approver from the token; 8, /manager/chat drafts with Bedrock and tools, and /rules/approve stores the rule approved by manager-s01 even when the body says ai; another store's rule gives 404. The e2e script passed 15 checks; deploy took about 80 s](../img/flow-3-deploy.svg)

*What changes on AWS: who you are and which store you manage come from the Cognito token (real `try_api.py e2e` run).*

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

3. **Optional: deploy to a sandbox (10m).** Only in a sandbox account, with Bedrock model access in that Region. Cost: cents (no VPC, no NAT, pay per request).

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

    Shared account: add `-c participant=<name>` to every `cdk` command, so your stack and resources get their own names (`RdgDealsStack-<name>`, `rdg-<name>-*`). It takes about 80 seconds and ends with three outputs: `ApiUrl`, `UserPoolId`, `AppClientId`.

4. **Sign in and call the API end to end (10m).** `infra/scripts/try_api.py` makes two synthetic test users, `member-c0001` (group `members`, customer C0001) and `manager-s01` (group `managers`, store S01), signs them in with your AWS credentials, and calls the API with their ID tokens. No password is printed or saved. From the workshop folder:

    ```bash
    cd ..
    uv run --project solutions/deals-app python infra/scripts/try_api.py --region <region> e2e
    uv run --project solutions/deals-app python infra/scripts/try_api.py --region <region> call manager-s01 /rules
    ```

    ```powershell
    cd ..
    uv run --project solutions/deals-app python infra/scripts/try_api.py --region <region> e2e
    uv run --project solutions/deals-app python infra/scripts/try_api.py --region <region> call manager-s01 /rules
    ```

    Shared account: add `--stack RdgDealsStack-<name>` after `--region <region>`. A real run (bodies cut short):

    ```text
    PASS no token is refused: 401 {"message": "Unauthorized"}
    PASS member cannot list rules: 403 {"error": "managers only"}
    PASS manager cannot open the home page: 403 {"error": "members only"}
    PASS member home page (Bedrock ranks): 200 {"store_id": "S01", "time_band": "morning", "segment": "mixed", "source": "model", ...
    PASS seed rules are in DynamoDB: 200 {"rules": [{"rule_id": "r-S01-001", ...
    PASS manager AI drafts a rule (Bedrock + tools): 200 {"reply": "Draft combo deal with rule ID r-S01-002 waits for the manager's approval.", "drafts": ["r-S01-002"], ...
    PASS draft gives no deal yet: 200 ...
    PASS member cannot approve: 403 {"error": "managers only"}
    PASS manager approves (approver from token): 200 ...
    PASS rule is active in DynamoDB: 200 ...
    PASS deal now applies at checkout: 200 ...
    PASS confirm takes one daily use (conditional update): 200 ...
    PASS nearby deals include the new rule: 200 ...
    PASS approving twice is refused: 409 {"error": "r-S01-002 is active, only a draft can be approved"}
    PASS another store's rule is hidden: 404 {"error": "no such rule at your store"}
    e2e: PASS
    ```

    Read two of them closely. "manager approves" sends `"approver": "ai"` in the body, and the rule is still approved by `manager-s01`: the approver comes from the token. "seed rules" asks for store S09 and gets only S01 rules: the store comes from the token too.

5. **Clean up (5m).** If you deployed, from `infra/` (add the same `-c participant=<name>` if you used one):

    ```bash
    cd infra
    npx cdk destroy -c region=<region>
    aws cloudformation describe-stacks --region <region> --stack-name RdgDealsStack   # "does not exist"
    ```

    ```powershell
    cd infra
    npx cdk destroy -c region=<region>
    aws cloudformation describe-stacks --region <region> --stack-name RdgDealsStack   # "does not exist"
    ```

    This deletes the tables, the user pool (and the test users), the function and its log group. There is no undo.

6. **From demo to pilot (15m).** Discuss as a group, using the table:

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

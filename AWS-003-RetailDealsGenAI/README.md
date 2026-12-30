# Retail deals with GenAI: personalized picks, manager-approved deals, measured lift

A one- to two-day, hands-on workshop for **developers and data people** who want to add GenAI and personalization to a retail mobile app, and prove it works. The story is **Sunbird Mart**, a fictional convenience-store chain with 40 stores. Its app has 15% of all baskets today, and the chain wants more.

You build, on synthetic data:

- **Day 1**: synthetic customers, baskets and stock (including overstock and near-expiry items), customer profiles, a personalized home page ranked by Amazon Bedrock, and checkout deals worked out by plain code.
- **Day 2**: a manager AI (Amazon Bedrock with tools) that drafts deal rules, with a person approving every rule before it goes live; deals at stores near the customer; a results page that compares 20 test stores with 20 control stores (basket lift, margin per basket not lower); and the AWS deployment (CDK).

One idea runs through every module: **the model suggests, code decides, a person approves.** The model ranks items and drafts rules. It never sets a price. Plain code checks every answer, and only a manager can make a rule live.

Start with [learning-plan.md](learning-plan.md), then [prereqs.md](prereqs.md).

## Architecture

![Architecture of the deals API on AWS (RdgDealsStack): the customer app and the manager console sign in to a Cognito user pool, call an API Gateway HTTP API that checks the JWT, and one Lambda runs the app. The Lambda reads and saves rules in DynamoDB, takes daily cap uses with a conditional write, and calls Amazon Bedrock Converse only for home page picks and the manager chat; checkout, nearby and rule approval are plain code](img/arch-overview.svg)

*What you deploy in M07. Each module page has its own data-flow picture: [M03 picks](day1/03-picks-and-deals.md), [M04 manager AI](day2/04-manager-ai.md), [M07 deploy](day2/07-deploy-and-wrap-up.md).*

## The struggle without it

Without customer profiles, a model to rank picks and a manager AI, a convenience-store app treats
everyone the same, and nobody can say whether a deal worked.

| | Before | With this workshop |
|---|---|---|
| Home page | same items for every customer | ranked per customer (M02, M03) |
| Overstock, near expiry | the manager prints a sign | manager tells the AI, approves a draft rule (M04) |
| Deal rules | written by hand, checked by eye | drafted with tools, checked by a validator |
| Nearby stores | not shown | deals at stores near the customer (M05) |
| Did it work? | a guess | 20 test vs 20 control stores (M06) |

- **One offer for all.** Without a profile of what, when and where each customer buys, the app can only show the same banner and deals to everyone.
- **Slow, manual deals.** A store manager with a full storeroom has to write a rule or print a sign. With the manager AI ([Bedrock tool use](https://docs.aws.amazon.com/bedrock/latest/userguide/tool-use.html)), the words "my storeroom is full" become a draft rule, built on numbers from tools.
- **No guard on money.** Hand-written rules can break the max discount or margin floor. Here one validator checks every rule at save, at approval and on every cart, and only a person makes a rule live.
- **No proof.** Without test and control stores and pass lines set first, a rise in sales could be the season, not the deal. On our synthetic data, M06 shows items per basket +0.173 (95%: +0.112 to +0.234) and margin per basket +0.157; the generator put that lift in, so only a real pilot can prove it.
- **Picks without checks.** Ranking uses the [Converse API](https://docs.aws.amazon.com/bedrock/latest/userguide/conversation-inference.html), but code builds the candidate list and checks every answer. The model never sets a price.

## Status

| Part | State |
|---|---|
| Whole workshop | **Run end to end on AWS once (2026-12-30, us-east-1)**: every module, deploy, end-to-end API test, teardown |
| Code and tests | Reference app: 79 tests pass locally with a scripted model (no AWS, no Bedrock calls) |
| Infrastructure | `npx cdk synth` passes. Deployed, tested with `infra/scripts/try_api.py e2e`, and destroyed cleanly |
| Bedrock live runs | M03 picks and M04 manager AI run with `us.amazon.nova-lite-v1:0`; guide examples are real outputs |

See [Status and known limitations](learning-plan.md#status-and-known-limitations).

## Quick start (local, no AWS)

Optional: a 2-minute look at the reference app on your laptop. Needs Python 3.12+ and `uv`.

```bash
git clone https://github.com/kuettai/ktws.git
cd ktws/AWS-003-RetailDealsGenAI             # run every command in the guides from here
python3 data/generate_data.py               # synthetic data into data/out/
cd solutions/deals-app && uv sync
uv run retail-deals --fake-model serve      # http://127.0.0.1:8770/
```

```powershell
git clone https://github.com/kuettai/ktws.git
cd ktws\AWS-003-RetailDealsGenAI             # run every command in the guides from here
py data/generate_data.py                    # synthetic data into data/out/
cd solutions/deals-app; uv sync
uv run retail-deals --fake-model serve      # http://127.0.0.1:8770/
```

`--fake-model` needs no AWS. Without it, the app calls Amazon Bedrock (see [prereqs.md](prereqs.md)).

## Folder map

```
learning-plan.md            Objectives, agenda, status
prereqs.md                  Laptop, AWS account and Bedrock model access
day1/ day2/                 Module guides
docs/                       Data dictionary, rule format, infrastructure, glossary
data/                       generate_data.py (synthetic data), guardrails.json, seed_rules.json
deals-app/                  STARTER: the app with five TODOs (one per lab)
solutions/deals-app/        REFERENCE: profiles, picks, deal engine, validator, rules + approval,
                            manager AI, nearby deals, results, local server, Lambda handler
infra/                      CDK: RdgDealsStack (Cognito, HTTP API, Lambda, DynamoDB, Bedrock access)
kiro/                       Steering file for Kiro
```

## Tests

```bash
# from the workshop folder; each ( ... ) returns to it
python3 data/generate_data.py
(cd solutions/deals-app && uv run pytest)    # reference: all modules, scripted model, no AWS
(cd deals-app && uv run pytest tests/test_m01_data.py)   # starter: M01 passes from the start
(cd infra && npm ci && npx cdk synth -c region=us-east-1)
```

```powershell
# from the workshop folder; each line returns to it with Pop-Location
py data/generate_data.py
Push-Location solutions/deals-app; uv run pytest; Pop-Location
Push-Location deals-app; uv run pytest tests/test_m01_data.py; Pop-Location
Push-Location infra; npm ci; npx cdk synth -c region=us-east-1; Pop-Location
```

`(cd deals-app && uv run pytest)` fails on purpose until the five labs are done.

## Costs and safety

- **Local modules cost nothing.** With `--fake-model` nothing calls AWS. With Bedrock, each home page or manager chat is one or a few model calls: cents for a whole workshop day with a small model.
- **Module 07 (deploy) is optional.** The stack has no VPC and no NAT gateway, so idle cost is close to zero; you pay per request (Lambda, API Gateway, DynamoDB, Bedrock). Use a **sandbox** account, never production. Delete it when done: `npx cdk destroy`.
- **Synthetic data only.** Never load real customer data into this workshop. The profiles hold no names or contact data; the location is rounded to about 1 km and never stored.
- **The local server has no sign-in.** It listens on 127.0.0.1 only and refuses other addresses. Don't expose it.

## Disclaimer

This is a community workshop, **not an official AWS workshop**. Sunbird Mart and all its data are made up. The code is sample code for learning: review it before reusing it, and don't run it against production data. Any "lift" in the results comes from numbers the data generator puts in; only a pilot in real stores can show real lift.

## License

MIT-0. See [LICENSE](../LICENSE).

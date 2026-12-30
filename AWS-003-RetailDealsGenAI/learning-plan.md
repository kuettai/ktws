# Learning Plan: Retail Deals with GenAI

## Audience

Developers and data people at a (fictional) convenience-store chain, Sunbird Mart, who will add GenAI and personalization to the chain's app.

- **Strong:** reading Python, SQL or data work, the business (stores, baskets, stock).
- **New:** Amazon Bedrock, tool use, guardrails for AI output, test-vs-control measurement.

**Design principle:** the model suggests, code decides, a person approves. You write the checks around the model. Kiro (or any AI coding assistant) can write most of the code; you review it against the tests and the rules in [kiro/steering/deal-rules.md](kiro/steering/deal-rules.md).

## The business goal

Sunbird Mart has 1,000 stores in real life; the workshop uses 40. Today the app is part of about 15% of all baskets. The goal is 40%. The ideas:

| Idea | Module | Where GenAI is used | Where it is NOT used |
|---|---|---|---|
| Know each customer: what, when, where | M02 | Not at all | All of it: counts and shares |
| Personalized home page | M03 | Rank items and write a short "why" | Choosing candidates, prices, stock checks |
| Checkout deals ("Combo unlocked") | M03 | Not at all | All of it: a pure rule engine |
| Manager picks items to push (overstock, near expiry) | M04 | Draft a rule from the manager's words | Numbers (tools), limits (validator), going live (a person) |
| Deals at nearby stores | M05 | Not at all | Distance, privacy rounding |
| Did it work? | M06 | Not at all | Test vs control, difference in differences |

## Workshop outcomes

By the end, participants can:

1. Generate repeatable synthetic retail data, including the edge cases a demo needs (overstock, near expiry).
2. Build customer profiles that are useful for targeting and hold no personal data.
3. Use Amazon Bedrock (Converse API) to rank a code-built candidate list, and check the model's answer in code.
4. Explain why prices and discounts come from a rule engine, not from the model.
5. Build a tool-use agent that drafts deal rules, and stop it from making anything live without a person.
6. Write a guardrails validator (max discount, margin floor, caps, approved items) and use it at save, at approval and on every cart.
7. Serve location-based deals while keeping the location coarse and unstored.
8. Measure a pilot with test and control stores, and state the pass lines before you look at the result.
9. Test AI code without calling a model: scripted model replies, fixed data, fixed clock.

## Environment

- Laptop: Python 3.12+, `uv`, Git, Kiro (or another editor). Node.js 22+ only for Module 07 (`cdk synth`). Full list: [Prerequisites](prereqs.md).
- AWS: an AWS **sandbox** account with Amazon Bedrock model access, for the live parts of Modules 03 and 04. Every module also runs with `--fake-model` or with the tests' scripted model, with no AWS at all.
- Data: synthetic only, made on your laptop by [data/generate_data.py](data/generate_data.py).

## Agenda

Two days at a relaxed pace. Skip the optional parts and Module 07 to fit one long day.

### Day 1: data, profiles, picks and deals

| # | Module | Time | Outcome |
|---|---|---|---|
| 00 | [Overview](day1/00-overview.md) | 30m | Story, architecture, where the model is and is not used |
| 01 | [Synthetic data](day1/01-synthetic-data.md) | 45m | Generate stores, SKUs, customers, baskets, stock; find the two scenarios |
| 02 | [Customer profiles](day1/02-customer-profiles.md) | 60m | Lab: `build_profile`; segments; what the model may see |
| 03 | [Home page picks and checkout deals](day1/03-picks-and-deals.md) | 90m | Lab: `check_picks`; Bedrock ranking; the deal engine |

| Time | Item |
|---|---|
| 09:00-09:30 | M00 Overview |
| 09:30-10:15 | M01 Synthetic data |
| 10:15-10:30 | Break |
| 10:30-11:30 | M02 Customer profiles |
| 11:30-12:30 | Lunch |
| 12:30-14:00 | M03 Picks and deals |
| 14:00-14:15 | Break |
| 14:15-15:00 | Day 1 review: run the local demo, open questions |

### Day 2: manager AI, nearby deals, results, deploy

| # | Module | Time | Outcome |
|---|---|---|---|
| 04 | [Manager AI with human approval](day2/04-manager-ai.md) | 90m | Lab: `RuleStore.approve`; tool-use loop; the two scenarios; injection |
| 05 | [Nearby-store deals](day2/05-nearby-deals.md) | 45m | Lab: `nearby_deals`; coarse location |
| 06 | [Results: test vs control](day2/06-results.md) | 60m | Lab: difference in differences; pass lines; what synthetic lift means |
| 07 | [Deploy and wrap-up](day2/07-deploy-and-wrap-up.md) | 45m | `cdk synth`, optional deploy and end-to-end test, cleanup, a real pilot plan |

| Time | Item |
|---|---|
| 09:00-10:30 | M04 Manager AI |
| 10:30-10:45 | Break |
| 10:45-11:30 | M05 Nearby deals |
| 11:30-12:30 | M06 Results |
| 12:30-13:30 | Lunch |
| 13:30-14:15 | M07 Deploy and wrap-up |

### Checkpoints

- After M01: `uv run pytest tests/test_m01_data.py` passes; you can name the overstock and near-expiry items.
- After M02: `tests/test_m02_profiles.py` passes.
- After M03: `tests/test_m03_picks_and_deals.py` passes; the home page works with `--fake-model` (and with Bedrock, if you have access).
- After M04: `tests/test_m04_manager_ai.py` passes; a draft gives no deal until a person approves it.
- After M05 and M06: their tests pass; `uv run pytest` in `deals-app/` is all green.
- After M07: `npx cdk synth` passes. If you deployed: `try_api.py e2e` ends with `e2e: PASS`, and `cdk destroy` leaves nothing behind.

## Status and known limitations

**Run end to end on AWS once (2026-12-30, us-east-1, `us.amazon.nova-lite-v1:0`): every module, the deploy, the API end-to-end test and `cdk destroy`.**

- The tests use a scripted model. The live Bedrock steps (M03 step 5, M04 step 3) were run with Amazon Nova Lite; the example outputs in those steps are from that run. Another model, or the same one on another day, gives other words.
- `infra/` was deployed and called end to end with `infra/scripts/try_api.py e2e` (Cognito sign-in, HTTP API, Lambda, DynamoDB, Bedrock). `DynamoRuleStore` has unit tests on in-memory tables (`tests/test_dynamo_rule_store.py`).
- The data is synthetic, and the pilot effect is an input (`--effect`). The results page shows how to measure, not that deals work.
- The results interval uses per-store changes (20 vs 20 stores), which is better than per-basket, but a real pilot should also pair stores and run a power check first.
- The local server has no sign-in and keeps manager chat history in memory. It is a demo, bound to 127.0.0.1.
- No Amazon Personalize in this version: profiles and candidates are plain code, and Bedrock ranks. A real chain with millions of baskets would likely add Personalize for candidates.

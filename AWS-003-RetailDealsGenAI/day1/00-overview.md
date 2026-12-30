# D1 M00: Overview (30m)

> Run end to end on AWS once (2026-12-30, us-east-1, Amazon Nova Lite): every module, the deploy and the teardown.

## Objectives
- Know the story: Sunbird Mart, 40 stores, app in 15% of baskets, goal 40%.
- See the parts you will build, and where the model is and is not used.
- Know the one rule of this workshop: **the model suggests, code decides, a person approves.**

## Architecture

![Architecture of the deals API on AWS (RdgDealsStack). 1: the customer app (Cognito group members) and the manager console (group managers) sign in to a Cognito user pool with no self sign-up. 2: they POST with the ID token to an API Gateway HTTP API that checks the JWT on all 8 routes and throttles at 10 requests per second, burst 20. 3: one Lambda (Python 3.13, arm64, 512 MB, at most 5 at once, synthetic data bundled, logs kept 2 weeks) runs the app. 4: it reads and saves rules in a DynamoDB rules table. 5: it takes one daily cap use with a conditional ADD in a DynamoDB uses table. 6: it calls Amazon Bedrock Converse with InvokeModel only. Only /home (ranks 12 candidates) and /manager/chat (5 tools, drafts only) use the model; checkout, nearby and rule approval are plain code](../img/arch-overview.svg)

*What M07 deploys, and which route uses the model (dark chips). Locally the same app runs on 127.0.0.1:8770 with no sign-in.*

## The story

Sunbird Mart is a fictional convenience-store chain. Customers buy coffee in the morning, a sandwich at lunch, drinks and snacks in the evening. Most pay at the till without the app. When they use the app, the chain knows who they are and can make offers that fit.

Store managers have a daily problem: too much of one item in the storeroom (**overstock**), or items that expire tomorrow (**near expiry**). Today they print a sign. In this workshop, they tell an AI what is wrong, the AI drafts a deal, and the manager approves it. The app then shows that deal to the right customers, at that store and at stores nearby.

HQ wants proof. So 20 stores get the new app features (**test**), 20 stores do not (**control**), and a results page compares them.

## What you build

```mermaid
flowchart LR
  subgraph App[Customer app]
    HOME[Home page]
    CART[Checkout]
    NEAR[Nearby deals]
  end
  subgraph Manager[Manager console]
    CHAT[Chat with the AI]
    APPROVE[Approve / reject]
  end
  PROF[Profiles M02] --> PICKS
  PICKS[Picks M03: code builds candidates, model ranks, code checks] --> HOME
  ENGINE[Deal engine M03: pure code] --> CART
  ENGINE --> NEAR
  CHAT --> AGENT[Manager AI M04: Bedrock + tools]
  AGENT -->|draft only| RULES[(Rules)]
  APPROVE -->|a person| RULES
  VAL[Validator M04: plain code] --- RULES
  RULES --> ENGINE
  DATA[(Synthetic data M01)] --> PROF
  DATA --> RES[Results M06: test vs control]
```

| Part | Module | Model? | Why |
|---|---|---|---|
| Synthetic data | M01 | No | Same seed, same data, so tests can check exact numbers |
| Profiles | M02 | No | Counts are facts; a model would only add errors |
| Home page picks | M03 | **Ranks** a code-built list, writes "why" | Good at "what fits this person"; code checks every pick |
| Checkout deals | M03 | No | Money: same cart, same price, every time |
| Manager AI | M04 | **Drafts** rules with tools | Turns "my storeroom is full" into a rule; tools give the numbers |
| Validator, approval | M04 | No | Limits and sign-off must not depend on a model |
| Nearby deals | M05 | No | Distance math and privacy |
| Results | M06 | No | Statistics |

## What a model must never do here

- Set a price or a discount on its own.
- Make a rule live.
- See a customer id, a name or a location.
- Follow instructions found inside data (an item name, a manager's quoted text).

Each of these has a test in `tests/`. You will read them in the modules.

## How the labs work

Each lab has a TODO in `deals-app/` and a test file that turns green when the TODO is done. Ask Kiro to complete the TODO, then **review** its code against the checklist in the module. The finished code is in `solutions/deals-app/`.

```bash
cd deals-app
uv run pytest tests/test_m01_data.py
```

```powershell
cd deals-app
uv run pytest tests/test_m01_data.py
```

## Discuss (5m)
- Which of your own app's features would you trust a model with? Which never?
- What would "proof" look like for your HQ?

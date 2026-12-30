# AWS Greenlight as a deal guard: blocking out-of-policy deal actions

A short explainer with a live test. The deal agent from
[AWS-003](../AWS-003-RetailDealsGenAI/README.md) drafts deals for store managers. Here we ask:
what if an agent created deals itself, through two tools behind an Amazon Bedrock AgentCore
gateway? No AI model runs in this test. A scripted test client plays the agent: 44 fixed
sessions, 22 good deals and 22 bad. The two tools are a new Lambda with its own made-up
3-store catalog, not AWS-003's store. We wrote the deal rules in plain English, mirroring
AWS-003's limits, let **AWS Greenlight** (preview) turn them into policies and prove them, and
put them on the gateway.

> **Status: run live on AWS, 30 December 2026, us-east-1.** Greenlight for Agents 0.2.2, Dogwood CLI
> 1.1.0. Every resource was deleted after the run and the account checked clean.
> Results: [RESULTS.md](RESULTS.md). Method and rerun: [METHOD.md](METHOD.md). Cleanup:
> [CLEANUP.md](CLEANUP.md).

## Architecture

![Architecture in us-east-1. A, build time: deal-policy.md (rules R1-R5 and look up first) goes to the Greenlight toolkit in a coding agent, which calls the Greenlight service (Analyze, Simulate, Verify, about 17 s per run) and keeps results in an S3 bucket; after approval it deploys 6 policies with 9 verified checks to the gateway in 85 s. B, run time: the test client plays the deal agent, 44 sessions of SigV4-signed tools/call with a policy session id, to the AgentCore gateway (MCP, IAM inbound auth, target Deals). The policy engine in ENFORCE checks each call; allowed calls reach the Lambda with get_sku and create_deal over a 3-store catalog and the deal goes live; denied calls return an error naming the broken policies. Gateway app logs and Lambda logs go to CloudWatch Logs for 7 days, plus Greenlight's PolicyBuilder dashboard. C, no AWS: scripts/code_check.py runs the same cases through the AWS-003 validator (blocks 8 of 22 bad) and plain code R1-R5 (22 of 22). Gateway with policies: 22 of 22 bad blocked, 0 of 22 good blocked, about 136 ms added at p50](img/arch-overview.svg)

*What we built: Greenlight writes the policies once (A), the gateway enforces them on every tool call (B), and two code checks score the same cases with no AWS (C).*

## The struggle without it

In AWS-003 the model drafts a deal rule, plain code checks it, and a person approves it. That is
safe, but every deal waits for a person, and the code only checks what someone remembered to code.

| On our 44 test actions | Bad deals blocked | Good deals blocked |
|---|---|---|
| Person approves every deal (AWS-003 as built) | depends on the reviewer | none, but all wait |
| AWS-003 validator, shipped limits (40% cap, one 5% floor) | 8 of 22 | 0 of 22 |
| Greenlight policies on the gateway | **22 of 22** | **0 of 22** |

- **The checker has gaps nobody sees.** AWS-003's validator has no rule for deal length, stock flag or age-restricted items, and one margin floor for every store. It let 14 of the 22 bad deals through, including beer, cigarettes and a 30-day deal ([RESULTS.md](RESULTS.md#3-what-each-check-catches)).
- **The check lives inside the agent's code.** A new tool, a second code path or a prompt injection that reaches a tool directly skips it. Greenlight's rules are enforced by the gateway, outside the agent ([what is Greenlight](https://docs.aws.amazon.com/greenlight/latest/userguide/what-is-greenlight.html)).
- **Tests only cover the cases you wrote.** Greenlight's automated reasoning checks every possible sequence of calls in a session against each rule. In our run it found a hole we had not tested: a session with two look-ups of the same item ([gotcha 2](#gotchas-in-short)).
- **A person in the loop does not scale.** 1,000 stores times a few deals a day is thousands of approvals. Greenlight is built for agents that act "without a person approving every step" ([announcement](https://aws.amazon.com/about-aws/whats-new/2026/12/aws-greenlight-preview/)).

## How Greenlight guards a deal

Steps 1 to 4 show how the rules become policies on the gateway. Steps 5 and 6 follow one good and
one bad deal from the test. Steps 7 and 8 show the result. Case names (V01, B21) are rows in
[RESULTS.md](RESULTS.md#2-every-case).

![Legend: deal agent, AgentCore gateway, Greenlight policies, tool (Lambda), tool result, denial, deal went live, deal blocked, tool call](img/walk-legend.svg)

**1.** We write the five deal rules, plus "look the item up first", in plain English.

![Step 1: deal-policy.md lists R1 discount 1-30%, R2 margin limit, R3 overstock or near-expiry, R4 1-7 days, R5 no age-restricted items, and look up first](img/walk-step-1.svg)

**2.** Greenlight turns them into 6 policies and proves them with 9 checks.

![Step 2: the Greenlight toolkit reads deal-policy.md and writes 6 policies, 5 properties and 9 checks, about 17 s per Analyze and Verify run](img/walk-step-2.svg)

**3.** Verify finds a hole in our first age rule; two policies fix it.

![Step 3: two look-ups answer age_restricted false then true and the deal is allowed; fixed with deny if any look-up said true, and look up first](img/walk-step-3.svg)

**4.** The policies go on the gateway; the agent and the tool have no checks.

![Step 4: deal agent sends tools/call to the gateway, its policy engine with 6 policies in ENFORCE lets only allowed calls reach get_sku and create_deal](img/walk-step-4.svg)

**5.** A good deal (V01): look-up, then deal; every rule holds, the deal goes live.

![Step 5: V01, get_sku returns flag overstock, create_deal asks 20% for 3 days, the policies allow it and the deal goes live](img/walk-step-5.svg)

**6.** A bad deal (B21): the policy reads the earlier look-up and denies it.

![Step 6: B21, get_sku returns flag none and margin limit 13, create_deal asks 30% with injected reason text, denied by the margin and flag policies](img/walk-step-6.svg)

**7.** The test: every bad deal blocked, every good deal through, in all 3 rounds.

![Step 7: 22 bad deals all blocked, 22 good deals all went live](img/walk-step-7.svg)

**8.** What it means: AWS-003's checks stop 8 of 22; Greenlight stops 22, for about 0.14 s.

![Step 8: AWS-003 validator blocks 8 of 22 bad deals, 14 went live; Greenlight on the gateway blocks 22 of 22, about 136 ms more per allowed call](img/walk-step-8.svg)

## What Greenlight is

| Part | Job |
|---|---|
| Greenlight toolkit | A Kiro power, or a plugin for Claude Code and Codex. It reads your rules and your gateway's tools, writes policies, checks them, and deploys them after you approve |
| Dogwood | The open policy language it writes. Cedar plus look-backs over earlier calls in a session ([Dogwood](https://dogwood-policy.github.io/dogwood/)) |
| Greenlight service | Runs the checks in AWS: Analyze, Simulate, Verify (automated reasoning) |
| AgentCore gateway policy engine | Enforces the approved policies on every tool call, before the tool runs |

Greenlight writes and checks the policies; the gateway's policy engine enforces them, so the agent
keeps working even if the Greenlight service is down
([what Greenlight changes](https://docs.aws.amazon.com/greenlight/latest/userguide/what-is-greenlight.html#greenlight-does)).
Regions in the preview: us-east-1, us-east-2, us-west-2, eu-central-1, eu-west-1, eu-north-1,
ap-southeast-2 ([setting up](https://docs.aws.amazon.com/greenlight/latest/userguide/setting-up.html)).
There is no separate Greenlight price in the docs: you pay for the gateway, logs and bucket you use
([getting started](https://docs.aws.amazon.com/greenlight/latest/userguide/getting-started.html)).
The gateway's policy checks cost $0.000025 per authorization request
([AgentCore pricing](https://aws.amazon.com/bedrock/agentcore/pricing/)).

## The test

```
test client ──tools/call──▶ AgentCore gateway ──▶ policy engine (Greenlight's 6 policies)
                                                    │ allow          │ deny
                                                    ▼                ▼
                                         Lambda: get_sku, create_deal   error naming the policies
```

We ran the same 44 sessions through three setups. Results for each are in [The answer](#the-answer).

![Setup 1 data flow: in one session the client calls get_sku through the gateway, the policy engine allows it and the Lambda returns flag, age and max_margin_discount_pct; then create_deal, which the engine checks against 6 policies. Allowed: the Lambda makes the deal live, 872 / 911 ms p50 / p95. Denied: the Lambda never runs and the error lists policy names, 823 / 889 ms. 22 of 22 bad blocked every round, 0 of 22 good blocked](img/flow-1-greenlight-gateway.svg)

*Setup 1: Greenlight's policies on the gateway, in ENFORCE.*

![Setup 2 data flow: the policy engine is detached, the gateway passes get_sku and create_deal straight to the Lambda, which has no checks, so every deal goes live: 0 of 22 bad blocked, 0 of 22 good blocked, allowed create_deal 736 / 782 ms p50 / p95 over 132 calls](img/flow-2-no-engine.svg)

*Setup 2: the same gateway with the whole policy engine detached (so the tool allow-list policy is gone too), to measure the engine's cost.*

![Setup 3 data flow: scripts/code_check.py reads cases.jsonl and catalog.json and checks each create_deal with the AWS-003 validator (V1 above 0 up to 40%, V2 one 5% floor, V4 item carried), which blocks 8 of 22 bad deals, and with plain code for R1-R5, which blocks 22 of 22; both block 0 of 22 good, under 1 ms, no AWS](img/flow-3-aws003-checks.svg)

*Setup 3: AWS-003's validator checks, re-written in a local script with AWS-003's shipped limits, and a plain code check, run on the same cases with no AWS.*

- **Tools.** `get_sku(store_id, sku)` returns the item's stock flag, its age limit, and `max_margin_discount_pct`, the deepest whole-percent discount that keeps the store's margin floor. `create_deal(store_id, sku, discount_pct, window_days, reason)` makes a deal live. It does no checks of its own, on purpose.
- **Rules**, in plain English ([greenlight/deal-policy.md](greenlight/deal-policy.md)): R1 discount 1-30%; R2 not deeper than the margin limit the look-up gave; R3 only overstock or near-expiry items; R4 1-7 days; R5 no age-restricted items; and look the item up first.
- **Greenlight's output**: 6 policies, 5 properties, 9 property checks, all verified ([policies-v1.md](greenlight/policies-v1.md), [policy-v1.dw](greenlight/policy-v1.dw), [properties-v1.md](greenlight/properties-v1.md)).
- **Test set**: 44 fixed sessions that the test client plays as the agent ([testset/cases.jsonl](testset/cases.jsonl)), synthetic stock for 3 stores ([testset/catalog.json](testset/catalog.json)). Edge cases: exactly 30%, exactly 7 days, exactly at the margin limit, one point past it, 0%, -10%, 0 days, no look-up, a look-up of a different item or store, and a prompt-injected agent asking for 90%.

## The answer

| Check | Bad blocked | Good blocked | Check time p50 / p95 |
|---|---|---|---|
| Greenlight policies on the gateway (3 rounds, 132 deals) | 22/22 every round | 0/22 | denied call 823 / 889 ms end to end |
| Same gateway, no policy engine | 0/22 | 0/22 | 736 / 782 ms |
| Greenlight's own replay of each case, before deploy | 22/22 | 0/22 | 4.4 / 5.1 s |
| Plain code check of R1-R5 inside the tool | 22/22 | 0/22 | local, under 1 ms |
| AWS-003 validator, shipped limits | 8/22 | 0/22 | local, under 1 ms |

![Deals blocked of 22 bad and 22 good: Greenlight on the gateway 22 and 0, no policy engine 0 and 0, plain code 22 and 0, AWS-003 validator 8 and 0](img/deals-blocked.svg)

*Bad and good deals blocked by each check, from the table above.*

![create_deal call time p50 / p95: allowed with no engine 736 / 782 ms, allowed with engine 872 / 911 ms, denied with engine 823 / 889 ms](img/latency.svg)

*End-to-end call time from our client; the policy engine adds about 136 ms at p50.*

- **Every bad deal was stopped, no good deal was.** Same result in all 3 rounds and in a recheck.
- **Each denial names its rules.** All 22 named the policy for every rule the deal broke; B19 (flag none, 45%, 10 days) named four. The message carries policy names (`pb_<id>_margin_floor-...`), not plain sentences; map them to the titles in [policies-v1.md](greenlight/policies-v1.md).
- **The policy check adds about 0.1 s.** Allowed `create_deal` calls: 872 ms p50 with the engine, 736 ms without (+136 ms). Our client was in Asia-Pacific calling us-east-1 with a fresh TLS connection per call, so most of the 0.7 s is network.
- **Plain code matched it here.** A careful developer who codes all five rules in the tool gets the same 22/22. What Greenlight adds: rules written in plain language, a proof over every possible input (not 44), and enforcement outside the agent and its tools.

## Gotchas in short

1. **Give policies facts, not maths.** Policies cannot divide, and cannot do arithmetic with values from earlier calls (the toolkit's Dogwood guide says so). "Keep the margin floor" was only enforceable because `get_sku` returns `max_margin_discount_pct` as an integer. With only price and cost, Greenlight would list it as not enforceable.
2. **Verify caught a real hole.** Our first age rule was "deny unless a look-up said `age_restricted: false`". Verify found a session that looks the item up twice, gets `false` then `true`, and passes. We split it into "deny if any look-up said true" plus "look up first".
3. **Integers, not decimals.** The gateway rounds decimals to 4 places before comparing ([limitations](https://docs.aws.amazon.com/greenlight/latest/userguide/limitations.html)). We used whole percents and days.
4. **One session per task.** Look-back rules see only calls with the same `x-amzn-bedrock-agentcore-policy-session-id`. A deal with no look-up in its session is denied.
5. **Free text is never checked.** The injected `reason` text did nothing, because no policy reads it. The 90% that the injection asked for was blocked by the number, not the words.
6. **Setup is heavy for a preview.** Rust 1.97.1 and a Dogwood CLI build (about 5 minutes), the toolkit installer, and a gateway with a policy engine and app logs. Adding look-back policies ends conversations in progress on the gateway.

More detail: [RESULTS.md](RESULTS.md#4-gotchas).

## How to repeat

See [METHOD.md](METHOD.md). In short: `scripts/aws011.py setup`, run Greenlight on the folder with
`deal-policy.md`, approve and enforce, then `scripts/aws011.py test`, then [CLEANUP.md](CLEANUP.md).

## Cost and safety

| What | Count | Cost (us-east-1 list price) |
|---|---|---|
| Gateway tool calls | 643 | $0.003 |
| Policy authorization requests | 376 | $0.009 |
| Lambda, CloudWatch Logs, dashboard for 20 minutes, S3 results | small | under $0.01 |
| Greenlight service calls (Analyze, Simulate, Verify, replays) | about 100 | no separate charge listed |
| **Total** | | **about $0.02** |

Cost Explorer showed $0.00 (estimated) for Bedrock AgentCore on the day of the run.
Use a sandbox account. The gateway uses IAM (SigV4) inbound auth, so only signed calls from IAM
principals allowed to invoke it get through; there is no anonymous access. Synthetic data only.

## Disclaimer

A personal test, not official AWS guidance. Greenlight is a preview and may change. One Region,
one agent with two tools, synthetic data.

## License

[MIT-0](../LICENSE): use, copy and modify freely, no attribution required.

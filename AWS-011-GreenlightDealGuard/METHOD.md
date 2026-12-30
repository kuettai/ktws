# Method: how we tested, and how to rerun it

The idea: put two deal tools (a new Lambda with its own synthetic 3-store catalog) behind an
AgentCore gateway, let AWS Greenlight write and prove policies from plain-English rules, put them
on the gateway, then have a scripted test client ([aws011.py](scripts/aws011.py)) play the agent
and send the same 44 fixed sessions through the gateway with and without the policy engine.
No AI model runs in the test. Score the same sessions with two plain code
checks that need no AWS.

What you need: a sandbox AWS account, a Greenlight Region (we used us-east-1), Linux or macOS with
gcc, curl, unzip and tar, Python 3.11+, [uv](https://docs.astral.sh/uv/), AWS CLI v2.32+, and an
admin-like profile for setup. Run everything from this folder. Set your profile once:

```bash
export AWS011_PROFILE=<your-sandbox-profile>      # scripts pass it to boto3
export AWS011_REGION=us-east-1                    # default
```

## S1. Install Greenlight and the Dogwood CLI

From the [setting up guide](https://docs.aws.amazon.com/greenlight/latest/userguide/setting-up.html):

```bash
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh     # Rust, if you have none
rustup toolchain install 1.97.1
cargo +1.97.1 install --locked --root ~/policy-builder-deps dogwood-cli@1.1.0   # about 5 min
curl -fsSL https://downloads.aws.com/aws-greenlight/plugins/LTS/latest/install.sh | bash
```

The installer asks which coding agent to add it to (Kiro as a power, Claude Code or Codex as a
plugin). We used `--agents none` and drove the toolkit's skill directly; in Kiro, start
`kiro-cli chat --v3` and say `govern my agent`.

## S2. The agent's tools behind a gateway

```bash
uv run --with boto3 scripts/aws011.py setup
uv run --with boto3 scripts/aws011.py warmup
```

`setup` creates, all tagged `Project=ktws-live-aws011`:

| Resource | Name |
|---|---|
| Lambda (Python 3.12) with [handler.py](scripts/lambda_src/handler.py) and [catalog.json](testset/catalog.json) | `ktws-aws011-deal-tools` |
| IAM roles: Lambda (own logs only), gateway (invoke that Lambda, use its policy engine) | `ktws-aws011-lambda-role`, `ktws-aws011-gateway-role` |
| AgentCore gateway, MCP, IAM (SigV4) inbound auth, target `Deals` with [tool_schema.json](scripts/tool_schema.json) | `ktws-aws011-deal-gateway` |
| Policy engine in ENFORCE, with one allow-list policy for the two tools | `ktws_aws011_DealEngine` |
| Gateway application logs to CloudWatch Logs, 7-day retention | `/aws/vendedlogs/bedrock-agentcore/gateway/APPLICATION_LOGS/ktws-aws011-deal-gateway` |

The gateway role's policy-engine permissions follow Greenlight's help desk sample:
`GetPolicyEngine`, `AuthorizeAction`, `PartiallyAuthorizeActions` on the engine and gateway, and
`GetWorkloadAccessToken`. Without them, look-back policies fail.

`warmup` sends 10 normal sessions (look up, then a valid deal), so the gateway has recorded calls.

## S3. Greenlight writes, proves and enforces the policies

Make a folder for the Greenlight project, copy [greenlight/deal-policy.md](greenlight/deal-policy.md)
into it, and start your coding agent there:

```
generate policies for gateway ktws-aws011-deal-gateway in us-east-1 from ./deal-policy.md, with profile <your profile>
```

What we answered, step by step:

| Step | Our answer |
|---|---|
| Agent | AgentCore Gateway `ktws-aws011-deal-gateway`; Runtime: Skip |
| Sources | `deal-policy.md` as a requirement document |
| Results bucket | Create a bucket for AWS Greenlight (then we added the `Project` tag) |
| Clarifications | Approve all (the agent's word: don't trust the agent) |
| Decisions | No scenarios waited. Verify flagged R5 (see [RESULTS.md](RESULTS.md#4-gotchas)); we rewrote it as two policies and left the first out |
| Approval | Approve, version 1 |
| Enforcement | Enforce (a test gateway; on a real one, start with Log only) |

The approved set is in [greenlight/policy-v1.dw](greenlight/policy-v1.dw) (account and gateway
ids replaced by placeholders) and explained in [greenlight/policies-v1.md](greenlight/policies-v1.md).
The properties and their check results are in [greenlight/properties-v1.md](greenlight/properties-v1.md).

## S4. Run the test set

```bash
python3 scripts/make_cases.py                     # writes testset/cases.jsonl (already in the repo)
uv run --with boto3 scripts/aws011.py test enforce 3          # 3 rounds through the gateway
uv run --with boto3 scripts/aws011.py engine off
uv run --with boto3 scripts/aws011.py test no-engine 3        # the same, engine detached (allow-list gone too)
uv run --with boto3 scripts/aws011.py engine on
uv run --with boto3 scripts/aws011.py test enforce-recheck 1
python3 scripts/greenlight_replay.py <greenlight project folder>   # Greenlight's own replay
python3 scripts/code_check.py                     # AWS-003 validator and plain code, no AWS
python3 scripts/score.py                          # explanation score, catch table
```

Each case is one scripted session with its own policy session id: usually `get_sku`, then
`create_deal`. The last call is judged. `allow` means the tool ran; `deny` means the gateway
returned a policy error. Latency is the client's wall time for each `tools/call`, SigV4-signed,
one new HTTPS connection per call.

The two baselines in [code_check.py](scripts/code_check.py):

- **aws003**: the AWS-003 validator's checks (V1 discount 0-40%, V2 one 5% margin floor, V4 item carried), re-written here and run locally with the values from AWS-003's shipped `guardrails.json`. No AWS-003 code or resources run.
- **code**: R1-R5 coded directly, with direct access to the stock table.

## S5. Clean up

See [CLEANUP.md](CLEANUP.md).

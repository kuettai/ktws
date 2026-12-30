# Reference deals app (solution)

The finished code for every module. The starter, with TODOs, is in [`../../deals-app/`](../../deals-app/).

| File (`src/retail_deals/`) | Module | Job |
|---|---|---|
| `data.py` | M01 | Load the synthetic CSV files |
| `profiles.py` | M02 | Customer profile from basket history |
| `llm.py` | M03 | Model interface: `BedrockModel`, `ScriptedModel` (tests), `FakeModel` (no AWS) |
| `picks.py` | M03 | Home page: candidates, model ranking, `check_picks` |
| `engine.py` | M03 | Checkout deals (no AI) |
| `validator.py` | M04 | Guardrails V1-V6 (no AI) |
| `rules.py` | M04 | Rule store, drafts, human approval, daily caps |
| `manager_agent.py` | M04 | Bedrock tool-use loop that drafts rules |
| `nearby.py` | M05 | Coarse location, distance, nearby deals |
| `results.py` | M06 | Test vs control, difference in differences, results page |
| `server.py`, `web/` | all | Local demo server (127.0.0.1 only) |
| `aws_lambda.py` | M07 | The same routes behind API Gateway, identity from the Cognito token, DynamoDB rule store (tested end to end with `infra/scripts/try_api.py e2e`) |

```bash
uv sync
uv run pytest                                  # no AWS, scripted model
uv run retail-deals --fake-model serve         # http://127.0.0.1:8770/
```

```powershell
uv sync
uv run pytest                                  # no AWS, scripted model
uv run retail-deals --fake-model serve         # http://127.0.0.1:8770/
```

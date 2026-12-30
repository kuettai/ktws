# Prerequisites

About **20 minutes**. Modules 01-06 run on your laptop. AWS is needed only for the live Bedrock steps (optional) and for Module 07.

- [ ] [Get the workshop code](#get-the-workshop-code)
- [ ] [Install the laptop tools](#laptop-tools)
- [ ] [Check that it runs](#check-that-it-runs)
- [ ] Optional: [AWS profile and Bedrock model access](#aws-profile-and-bedrock-model-access)

## Get the workshop code

```bash
git clone https://github.com/kuettai/ktws.git
cd ktws/AWS-003-RetailDealsGenAI
```

```powershell
git clone https://github.com/kuettai/ktws.git
cd ktws\AWS-003-RetailDealsGenAI
```

**Run every command in these guides from this folder** (the **workshop folder**), unless a step says otherwise (for example `cd deals-app`). Open the same folder in Kiro.

## Laptop tools

- [ ] Python 3.12+ and [`uv`](https://docs.astral.sh/uv/)
- [ ] Git
- [ ] Kiro, or another editor with an AI assistant
- [ ] Module 07 only: Node.js 22+ and the AWS CLI v2

On Windows, install them with winget, and use `py` where the guides say `python3`:

```powershell
winget install Python.Python.3.12 astral-sh.uv OpenJS.NodeJS.LTS Git.Git Amazon.AWSCLI
```

## Check that it runs

```bash
python3 data/generate_data.py
cd deals-app && uv sync && uv run pytest tests/test_m01_data.py
```

```powershell
py data/generate_data.py
cd deals-app; uv sync; uv run pytest tests/test_m01_data.py
```

Expected: `6 passed`.

## AWS profile and Bedrock model access

Only for the live Bedrock steps and Module 07. Use a **sandbox** account, never production.

1. Make a named profile, for example `workshop` (`aws configure sso --profile workshop`, or temporary keys from your sandbox portal).
2. Pick a Region where Amazon Bedrock has a small text model you can use. In the Bedrock console, open **Model access** (or the model catalog) and make sure your account can use it.
3. Note the **model id** or **inference profile id** (for example `us.amazon.nova-lite-v1:0`). The app reads it from `--model-id` or `DEALS_MODEL_ID`, and the Region from `--region` or your profile.
4. Test it:

    ```bash
    export AWS_PROFILE=workshop
    aws bedrock-runtime converse --region <region> --model-id <model id> \
      --messages '[{"role":"user","content":[{"text":"Say OK"}]}]'
    ```

    ```powershell
    $env:AWS_PROFILE = "workshop"
    aws bedrock-runtime converse --region <region> --model-id <model id> `
      --messages '[{\"role\":\"user\",\"content\":[{\"text\":\"Say OK\"}]}]'
    ```

    Expected: a JSON reply with `"stopReason": "end_turn"`.

    The app (Python) and the AWS CLI can pick different credentials: Python reads `AWS_DEFAULT_PROFILE` before `AWS_PROFILE`. If `AWS_DEFAULT_PROFILE` is set in your shell, set it to the same profile, or unset it.

The app needs only `bedrock:InvokeModel` on that model. It does not need admin rights.

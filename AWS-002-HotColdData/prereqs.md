# Prerequisites

About **30 minutes**. You deploy nothing to AWS before the workshop.

- [ ] [Get the workshop code](#get-the-workshop-code)
- [ ] [Install the laptop tools](#laptop-tools)
- [ ] [Set up your AWS profile](#set-up-your-aws-profile)
- [ ] [Check your region](#check-your-region)
- [ ] [Run the local check](#run-the-local-check)

## Get the workshop code

```bash
git clone https://github.com/kuettai/ktws.git
cd ktws/AWS-002-HotColdData
```

```powershell
git clone https://github.com/kuettai/ktws.git
cd ktws\AWS-002-HotColdData
```

**Run every command in these guides from this folder** (`ktws/AWS-002-HotColdData`, the
**workshop folder**), unless a step says otherwise (for example `cd tiering`).

## Laptop tools

- [ ] Python 3.12+ and [`uv`](https://docs.astral.sh/uv/) (it makes every Python environment for you)
- [ ] Docker Desktop or Finch, with Compose (`docker compose version` or `finch compose version`)
- [ ] Node.js 22+ (CDK)
- [ ] AWS CLI v2 (`aws --version`)
- [ ] Git
- [ ] An editor. Kiro works well: open the workshop folder.

On Windows, the guides' commands work in PowerShell; use `py` where a guide says `python3`.
With Finch, write `finch compose` where a guide says `docker compose`.

## Set up your AWS profile

Use a **sandbox** account, never production. Make a profile named `workshop`, then use it in
every terminal:

```bash
aws configure sso --profile workshop        # or set temporary keys with aws configure set ...
export AWS_PROFILE=workshop
export AWS_REGION=<region>                  # the region you checked below, e.g. one near you
aws sts get-caller-identity
```

```powershell
aws configure sso --profile workshop
$env:AWS_PROFILE = "workshop"
$env:AWS_REGION = "<region>"
aws sts get-caller-identity
```

The region is a parameter everywhere: CDK reads it from `AWS_REGION` (or your profile), the
`hcd.aws` commands take `--region`. Nothing in the code names a region or an account.

## Check your region

The reader view needs Aurora PostgreSQL **17.11+ or 18.6+** with lake query support
(the feature is called `AuroraAnalytics`). List the versions and look for that word:

```bash
aws rds describe-db-engine-versions --engine aurora-postgresql --region <region> \
  --query "DBEngineVersions[].[EngineVersion, SupportedFeatureNames]" --output text
```

```powershell
aws rds describe-db-engine-versions --engine aurora-postgresql --region <region> `
  --query "DBEngineVersions[].[EngineVersion, SupportedFeatureNames]" --output text
```

Pick a version from the list. The stack uses `18.6` by default; for another one, deploy with
`-c engineVersion=17.11` (M02). If the list is empty, choose another region. S3 Tables must also
be offered in that region.

## Run the local check

```bash
docker compose up -d
cd solutions/tiering && uv sync && uv run pytest -q && cd ../..
```

```powershell
docker compose up -d
cd solutions/tiering; uv sync; uv run pytest -q; cd ../..
```

You should see all tests pass, with the PostgreSQL flow tests skipped (M02 turns them on).

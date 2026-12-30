#!/usr/bin/env bash
# Runs ON the load client (via ssm-run.sh). Installs psql, pgbench, jq, and an AWS CLI new
# enough to know `aws rds create-branch` (the AL2023 image's CLI 2.38 does not).
# The client has no internet: 00-infra-up.sh's caller uploads the CLI zip to s3://$BUCKET/tools/
#   curl -o awscli-arm.zip https://awscli.amazonaws.com/awscli-exe-linux-aarch64.zip
#   aws s3 cp awscli-arm.zip s3://$BUCKET/tools/awscli-arm.zip
set -euo pipefail
dnf -y -q install postgresql17 postgresql17-contrib jq unzip >/dev/null
cd /tmp && aws s3 cp --region "$REGION" --quiet "s3://$BUCKET/tools/awscli-arm.zip" awscli.zip
rm -rf aws && unzip -q awscli.zip && ./aws/install --update >/dev/null
hash -r
/usr/local/bin/aws --version
psql --version; pgbench --version
/usr/local/bin/aws rds create-branch help >/dev/null && echo "create-branch: ok"

# Rerun

Repeat the whole test in your own account. What each step measures: [METHOD.md](METHOD.md).

## You need

- An AWS account where the preview is open, in us-east-2, eu-central-1 or ap-south-1.
- AWS CLI 2.44 or newer on your machine (it has `aws rds create-branch`), plus `jq` and `curl`.
- Rights to create a VPC, VPC endpoints, EC2, IAM role, Secrets Manager secret, S3 bucket and Aurora.
- About 2 hours and about $10 (see [RESULTS.md](RESULTS.md#cost-of-this-run)).

## Steps

```bash
cd scripts
export REGION=us-east-2 STATE=$PWD/state.env
./00-infra-up.sh                                   # VPC, endpoints, client, secret, two parents
. ./state.env
# the client has no internet: give it a new AWS CLI through the bucket
curl -o awscli-arm.zip https://awscli.amazonaws.com/awscli-exe-linux-aarch64.zip
aws s3 cp awscli-arm.zip s3://$BUCKET/tools/awscli-arm.zip --region $REGION
aws rds wait db-instance-available --region $REGION --db-instance-identifier $P10-w1
aws rds wait db-instance-available --region $REGION --db-instance-identifier $P100-w1
./ssm-run.sh 01-client-setup.sh 600
./ssm-run.sh 10-load-parent.sh 14400 CLUSTER=$P10  TARGET_GB=10  PAR=4 CUSTOMERS=2000000
./ssm-run.sh 10-load-parent.sh 14400 CLUSTER=$P100 TARGET_GB=100 PAR=8 CUSTOMERS=10000000
./ssm-run.sh 15-masking-setup.sh 600 CLUSTER=$P10
./ssm-run.sh 15-masking-setup.sh 600 CLUSTER=$P100
./ssm-run.sh 30-branch-tests.sh 7200 CLUSTER=$P10  BRANCH=iso-p10  MAXACU=16
./ssm-run.sh 30-branch-tests.sh 7200 CLUSTER=$P100 BRANCH=iso-p100 MAXACU=16
./ssm-run.sh 40-pr-flow.sh 3600 CLUSTER=$P10  BRANCH=pr-101 MAXACU=8
./ssm-run.sh 40-pr-flow.sh 3600 CLUSTER=$P100 BRANCH=pr-102 MAXACU=8
./ssm-run.sh 45-parallel.sh 3600 CLUSTER=$P10 N=5 MAXACU=4
./ssm-run.sh 50-old-way.sh 7200 CLUSTER=$P10  SUBNETS=ktws-live-aws009-subnets SG=$SG
./ssm-run.sh 50-old-way.sh 7200 CLUSTER=$P100 SUBNETS=ktws-live-aws009-subnets SG=$SG
./60-branch-acu.sh $P10:iso-p10 $P10:pr-101 $P100:iso-p100 $P100:pr-102 \
  "$(date -u -d '-3 hours' +%FT%TZ)" "$(date -u +%FT%TZ)"
./90-teardown.sh                                   # see CLEANUP.md
```

- The two loads can run at the same time, each from its own shell. They took 8 and 39 minutes.
- Each `ssm-run.sh` waits for its command and prints the output. A full copy is in the bucket under `ssm/`.
- `30-branch-tests.sh` leaves its branch in place, and `50-old-way.sh` leaves its two copies and the snapshot. `90-teardown.sh` deletes them. The branch's TTL (2 h) deletes it too; the copies keep billing.
- Run `90-teardown.sh` even if a step fails. Do not leave the parents stopped instead (see [CLEANUP.md](CLEANUP.md)).

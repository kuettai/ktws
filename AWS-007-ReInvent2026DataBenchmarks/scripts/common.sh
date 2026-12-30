# Sourced by every bench script. No account IDs or secrets live here: they are looked up.
# Region is fixed: Athena powered by DuckDB (preview) and the public TPC-H data are in us-east-1.
set -euo pipefail
export AWS_PAGER=""
REGION=us-east-1
PROJECT=reinvent-recap-bench
BENCH_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ACCOUNT="$(aws sts get-caller-identity --region us-east-1 --query Account --output text)"
# Bucket names. Set any of these before you run a script to use your own names.
# One shared S3 bucket for staging data, code zips and Athena results.
STAGE_BUCKET="${STAGE_BUCKET:-${PROJECT}-${ACCOUNT}-use1}"
# Bench 2: the versioned general purpose bucket behind the S3 Files file system.
FILES_BUCKET="${FILES_BUCKET:-rrb-b2-files-${ACCOUNT}}"
# Bench 1 and bench 3: S3 table buckets.
B1_TABLE_BUCKET="${B1_TABLE_BUCKET:-rrb-b1-events}"
B3_TABLE_BUCKET="${B3_TABLE_BUCKET:-rrb-b3-aurora-target}"
# Python with duckdb + boto3 (setup scripts create it if missing). Big files go here too.
WORK="${WORK:-$BENCH_DIR/.work}"
PY="$WORK/venv/bin/python"

# tags in the three spellings AWS APIs use
tags_kv()   { echo "Key=Project,Value=$PROJECT Key=Bench,Value=$1"; }            # ec2/rds/iam/s3files style
tags_map()  { echo "{\"Project\":\"$PROJECT\",\"Bench\":\"$1\"}"; }               # map style
now_ms()    { date +%s%3N; }
log()       { echo "[$(date -u +%H:%M:%S)] $*" >&2; }

ensure_venv() {
  if [ ! -x "$PY" ]; then
    python3 -m venv "$WORK/venv"
    "$WORK/venv/bin/pip" -q install duckdb boto3
  fi
}

ensure_stage_bucket() {
  if ! aws s3api head-bucket --region us-east-1 --bucket "$STAGE_BUCKET" 2>/dev/null; then
    aws s3api create-bucket --region us-east-1 --bucket "$STAGE_BUCKET" >/dev/null
    aws s3api put-bucket-tagging --region us-east-1 --bucket "$STAGE_BUCKET" \
      --tagging "TagSet=[{Key=Project,Value=$PROJECT},{Key=Bench,Value=shared}]"
    aws s3api put-public-access-block --region us-east-1 --bucket "$STAGE_BUCKET" \
      --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
  fi
}

# Athena helper: run one statement, wait, print "state qid ms scanned_bytes"
athena_run() {  # athena_run <workgroup> <sql> [catalog] [database]
  local wg="$1" sql="$2" cat="${3:-AwsDataCatalog}" db="${4:-default}" qid st
  qid=$(aws athena start-query-execution --region us-east-1 --work-group "$wg" \
        --query-execution-context "Catalog=$cat,Database=$db" \
        --query-string "$sql" --query QueryExecutionId --output text) || { echo "FAILED	-	0	0	start-query-execution refused"; return 0; }
  while :; do
    st=$(aws athena get-query-execution --region us-east-1 --query-execution-id "$qid" \
         --query 'QueryExecution.Status.State' --output text)
    case "$st" in SUCCEEDED|FAILED|CANCELLED) break;; esac
    sleep 1
  done
  aws athena get-query-execution --region us-east-1 --query-execution-id "$qid" \
    --query '[QueryExecution.Status.State,QueryExecution.QueryExecutionId,QueryExecution.Statistics.TotalExecutionTimeInMillis,QueryExecution.Statistics.DataScannedInBytes,QueryExecution.Status.StateChangeReason]' \
    --output text
}

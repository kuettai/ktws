#!/bin/bash
# For each asset, print the old and the new user's direct action sets and whether the new
# user holds every action the old one had (old<=new). Run before and after delete-user.
#   ./compare.sh <old-user> <new-user> <assets-file>
# assets-file: one "type id" per line, types as in move-all.sh (see assets.example.txt).
# Build it from `move-all.sh listall <old>` plus any list-* finds that search missed.
ACCT=${ACCT:?set ACCT to your AWS account ID, e.g. 111122223333}
R=${AWS_REGION:-us-east-1}; NS=${NS:-default}
A="--region $R --aws-account-id $ACCT"
arn() { echo "arn:aws:quicksight:$R:$ACCT:user/$NS/$1"; }
O=$(arn "${1:?old user}"); N=$(arn "${2:?new user}"); FILE=${3:?assets file}

describe() { # type -> "describe command|id flag"
  case "$1" in
    datasource) echo "describe-data-source-permissions|--data-source-id";;
    dataset) echo "describe-data-set-permissions|--data-set-id";;
    analysis) echo "describe-analysis-permissions|--analysis-id";;
    dashboard) echo "describe-dashboard-permissions|--dashboard-id";;
    folder) echo "describe-folder-permissions|--folder-id";;
    space) echo "describe-space-permissions|--space-id";;
    actionconnector) echo "describe-action-connector-permissions|--action-connector-id";;
    agent) echo "describe-agent-permissions|--agent-id";;
    topic) echo "describe-topic-permissions|--topic-id";;
    topicv2) echo "describe-topic-permissions-v2|--topic-id";;
    flow) echo "get-flow-permissions|--flow-id";;
    knowledgebase) echo "describe-knowledge-base-permissions|--knowledge-base-id";;
    app) echo "describe-app-permissions|--app-id";;
  esac
}

grep -v '^\s*#' "$FILE" | while read -r t id; do
  [ -z "$t" ] && continue
  IFS='|' read -r cmd flag <<< "$(describe "$t")"
  [ -z "$cmd" ] && { echo "$t: unknown type"; continue; }
  aws quicksight $cmd $A $flag "$id" --output json 2>/dev/null | python3 -c '
import json,sys
t,i,o,n=sys.argv[1:5]
try: d=json.load(sys.stdin)
except Exception: print(f"{t:15} {i[:36]:36} describe failed"); sys.exit()
def acts(p): return set(next((x["Actions"] for x in d.get("Permissions",[]) if x["Principal"]==p),[]))
a,b=acts(o),acts(n)
others=[x["Principal"].split("/")[-1] for x in d.get("Permissions",[]) if x["Principal"] not in (o,n)]
print(f"{t:15} {i[:36]:36} old={len(a):2} new={len(b):2} old<=new={a<=b} others={others}")
' "$t" "$id" "$O" "$N"
done

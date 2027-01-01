#!/bin/bash
# List (and optionally copy) every Quick asset of one user, across 13 asset types:
# data sources, datasets, analyses, dashboards, folders, spaces, action connectors,
# agents, topics (v1 and v2), flows, knowledge bases, apps.
#
#   ./move-all.sh list     <user>          assets the user OWNS
#   ./move-all.sh listall  <user>          assets where the user is owner, co-owner or viewer,
#                                          with the user's action set on each
#   ./move-all.sh grant    <old> <new>     copy groups, then give <new> the exact action set
#   ./move-all.sh grantall <old> <new>     <old> has on each asset (owned / any role)
#
# Never deletes anything. Delete the old user yourself, after compare.sh is clean.
# EXTRA="type:id type:id" adds assets that search missed (see SCRIPTS.md).
# Needs: AWS CLI v2 with the Quick (quicksight) commands for spaces, agents, flows; python3.
set -u
ACCT=${ACCT:?set ACCT to your AWS account ID, e.g. 111122223333}
R=${AWS_REGION:-us-east-1}; NS=${NS:-default}
A="--region $R --aws-account-id $ACCT"
arn() { echo "arn:aws:quicksight:$R:$ACCT:user/$NS/$1"; }

# type | search cmd | filter style U/L | owner filter | list key | id key | describe-perm cmd | id flag | update cmd
TYPES='
datasource|search-data-sources|U|DIRECT_QUICKSIGHT_OWNER|DataSourceSummaries|DataSourceId|describe-data-source-permissions|--data-source-id|update-data-source-permissions
dataset|search-data-sets|U|QUICKSIGHT_OWNER|DataSetSummaries|DataSetId|describe-data-set-permissions|--data-set-id|update-data-set-permissions
analysis|search-analyses|U|QUICKSIGHT_OWNER|AnalysisSummaryList|AnalysisId|describe-analysis-permissions|--analysis-id|update-analysis-permissions
dashboard|search-dashboards|U|QUICKSIGHT_OWNER|DashboardSummaryList|DashboardId|describe-dashboard-permissions|--dashboard-id|update-dashboard-permissions
folder|search-folders|U|DIRECT_QUICKSIGHT_OWNER|FolderSummaryList|FolderId|describe-folder-permissions|--folder-id|update-folder-permissions
space|search-spaces|L|DIRECT_QUICKSIGHT_OWNER|SpaceSummaries|spaceId|describe-space-permissions|--space-id|update-space-permissions
actionconnector|search-action-connectors|U|DIRECT_QUICKSIGHT_OWNER|ActionConnectorSummaries|ActionConnectorId|describe-action-connector-permissions|--action-connector-id|update-action-connector-permissions
agent|search-agents|U|DIRECT_QUICKSIGHT_OWNER|AgentSummaries|AgentId|describe-agent-permissions|--agent-id|update-agent-permissions
topic|search-topics|U|DIRECT_QUICKSIGHT_OWNER|TopicSummaryList|TopicId|describe-topic-permissions|--topic-id|update-topic-permissions
flow|search-flows|U|DIRECT_QUICKSIGHT_OWNER|FlowSummaryList|FlowId|get-flow-permissions|--flow-id|update-flow-permissions
knowledgebase|search-knowledge-bases|L|DIRECT_QUICKSIGHT_OWNER|KnowledgeBaseSummaries|KnowledgeBaseId|describe-knowledge-base-permissions|--knowledge-base-id|update-knowledge-base-permissions
app|search-apps|U|DIRECT_QUICKSIGHT_OWNER|AppSummaryList|AppId|describe-app-permissions|--app-id|update-app-permissions
topicv2|search-topics-v2|U|DIRECT_QUICKSIGHT_OWNER|TopicSummaryList|TopicId|describe-topic-permissions-v2|--topic-id|update-topic-permissions-v2
'

ids_owned() { # $1=user; uses the current TYPES line in globals
  local P; P=$(arn "$1")
  if [ "$style" = L ]; then f="name=$fname,operator=STRING_EQUALS,value=$P"      # spaces, knowledge bases
  else f="Name=$fname,Operator=StringEquals,Value=$P"; fi
  aws quicksight $scmd $A --filters "$f" --query "$lkey[].$ikey" --output text 2>&1
}

mode=${1:?mode}; OLDU=${2:?user}; NEWU=${3:-}
ALL=0; case "$mode" in listall) ALL=1; mode=list;; grantall) ALL=1; mode=grant;; esac
[ "$mode" = grant ] && [ -z "$NEWU" ] && { echo "grant needs <old> <new>"; exit 2; }

actions_of() { # $1=describe cmd $2=id flag $3=id $4=principal arn -> sorted JSON list of that principal's actions
  aws quicksight $1 $A $2 "$3" --output json 2>/dev/null | \
    python3 -c 'import json,sys; o=sys.argv[1]; d=json.load(sys.stdin); print(json.dumps(sorted(set(next((p["Actions"] for p in d.get("Permissions",[]) if p["Principal"]==o),[])))))' "$4"
}
count() { python3 -c 'import json,sys; print(len(json.load(sys.stdin)))'; }

# 1. groups first, so group-based shares keep working
[ "$mode" = grant ] && {
  for g in $(aws quicksight list-user-groups $A --namespace $NS --user-name "$OLDU" --query 'GroupList[].GroupName' --output text); do
    echo "group $g -> $(aws quicksight create-group-membership $A --namespace $NS --group-name "$g" --member-name "$NEWU" --query GroupMember.MemberName --output text 2>&1 | tail -1)"
  done
}

# 2. every asset type
echo "$TYPES" | while IFS='|' read -r t scmd style fname lkey ikey dcmd iflag ucmd; do
  [ -z "$t" ] && continue
  [ $ALL = 1 ] && fname=DIRECT_QUICKSIGHT_VIEWER_OR_OWNER
  ids=$(ids_owned "$OLDU")
  printf '%-16s %s\n' "$t" "$(echo ${ids:-(none)})"
  if [ "$mode" = list ]; then
    [ $ALL = 1 ] && for id in $ids; do
      case "$id" in *rror*|*xception*) continue;; esac
      acts=$(actions_of $dcmd $iflag "$id" "$(arn "$OLDU")")
      echo "   $id: $(echo "$acts" | python3 -c 'import json,sys; a=json.load(sys.stdin); print(len(a), "actions", a)')"
    done
    continue
  fi
  for id in $ids; do
    case "$id" in *rror*|*xception*) continue;; esac
    acts=$(actions_of $dcmd $iflag "$id" "$(arn "$OLDU")")
    if [ "$acts" = "[]" ]; then echo "   $id: old user has no direct actions, skipped"; continue; fi
    have=$(actions_of $dcmd $iflag "$id" "$(arn "$NEWU")")
    if python3 -c 'import json,sys; sys.exit(0 if set(json.loads(sys.argv[1]))<=set(json.loads(sys.argv[2])) else 1)' "$acts" "$have"; then
      echo "   $id: new user already has these $(echo "$acts" | count) actions, skipped"; continue; fi
    st=$(aws quicksight $ucmd $A $iflag "$id" --grant-permissions "[{\"Principal\":\"$(arn "$NEWU")\",\"Actions\":$acts}]" --query Status --output text 2>&1 | tail -1)
    echo "   $id: grant $(echo "$acts" | count) actions -> $st"
  done
done

# 3. shortcut: search-* missed some assets in the live run (an API-made action connector,
# the personal space). Find them with list-* calls and pass them as EXTRA="type:id ...".
[ "$mode" = grant ] && for pair in ${EXTRA:-}; do
  t=${pair%%:*}; id=${pair#*:}
  line=$(echo "$TYPES" | awk -F'|' -v t="$t" '$1==t'); IFS='|' read -r _ _ _ _ _ _ dcmd iflag ucmd <<< "$line"
  acts=$(actions_of $dcmd $iflag "$id" "$(arn "$OLDU")")
  [ "$acts" = "[]" ] && { echo "extra $t $id: old user has no direct actions"; continue; }
  st=$(aws quicksight $ucmd $A $iflag "$id" --grant-permissions "[{\"Principal\":\"$(arn "$NEWU")\",\"Actions\":$acts}]" --query Status --output text 2>&1 | tail -1)
  echo "extra $t $id: grant $(echo "$acts" | count) actions -> $st"
done

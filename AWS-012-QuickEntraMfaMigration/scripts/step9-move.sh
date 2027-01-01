#!/bin/bash
# OLDER, superseded by move-all.sh. Kept because C4 (test3 -> fed3) ran with it.
# Copies group memberships, then grants FIXED owner action lists (actions.sh) on the
# data sources, datasets, analyses and dashboards the old user owns. 4 BI types only;
# viewer and co-owner shares are not handled. Does NOT delete the old user.
#   ./step9-move.sh <old-user> <new-user>
set -u
OLDU=$1; NEWU=$2
ACCT=${ACCT:?set ACCT to your AWS account ID, e.g. 111122223333}
R=${AWS_REGION:-us-east-1}; NS=${NS:-default}
A="--region $R --aws-account-id $ACCT"
. "$(dirname "$0")/actions.sh"
OLD="arn:aws:quicksight:$R:$ACCT:user/$NS/$OLDU"
NEW="arn:aws:quicksight:$R:$ACCT:user/$NS/$NEWU"
F="Operator=StringEquals,Name=QUICKSIGHT_OWNER,Value=$OLD"
grant() { echo "[{\"Principal\":\"$NEW\",\"Actions\":$1}]"; }

for g in $(aws quicksight list-user-groups $A --namespace $NS --user-name "$OLDU" --query 'GroupList[].GroupName' --output text); do
  echo "group $g"; aws quicksight create-group-membership $A --namespace $NS --group-name "$g" --member-name "$NEWU" --query GroupMember.MemberName
done
for id in $(aws quicksight search-data-sources $A --filters Operator=StringEquals,Name=DIRECT_QUICKSIGHT_OWNER,Value=$OLD --query 'DataSourceSummaries[].DataSourceId' --output text); do
  echo "datasource $id"; aws quicksight update-data-source-permissions $A --data-source-id "$id" --grant-permissions "$(grant "$DS_ACTIONS")" --query Status
done
for id in $(aws quicksight search-data-sets $A --filters $F --query 'DataSetSummaries[].DataSetId' --output text); do
  echo "dataset $id"; aws quicksight update-data-set-permissions $A --data-set-id "$id" --grant-permissions "$(grant "$SET_ACTIONS")" --query Status
done
for id in $(aws quicksight search-analyses $A --filters $F --query 'AnalysisSummaryList[].AnalysisId' --output text); do
  echo "analysis $id"; aws quicksight update-analysis-permissions $A --analysis-id "$id" --grant-permissions "$(grant "$AN_ACTIONS")" --query Status
done
for id in $(aws quicksight search-dashboards $A --filters $F --query 'DashboardSummaryList[].DashboardId' --output text); do
  echo "dashboard $id"; aws quicksight update-dashboard-permissions $A --dashboard-id "$id" --grant-permissions "$(grant "$DB_ACTIONS")" --query Status
done

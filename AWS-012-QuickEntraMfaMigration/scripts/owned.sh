#!/bin/bash
# List the dashboards, analyses, datasets and data sources a Quick user owns.
#   ./owned.sh <username>
ACCT=${ACCT:?set ACCT to your AWS account ID, e.g. 111122223333}
R=${AWS_REGION:-us-east-1}; NS=${NS:-default}
A="--region $R --aws-account-id $ACCT"
P="arn:aws:quicksight:$R:$ACCT:user/$NS/${1:?user}"
F="Operator=StringEquals,Name=QUICKSIGHT_OWNER,Value=$P"
echo "owner=$1"
echo -n " dashboards: "; aws quicksight search-dashboards  $A --filters $F --query 'DashboardSummaryList[].DashboardId' --output text
echo -n " analyses:   "; aws quicksight search-analyses   $A --filters $F --query 'AnalysisSummaryList[].AnalysisId' --output text
echo -n " datasets:   "; aws quicksight search-data-sets  $A --filters $F --query 'DataSetSummaries[].DataSetId' --output text
# search-data-sources rejects QUICKSIGHT_OWNER; it needs DIRECT_QUICKSIGHT_OWNER
echo -n " datasources:"; aws quicksight search-data-sources $A --filters Operator=StringEquals,Name=DIRECT_QUICKSIGHT_OWNER,Value=$P --query 'DataSourceSummaries[].DataSourceId' --output text

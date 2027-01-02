#!/bin/bash
# space-mig.sh: copy a user's Amazon Quick Spaces to a new user.
# For each Space the old user owns, make "<name>-mig" (id "<id>-mig"), add the
# same items (dashboards, datasets, topics, knowledge bases, action connectors),
# make the new user its owner, give the new user the old user's access on each
# item, then compare old vs new and print a report. Never deletes anything.
#
# Usage:
#   OLD_USER_ARN=arn:... NEW_USER_ARN=arn:... [SPACE_ID=sp-1] ./space-mig.sh          # dry run
#   OLD_USER_ARN=arn:... NEW_USER_ARN=arn:... [SPACE_ID=sp-1] ./space-mig.sh --apply  # write
# Optional env: ACCT, R or AWS_REGION (region), SUFFIX (default -mig), TAGS ("Key=k,Value=v"),
#   GRANT_ITEMS=0 (do not touch item permissions, report only).
# Default SPACE_ID: every Space where the old user is a direct owner, plus the
# old user's personal "My Space" when the API lists it.
#
# Limits (see AWS-012 SCRIPTS.md):
# - Files uploaded into a Space (documents) have no API: no list, get or put.
#   They are counted (consumedSourceDocCount) and reported, not copied.
# - Personal "My Space" allows no permission change and is deleted with the user;
#   its items can only be copied this way while the old user still exists.
set -u
APPLY=0; [ "${1:-}" = "--apply" ] && APPLY=1
ACCT=${ACCT:-111122223333}; R=${R:-${AWS_REGION:-us-east-1}}; SUFFIX=${SUFFIX:--mig}
GRANT_ITEMS=${GRANT_ITEMS:-1}; TAGS=${TAGS:-}
: "${OLD_USER_ARN:?set OLD_USER_ARN}"; : "${NEW_USER_ARN:?set NEW_USER_ARN}"
A="--region $R --aws-account-id $ACCT"
# Owner action set of a Space made in the console (14 actions, seen live).
OWNER_ACTIONS='["quicksight:DescribeSpace","quicksight:UpdateSpace","quicksight:DeleteSpace","quicksight:DescribeSpacePermissions","quicksight:UpdateSpacePermissions","quicksight:CreateDocument","quicksight:DeleteDocument","quicksight:GetDocument","quicksight:ListDocument","quicksight:CreateSpaceFolder","quicksight:DeleteSpaceFolder","quicksight:UpdateSpaceFolder","quicksight:ListSpaceFolderMembers","quicksight:MoveSpaceFolderMember"]'
q() { aws quicksight "$@" $A --output json; }
run() { # print, and run only with --apply
  echo "  + aws quicksight $*"
  [ $APPLY = 1 ] || return 0
  aws quicksight "$@" $A --output json >/dev/null 2>"$ERRF" && echo "    ok" || { echo "    FAILED: $(tail -1 "$ERRF")"; return 1; }
}
ERRF=$(mktemp)
js() { python3 -c "import json,sys; d=json.load(sys.stdin); $1"; }
actions_of() { # $1=json perms $2=principal -> sorted JSON list
  python3 -c 'import json,sys; d=json.loads(sys.argv[1]); p=sys.argv[2]; print(json.dumps(sorted({a for x in d.get("Permissions",[]) if x["Principal"]==p for a in x["Actions"]})))' "$1" "$2"
}
# Item type -> describe-perm cmd | update-perm cmd | id flag
item_cmds() {
  case $1 in
    DASHBOARD) echo "describe-dashboard-permissions update-dashboard-permissions --dashboard-id";;
    DATA_SET) echo "describe-data-set-permissions update-data-set-permissions --data-set-id";;
    TOPIC) echo "describe-topic-permissions update-topic-permissions --topic-id";;
    KNOWLEDGE_BASE) echo "describe-knowledge-base-permissions update-knowledge-base-permissions --knowledge-base-id";;
    ACTION_CONNECTOR) echo "describe-action-connector-permissions update-action-connector-permissions --action-connector-id";;
  esac
}

echo "space-mig $( [ $APPLY = 1 ] && echo APPLY || echo DRY-RUN )  account=$ACCT region=$R"
echo "old=$OLD_USER_ARN"; echo "new=$NEW_USER_ARN"

# 1. Which spaces
if [ -n "${SPACE_ID:-}" ]; then SPACES=$SPACE_ID
else
  SPACES=$(aws quicksight search-spaces $A --filters "name=DIRECT_QUICKSIGHT_OWNER,operator=STRING_EQUALS,value=$OLD_USER_ARN" \
    --query 'SpaceSummaries[].spaceId' --output text 2>/dev/null)
  # search-spaces misses personal spaces: walk list-spaces for personal-* ones the old user holds
  for p in $(aws quicksight list-spaces $A --query 'SpaceSummaries[?starts_with(spaceId,`personal-`)].spaceId' --output text 2>/dev/null); do
    perms=$(q describe-space-permissions --space-id "$p" 2>/dev/null) || continue
    [ "$(actions_of "$perms" "$OLD_USER_ARN")" != "[]" ] && SPACES="$SPACES $p"
  done
fi
SPACES=$(echo $SPACES | tr ' ' '\n' | grep -v -- "$SUFFIX\$" | sort -u)
[ -z "$SPACES" ] && { echo "no spaces found for old user"; exit 0; }

REPORT=""
for S in $SPACES; do
  echo; echo "== space $S"
  # 2. Inventory
  d=$(q describe-space --space-id "$S" 2>"$ERRF") || { echo "  cannot read: $(tail -1 "$ERRF")"; REPORT+="$S|unreadable|-|-|-|-\n"; continue; }
  name=$(echo "$d" | js 'print(d["Space"]["name"])')
  docs=$(echo "$d" | js 'print(d["Space"].get("consumedSourceDocCount") or 0)')
  res=$(q list-space-resources --space-id "$S" | js 'print(json.dumps(sorted([[r["ResourceType"],r["ResourceDetails"]["resourceArn"]] for r in d["SpaceResources"]])))')
  n_old=$(echo "$res" | js 'print(len(d))')
  echo "  name='$name' items=$n_old uploaded_files=$docs"
  echo "$res" | js 'print("\n".join("    %-16s %s"%(t,a) for t,a in d))'

  # 3. Create <name>-mig
  NS_ID="${S}${SUFFIX}"; NS_NAME="${name}${SUFFIX}"
  if q describe-space --space-id "$NS_ID" >/dev/null 2>&1; then echo "  $NS_ID exists, reuse"
  else run create-space --space-id "$NS_ID" --name "$NS_NAME" --description "Copy of $S for $NEW_USER_ARN"; fi
  if [ -n "$TAGS" ]; then # tag-resource takes no --aws-account-id
    echo "  + aws quicksight tag-resource --resource-arn arn:aws:quicksight:$R:$ACCT:space/$NS_ID --tags $TAGS"
    [ $APPLY = 1 ] && { aws quicksight tag-resource --region "$R" --resource-arn "arn:aws:quicksight:$R:$ACCT:space/$NS_ID" --tags $TAGS >/dev/null 2>"$ERRF" && echo "    ok" || echo "    FAILED: $(tail -1 "$ERRF")"; }
  fi

  # 4. Add items, 10 per call
  add=$(echo "$res" | js 'print(json.dumps([{"ResourceType":t,"ResourceDetails":{"resourceArn":a}} for t,a in d]))')
  for i in $(seq 0 10 $((n_old-1))); do
    chunk=$(echo "$add" | python3 -c "import json,sys; print(json.dumps(json.load(sys.stdin)[$i:$i+10]))")
    [ "$chunk" = "[]" ] || run update-space-resources --space-id "$NS_ID" --add-resources "$chunk"
  done

  # 5. New user owns the new space
  run update-space-permissions --space-id "$NS_ID" --grant-permissions "[{\"Principal\":\"$NEW_USER_ARN\",\"Actions\":$OWNER_ACTIONS}]"

  # 6. New user gets the old user's access on each item (so items open, not just list)
  noacc=0
  while read -r t arn; do
    [ -z "$t" ] && continue
    read -r dcmd ucmd flag <<< "$(item_cmds "$t")"; id=${arn##*/}
    p=$(q $dcmd $flag "$id" 2>/dev/null) || { echo "  $t $id: cannot read permissions"; noacc=$((noacc+1)); continue; }
    old_a=$(actions_of "$p" "$OLD_USER_ARN"); new_a=$(actions_of "$p" "$NEW_USER_ARN")
    if python3 -c 'import json,sys; sys.exit(0 if set(json.loads(sys.argv[1]))<=set(json.loads(sys.argv[2])) and json.loads(sys.argv[2]) else 1)' "$old_a" "$new_a"; then
      echo "  $t $id: new user already has access"; continue; fi
    if [ "$old_a" = "[]" ]; then echo "  $t $id: old user has no direct access (group or shared?); new user has none"; noacc=$((noacc+1)); continue; fi
    if [ "$GRANT_ITEMS" = 1 ]; then run $ucmd $flag "$id" --grant-permissions "[{\"Principal\":\"$NEW_USER_ARN\",\"Actions\":$old_a}]" || noacc=$((noacc+1))
    else echo "  $t $id: new user has no access (GRANT_ITEMS=0)"; noacc=$((noacc+1)); fi
  done < <(echo "$res" | js 'print("\n".join(t+" "+a for t,a in d))')

  # 7. Compare
  if [ $APPLY = 1 ]; then
    new_res=$(q list-space-resources --space-id "$NS_ID" | js 'print(json.dumps(sorted([[r["ResourceType"],r["ResourceDetails"]["resourceArn"]] for r in d["SpaceResources"]])))')
    n_new=$(echo "$new_res" | js 'print(len(d))')
    same=$([ "$res" = "$new_res" ] && echo yes || echo NO)
    owner=$(actions_of "$(q describe-space-permissions --space-id "$NS_ID")" "$NEW_USER_ARN" | js 'print(len(d))')
  else n_new="(dry)"; same="(dry)"; owner="(dry)"; fi
  REPORT+="$S|$NS_ID|$n_old|$n_new|$same|$owner|$noacc|$docs\n"
done

echo; echo "== report"
printf '%-28s %-32s %5s %5s %5s %6s %8s %6s\n' old_space new_space items new same owner no_acc files
printf "$REPORT" | while IFS='|' read -r a b c d e f g h; do printf '%-28.28s %-32.32s %5s %5s %5s %6s %8s %6s\n' "$a" "$b" "$c" "$d" "$e" "$f" "$g" "$h"; done
echo "owner = new user's action count on the new space; no_acc = items the new user still cannot open;"
echo "files = files uploaded into the old space: NOT copied (no API). Download them in the console and upload into the -mig space."
rm -f "$ERRF"

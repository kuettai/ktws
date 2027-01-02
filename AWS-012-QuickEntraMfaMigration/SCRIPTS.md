# How the scripts work

Four small Bash scripts in [scripts/](scripts/) do the asset move. They call the AWS CLI
(`aws quicksight ...`) and a few lines of Python to compare permission lists. None of them signs
anyone in or touches Entra.

| Script | Job | Writes? |
|---|---|---|
| [move-all.sh](scripts/move-all.sh) | inventory of one user, and the grant to the new user, 13 asset types | grants only, never deletes |
| [compare.sh](scripts/compare.sh) | old vs new action sets, per asset | no |
| [owned.sh](scripts/owned.sh) | quick owner list for the 4 BI types | no |
| [step9-move.sh](scripts/step9-move.sh) + [actions.sh](scripts/actions.sh) | the first, older mover: 4 BI types, fixed owner lists | grants only |
| [space-mig.sh](scripts/space-mig.sh) | copy each Space of the old user, My Space included, to a new `<name>-mig` Space the new user owns | with `--apply` only; never deletes |

Set these first. The account ID is never written in the scripts:

```bash
export ACCT=111122223333          # your account
export AWS_REGION=us-east-1       # your Quick Region
export NS=default                 # Quick namespace
```

## Run order

![Run order for one user: 1 inventory with move-all.sh listall old, 2 grant with move-all.sh grantall old new, 3 compare.sh old new, 4 aws quicksight delete-user, 5 compare.sh again, 6 the new user opens each asset in the console. Stop before step 4 if compare shows any asset with old <= new false](img/script-flow.svg)

*One user at a time. Nothing is deleted until step 4, and step 4 is a separate command you run yourself.*

```bash
OLD=test2; NEW="QuickFed/fed1@contoso.onmicrosoft.com"

./move-all.sh listall "$OLD"                  # 1 inventory, every role
# also run list-action-connectors, list-spaces, list-topics-v2 ... for what search misses
EXTRA="actionconnector:conn-test2 space:personal-<id>" \
  ./move-all.sh grantall "$OLD" "$NEW"        # 2 groups, then exact action sets
./compare.sh "$OLD" "$NEW" assets.txt         # 3 every line old<=new=True ?
aws quicksight delete-user --region $AWS_REGION --aws-account-id $ACCT \
  --namespace $NS --user-name "$OLD"          # 4 only when 3 is clean
./compare.sh "$OLD" "$NEW" assets.txt         # 5 still True after delete
```

Step 6 is by hand: the new user opens dashboards, analyses, spaces, Customize > Connectors,
Customize > Agents, topics and flows.

## move-all.sh

### Modes

| Mode | Search filter | What it does |
|---|---|---|
| `list <user>` | `DIRECT_QUICKSIGHT_OWNER` (or `QUICKSIGHT_OWNER`) | ids the user owns, per type |
| `listall <user>` | `DIRECT_QUICKSIGHT_VIEWER_OR_OWNER` | ids where the user is owner, co-owner or viewer, with the user's action count and list on each |
| `grant <old> <new>` | owner filter | copy groups, then copy actions on owned assets |
| `grantall <old> <new>` | any-role filter | copy groups, then copy actions on every asset the old user can reach directly |

The live test used `listall` and `grantall`, so co-owner and viewer shares moved too.

### How it keeps the role

For each asset it reads the permission list (`describe-*-permissions`), takes the old user's
**exact** action set, and grants that same set to the new user with `update-*-permissions
--grant-permissions`. So an owner stays owner, a co-owner stays co-owner and a viewer stays viewer.
It never builds an action list itself. That matters because Quick only accepts whole, known sets
(for example the 11-action topic owner set) and rejects anything else.

- **Skip rule.** If the new user already holds every action of the old user on that asset (a superset), the asset is skipped. In the test `set-test1` was skipped: fed1 already owned it.
- **No direct actions.** If the old user reaches an asset only through a group, the asset is skipped. Those shares carry over through the group copy.
- **Groups first.** It reads `list-user-groups` for the old user and runs `create-group-membership` for the new user, before any asset. IAM federation does not sync Entra groups into Quick.
- **Never deletes.** No `delete-*` call is in the script.
- **`EXTRA`.** `type:id` pairs for assets search did not return. They get the same copy as above.

### The TYPES table

One line per asset type drives the loop: search command, filter style, list key, id key, and the
permission read and write commands.

| Type | Search | Read permissions | Write permissions |
|---|---|---|---|
| datasource | `search-data-sources` | `describe-data-source-permissions` | `update-data-source-permissions` |
| dataset | `search-data-sets` | `describe-data-set-permissions` | `update-data-set-permissions` |
| analysis | `search-analyses` | `describe-analysis-permissions` | `update-analysis-permissions` |
| dashboard | `search-dashboards` | `describe-dashboard-permissions` | `update-dashboard-permissions` |
| folder | `search-folders` | `describe-folder-permissions` | `update-folder-permissions` |
| space | `search-spaces` | `describe-space-permissions` | `update-space-permissions` |
| actionconnector | `search-action-connectors` | `describe-action-connector-permissions` | `update-action-connector-permissions` |
| agent | `search-agents` | `describe-agent-permissions` | `update-agent-permissions` |
| topic (v1) | `search-topics` | `describe-topic-permissions` | `update-topic-permissions` |
| topicv2 | `search-topics-v2` | `describe-topic-permissions-v2` | `update-topic-permissions-v2` |
| flow | `search-flows` | `get-flow-permissions` | `update-flow-permissions` |
| knowledgebase | `search-knowledge-bases` | `describe-knowledge-base-permissions` | `update-knowledge-base-permissions` |
| app | `search-apps` | `describe-app-permissions` | `update-app-permissions` |

Two filter styles exist. Most search APIs take `Name=...,Operator=StringEquals,Value=<user ARN>`.
`search-spaces` and `search-knowledge-bases` want lower-case keys:
`name=...,operator=STRING_EQUALS,value=<user ARN>`. `search-data-sources` rejects
`QUICKSIGHT_OWNER` and needs `DIRECT_QUICKSIGHT_OWNER`.

Action set sizes seen for owners: data source 6, dataset 10, analysis 7, dashboard 8, space 14 (5 on
an API-made space), connector 6, agent 5, topic v1 11, topic v2 6, flow 13. Viewers: dashboard 3,
dataset 5, space 4.

## compare.sh

`compare.sh <old> <new> <assets-file>` reads `type id` lines (example:
[assets.example.txt](scripts/assets.example.txt)) and prints one line per asset:

```text
space           sp-fed3v                             old= 4 new= 4 old<=new=True others=['QuickFed/fed3@contoso.onmicrosoft.com']
```

- `old` and `new`: how many direct actions each user holds.
- `old<=new`: the new user holds every action the old one had. Every line must be `True` before `delete-user`.
- `others`: every other principal on the asset, so you see co-owners and groups.

After `delete-user`, `old` usually still shows a count: the deleted user's ARN stays on the list.

## owned.sh

`owned.sh <user>` prints the dashboards, analyses, datasets and data sources a user owns. It is the
quick pre-check and post-check for the 4 BI types.

## step9-move.sh (older)

The first mover, used for C4 (test3 to fed3). It copies groups, then grants **fixed** owner action
lists from `actions.sh` on owned data sources, datasets, analyses and dashboards. It does not handle
co-owner or viewer shares, or any other asset type. `move-all.sh` replaces it; it stays here
because C4's result came from it.

## space-mig.sh

`move-all.sh` moves a Space by granting the new user on it. That fails for a personal "My Space":
Quick refuses any permission change on it, and deletes it with the user. `space-mig.sh` takes the
other road. It reads the Space and builds a copy, `<name>-mig`, that the new user owns.

```bash
export ACCT=111122223333 AWS_REGION=us-east-1
export OLD_USER_ARN=arn:aws:quicksight:us-east-1:111122223333:user/default/oldu
export NEW_USER_ARN=arn:aws:quicksight:us-east-1:111122223333:user/default/newu

./space-mig.sh                          # dry run: inventory and the commands it would run
./space-mig.sh --apply                  # write
SPACE_ID=sp-sales ./space-mig.sh --apply   # one Space only
```

Optional: `SUFFIX` (default `-mig`), `TAGS="Key=Project,Value=x"` to tag the new Space,
`GRANT_ITEMS=0` to leave item permissions alone and only report.

### Steps

| # | Step | API |
|---|---|---|
| 1 | Find the Spaces: owned by the old user, plus `personal-*` Spaces that list the old user | `search-spaces` (`DIRECT_QUICKSIGHT_OWNER`), `list-spaces`, `describe-space-permissions` |
| 2 | Inventory: name, items, number of uploaded files | `describe-space`, `list-space-resources` |
| 3 | Make `<id>-mig` named `<name>-mig`; reuse it if it exists | `create-space`, `tag-resource` |
| 4 | Add the same items, 10 per call | `update-space-resources --add-resources` |
| 5 | New user becomes owner (14-action console owner set) | `update-space-permissions` |
| 6 | New user gets the old user's exact action set on each item, so items open and not only list | `update-*-permissions` per item type |
| 7 | Compare old and new item lists, count the new user's actions, print a report | `list-space-resources`, `describe-space-permissions` |

The report has one line per Space:

```text
old_space                    new_space                        items   new  same  owner   no_acc  files
sp-oldu                      sp-oldu-mig                          4     4   yes     14        0      0
```

`same` is yes when both item lists match. `no_acc` counts items the new user still cannot open.
`files` counts files uploaded into the old Space.

### What the API can and cannot copy

| Item | Copied? | Why |
|---|---|---|
| Dashboard, dataset, topic, knowledge base, action connector | yes, by reference | `update-space-resources` takes these 5 types by ARN. The item is shared, not duplicated |
| Files uploaded into a Space | **no** | no API lists, reads or writes Space documents. The script counts them (`consumedSourceDocCount`). Download them in the console and upload into the `-mig` Space |
| Files the user wants to keep as API-movable | yes, as a knowledge base | put them in S3 behind an S3 knowledge base, then add the knowledge base to the Space |
| Space folders | no | no API for Space folders |
| Personal My Space | items: expected yes, files no, while the old user exists | an admin read any Space it was not on with `describe-space` and `list-space-resources`, and on 1 January `describe-space-permissions` read a user's My Space. **Not re-tested on 2 January:** a user gets a My Space only after a full console sign-in, and embedded sessions did not make one. My Space is deleted with the user |

An admin does not need to be on the Space. `create-space` has no owner field: a new Space has no
principals until step 5, and `createdBy` shows the admin. A knowledge base's `PrimaryOwnerArn`
stays the old user: `update-knowledge-base` cannot change it. The new user still gets the full
14-action owner set on it.

## Known limits

| Limit | What to do |
|---|---|
| Personal "My Space" cannot be shared: "Permission changes are not allowed on personal spaces" | copy its items with `space-mig.sh` before `delete-user`; files inside must be re-uploaded by hand; it is deleted with the user |
| Files uploaded into any Space have no API | `space-mig.sh` counts them; download and re-upload in the console |
| Flows: all 13 owner actions copied, console still read-only for the new owner | ask the service team; recreate flows the new user must edit |
| Analyses have no viewer role in the API | a viewer share of an analysis is a co-owner share |
| Search missed an API-made action connector and personal spaces | inventory with `list-*` calls too, pass finds in `EXTRA` |
| `delete-user` leaves the old ARN on most assets | harmless; it shows up in permission audits |
| Group-based shares are not copied per asset | they come back through the group copy |
| An API-made HTTP connector with no `ListActionConnectors` in its owner set was not listed in Customize > Connectors | copy the exact set (the script does); check the console list after the move |
| Account ID and Region are variables | set `ACCT` and `AWS_REGION`; never hard-code them |

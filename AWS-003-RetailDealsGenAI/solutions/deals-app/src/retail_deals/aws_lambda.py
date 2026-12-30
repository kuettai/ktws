"""Module 07: the same app behind Amazon API Gateway (HTTP API) and AWS Lambda.

Tested end to end on AWS with infra/scripts/try_api.py e2e.

- API Gateway checks the Amazon Cognito token before Lambda runs (JWT authorizer).
- Who you are comes from the token, never from the request body:
    members  (group "members"):  /home, /checkout, /checkout/confirm, /nearby
    managers (group "managers"): /manager/chat, /rules, /rules/approve, /rules/reject,
             only for the store in their token (custom:store_id); approver = their username.
- Rules and daily use counts live in DynamoDB (DynamoRuleStore). The synthetic data is
  bundled with the function (DEALS_DATA_DIR).
"""
import json
import os

from .rules import RuleStore

MEMBER_ROUTES = {"/home", "/checkout", "/checkout/confirm", "/nearby"}
MANAGER_ROUTES = {"/manager/chat", "/rules", "/rules/approve", "/rules/reject"}


class DynamoRuleStore(RuleStore):
    """RuleStore on two DynamoDB tables. Rules are kept as one JSON string per item, so
    numbers stay int/float (DynamoDB would turn them into Decimal).

    Several Lambda copies can run at once, each with its own copy of the rules. So every
    write first reads the table again, and then writes only the rules it changed: a copy
    never puts back an old version of a rule that another copy approved.

    shortcut: every read scans the rules table, and two writes at the same moment can still
    race; fine for a workshop with a few dozen rules. Upgrade to per-store queries and
    one-item writes with a version condition before real use.
    """

    def __init__(self, rules_table, uses_table):
        self.rules_table, self.uses_table = rules_table, uses_table
        super().__init__([])
        self._refresh()

    def _refresh(self):
        items, kw = [], {}
        while True:
            page = self.rules_table.scan(**kw)
            items += page.get("Items", [])
            if "LastEvaluatedKey" not in page:
                break
            kw["ExclusiveStartKey"] = page["LastEvaluatedKey"]
        self._rules = {i["rule_id"]: json.loads(i["body"]) for i in items}
        self._stored = {rid: json.dumps(r, sort_keys=True) for rid, r in self._rules.items()}

    def all(self, store_id=None, status=None):
        self._refresh()
        return super().all(store_id, status)

    def get(self, rule_id):
        self._refresh()
        return super().get(rule_id)

    def save_draft(self, *a, **kw):
        self._refresh()
        return super().save_draft(*a, **kw)

    def approve(self, *a, **kw):
        self._refresh()
        return super().approve(*a, **kw)

    def reject(self, *a, **kw):
        self._refresh()
        return super().reject(*a, **kw)

    def _persist(self):
        """Write only the rules that differ from what the table held at the last read."""
        changed = [r for rid, r in self._rules.items() if self._stored.get(rid) != json.dumps(r, sort_keys=True)]
        with self.rules_table.batch_writer() as w:
            for r in changed:
                w.put_item(Item={"rule_id": r["rule_id"], "store_id": r["store_id"], "body": json.dumps(r)})
        self._stored.update({r["rule_id"]: json.dumps(r, sort_keys=True) for r in changed})

    def uses_today(self, day):
        from boto3.dynamodb.conditions import Key
        items = self.uses_table.query(KeyConditionExpression=Key("day").eq(day)).get("Items", [])
        return {i["rule_id"]: int(i["uses"]) for i in items}

    def reserve_use(self, rule_id, day):
        """One conditional update, so the cap holds under many carts at once."""
        rule = self.get(rule_id)
        if not rule:
            return False
        try:
            self.uses_table.update_item(
                Key={"day": day, "rule_id": rule_id}, UpdateExpression="ADD uses :one",
                ConditionExpression="attribute_not_exists(uses) OR uses < :cap",
                ExpressionAttributeValues={":one": 1, ":cap": rule["cap"]["per_day"]})
            return True
        except self.uses_table.meta.client.exceptions.ConditionalCheckFailedException:
            return False


_APP = None


def _app():
    global _APP
    if _APP is None:
        import boto3

        from . import data
        from .llm import BedrockModel
        from .server import App
        ddb = boto3.resource("dynamodb")
        world = data.load(os.environ["DEALS_DATA_DIR"], os.environ["DEALS_CONFIG_DIR"])
        store = DynamoRuleStore(ddb.Table(os.environ["RULES_TABLE"]), ddb.Table(os.environ["USES_TABLE"]))
        if not store.all():
            for r in world.seed_rules:
                store._rules[r["rule_id"]] = r
            store._persist()
        _APP = App(world, store, BedrockModel(os.environ.get("DEALS_MODEL_ID")))
    return _APP


def _resp(status, body, ctype="application/json"):
    return {"statusCode": status, "headers": {"Content-Type": ctype, "X-Content-Type-Options": "nosniff"},
            "body": body if isinstance(body, str) else json.dumps(body)}


def authorize(event, path, body):
    """Return the body to pass on, with identity fields set from the token, or raise PermissionError."""
    claims = event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims", {})
    groups = str(claims.get("cognito:groups", "")).strip("[]").replace(",", " ").split()
    body = dict(body)
    if path in MEMBER_ROUTES:
        if "members" not in groups:
            raise PermissionError("members only")
        body["customer_id"] = claims.get("custom:customer_id") or None
        return body
    if path in MANAGER_ROUTES:
        if "managers" not in groups:
            raise PermissionError("managers only")
        store_id = claims.get("custom:store_id")
        if not store_id:
            raise PermissionError("no store in token")
        body["store_id"] = store_id
        body["approver"] = claims.get("cognito:username") or claims.get("username")
        return body
    raise PermissionError("unknown route")


def handler(event, context):
    path = event.get("rawPath", "")
    try:
        body = json.loads(event.get("body") or "{}")
        if not isinstance(body, dict):
            raise ValueError
    except ValueError:
        return _resp(400, {"error": "send a JSON object"})
    try:
        body = authorize(event, path, body)
    except PermissionError as e:
        return _resp(403, {"error": str(e)})
    app = _app()
    if path in ("/rules/approve", "/rules/reject"):
        rule = app.store.get(str(body.get("rule_id")))
        if not rule or rule["store_id"] != body["store_id"]:
            return _resp(404, {"error": "no such rule at your store"})
    status, ctype, data = app.handle("POST", "/api" + path, body)
    return _resp(status, data.decode(), ctype)

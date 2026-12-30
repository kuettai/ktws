"""DynamoRuleStore (Module 07) on in-memory stand-ins for the two DynamoDB tables. No AWS.

The live run of the same code is `infra/scripts/try_api.py e2e` against the deployed stack.
"""
import copy

from retail_deals.aws_lambda import DynamoRuleStore

from helpers import overstock_draft


class ConditionalCheckFailedException(Exception):
    pass


class FakeClient:
    class exceptions:
        ConditionalCheckFailedException = ConditionalCheckFailedException


class FakeTable:
    """Just the calls DynamoRuleStore makes: scan, batch_writer().put_item, query, update_item."""

    def __init__(self, items=None):
        self.items = {}
        for i in items or []:
            self.put_item(Item=i)
        self.meta = type("Meta", (), {"client": FakeClient()})()

    def _key(self, item):
        return (item.get("rule_id") if "day" not in item else (item["day"], item["rule_id"]))

    def put_item(self, Item):
        self.items[self._key(Item)] = copy.deepcopy(Item)

    def batch_writer(self):
        table = self

        class W:
            def __enter__(self):
                return table

            def __exit__(self, *a):
                return False
        return W()

    def scan(self, **kw):
        return {"Items": [copy.deepcopy(i) for i in self.items.values()]}

    def query(self, KeyConditionExpression):
        day = KeyConditionExpression.get_expression()["values"][1]
        return {"Items": [i for i in self.items.values() if i.get("day") == day]}

    def update_item(self, Key, ExpressionAttributeValues, **kw):
        k = (Key["day"], Key["rule_id"])
        cur = self.items.get(k, {**Key})
        if cur.get("uses", 0) >= ExpressionAttributeValues[":cap"]:
            raise ConditionalCheckFailedException()
        cur["uses"] = cur.get("uses", 0) + ExpressionAttributeValues[":one"]
        self.items[k] = cur


def seeded(world):
    rules, uses = FakeTable(), FakeTable()
    s = DynamoRuleStore(rules, uses)
    for r in world.seed_rules:
        s._rules[r["rule_id"]] = copy.deepcopy(r)
    s._persist()
    return s, rules, uses


def test_draft_approve_round_trip(world, scenarios):
    s, rules, _ = seeded(world)
    sku = scenarios["overstock"]["sku"]
    rid, errs = s.save_draft(overstock_draft(sku), world.store_stock("S01"), world.guardrails)
    assert errs == [] and rules.items[rid]["store_id"] == "S01"
    s.approve(rid, "manager-S01", world.store_stock("S01"), world.guardrails)
    fresh = DynamoRuleStore(rules, FakeTable())   # another Lambda copy reads the same table
    assert fresh.get(rid)["status"] == "active" and fresh.get(rid)["approved_by"] == "manager-S01"


def test_stale_copy_does_not_undo_an_approval(world, scenarios):
    """Two Lambda copies: A approves, then B (loaded before) saves a draft. A's approval stays."""
    s_a, rules, uses = seeded(world)
    s_b = DynamoRuleStore(rules, uses)
    sku = scenarios["overstock"]["sku"]
    rid, _ = s_a.save_draft(overstock_draft(sku), world.store_stock("S01"), world.guardrails)
    s_a.approve(rid, "manager-S01", world.store_stock("S01"), world.guardrails)
    rid2, errs = s_b.save_draft(overstock_draft(sku, pct=15), world.store_stock("S01"), world.guardrails)
    assert errs == [] and rid2 != rid
    assert DynamoRuleStore(rules, uses).get(rid)["status"] == "active"


def test_daily_cap_is_a_conditional_update(world):
    s, _, uses = seeded(world)
    cap = s.get("r-S01-001")["cap"]["per_day"]
    taken = sum(s.reserve_use("r-S01-001", "2026-12-28") for _ in range(cap + 5))
    assert taken == cap
    assert s.uses_today("2026-12-28") == {"r-S01-001": cap}
    assert s.reserve_use("no-such-rule", "2026-12-28") is False

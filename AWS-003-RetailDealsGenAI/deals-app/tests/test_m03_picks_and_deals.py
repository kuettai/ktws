"""M03: home page picks (scripted model) and checkout deals (no AI)."""
import json

from retail_deals import engine, picks
from retail_deals.llm import ScriptedModel


# ---------- check_picks: the model's answer is checked by code
def test_check_picks_keeps_only_candidates_in_order():
    text = json.dumps({"picks": [{"sku": "K003", "why": "You buy it"}, {"sku": "K999", "why": "made up"},
                                 {"sku": "K003", "why": "again"}, {"sku": "K001", "why": "ok"}]})
    out, source = picks.check_picks(text, ["K001", "K002", "K003", "K004", "K005", "K006"])
    assert source == "model"
    assert [p["sku"] for p in out] == ["K003", "K001", "K002", "K004", "K005"]


def test_check_picks_cleans_why():
    text = json.dumps({"picks": [{"sku": "K001", "why": "<script>x</script>\n" + "a" * 200}]})
    out, _ = picks.check_picks(text, ["K001"])
    assert "<" not in out[0]["why"] and "\n" not in out[0]["why"] and len(out[0]["why"]) <= picks.WHY_MAX


def test_check_picks_not_json_falls_back():
    out, source = picks.check_picks("Sure! Here are some ideas...", ["K001", "K002"])
    assert source == "fallback" and [p["sku"] for p in out] == ["K001", "K002"]


def test_check_picks_json_inside_text():
    out, source = picks.check_picks('Here: {"picks": [{"sku": "K002", "why": "x"}]} done', ["K001", "K002"])
    assert source == "model" and out[0]["sku"] == "K002"


# ---------- home page
def test_home_page_only_in_stock_items_and_model_order(world, store, today):
    def rank_reversed(messages):
        sent = json.loads(messages[-1]["content"][0]["text"])
        skus = [c["sku"] for c in sent["CANDIDATES"]][::-1]
        return json.dumps({"picks": [{"sku": s, "why": "Fits your usual basket"} for s in skus]})
    model = ScriptedModel([rank_reversed])
    page = picks.home_page(world, store.all("S01"), "S01", f"{today}T08:30", model, "C0001")
    assert page["source"] == "model" and len(page["picks"]) == 5
    for p in page["picks"]:
        assert world.stock["S01"][p["sku"]]["on_hand"] > 0
        assert p["price"] == world.skus[p["sku"]]["price"]  # price from data, never the model
    # what the model was sent: no customer id
    sent = model.calls[0][0][-1]["content"][0]["text"]
    assert "C0001" not in sent and "home_store" not in sent


def test_home_page_new_customer_gets_popular_and_no_model_call(world, store, today):
    model = ScriptedModel([])  # would fail if called
    page = picks.home_page(world, store.all("S01"), "S01", f"{today}T08:30", model, None)
    assert page["source"] == "popular" and page["segment"] == "new" and len(page["picks"]) == 5
    assert model.calls == []


def test_home_page_model_error_still_works(world, store, today):
    class Down:
        def converse(self, *a, **k):
            raise RuntimeError("throttled")
    page = picks.home_page(world, store.all("S01"), "S01", f"{today}T08:30", Down(), "C0001")
    assert page["source"] == "fallback" and len(page["picks"]) == 5


def test_home_page_teaser_shown_morning_hidden_after_11(world, store, today):
    model = ScriptedModel(["{}", "{}"])
    morning = picks.home_page(world, store.all("S01"), "S01", f"{today}T09:00", model, "C0001")
    later = picks.home_page(world, store.all("S01"), "S01", f"{today}T12:00", model, "C0001")
    assert [t["rule_id"] for t in morning["teasers"]] == ["r-S01-001"]
    assert later["teasers"] == []


# ---------- checkout deals
def _ctx(world, store, sid="S01"):
    return store.all(sid), world.store_stock(sid), world.guardrails


def test_combo_unlocks_with_two_coffees(world, store, today):
    rules, stock, g = _ctx(world, store)
    now = f"{today}T09:30"
    assert engine.evaluate("S01", {"K001": 1}, now, rules, stock, g) == []
    two = engine.evaluate("S01", {"K001": 2}, now, rules, stock, g)
    assert [(d["rule_id"], d["status"]) for d in two] == [("r-S01-001", "unlocked")]
    applied = engine.evaluate("S01", {"K001": 1, "K002": 1, "K007": 1}, now, rules, stock, g)
    assert applied[0]["status"] == "applied" and applied[0]["deal_price"] < applied[0]["unit_price"]


def test_same_cart_same_deal_100_times(world, store, today):
    rules, stock, g = _ctx(world, store)
    runs = {json.dumps(engine.evaluate("S01", {"K001": 2, "K007": 1}, f"{today}T09:30", rules, stock, g))
            for _ in range(100)}
    assert len(runs) == 1


def test_deal_gone_after_time_or_cap(world, store, today):
    rules, stock, g = _ctx(world, store)
    assert engine.evaluate("S01", {"K001": 2}, f"{today}T11:00", rules, stock, g) == []
    assert engine.evaluate("S01", {"K001": 2}, f"{today}T09:00", rules, stock, g, usage={"r-S01-001": 40}) == []


def test_draft_rule_never_gives_a_deal(world, store, today):
    rules, stock, g = _ctx(world, store)
    draft = {**rules[0], "rule_id": "r-S01-900", "status": "draft", "then": {**rules[0]["then"], "value": 30}}
    deals = engine.evaluate("S01", {"K001": 2, "K007": 1}, f"{today}T09:00", rules + [draft], stock, g)
    assert [d["rule_id"] for d in deals] == ["r-S01-001"]


def test_other_store_rule_not_served(world, store, today):
    rules, stock, g = _ctx(world, store)
    assert engine.evaluate("S02", {"K001": 2}, f"{today}T09:00", rules, world.store_stock("S02"), g) == []


def test_time_steps_price_changes_through_the_day(world, today, scenarios):
    sku = scenarios["near_expiry"]["sku"]
    stock, g = world.store_stock("S02"), world.guardrails
    rule = {"rule_id": "r-S02-001", "store_id": "S02", "status": "active", "kind": "clearance",
            "when": {}, "then": {"type": "time_steps", "sku": sku,
                                 "steps": [{"from": "00:00", "value": 10}, {"from": "15:00", "value": 20},
                                           {"from": "18:00", "value": 30}]},
            "cap": {"per_day": 24}, "label": "Ends today", "reason": "x", "approved_by": "manager-S02"}
    pct = [engine.evaluate("S02", {sku: 1}, f"{today}T{t}", [rule], stock, g)[0]["discount_pct"]
           for t in ("14:59", "15:00", "18:30")]
    assert pct == [10, 20, 30]
    assert engine.evaluate("S02", {"K001": 1}, f"{today}T15:00", [rule], stock, g) == []  # own item only

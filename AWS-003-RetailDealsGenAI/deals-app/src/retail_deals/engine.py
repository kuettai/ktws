"""Module 03: checkout deals. Pure code: same inputs, same output. No clock, no I/O, no AI.

The model never decides a price. It may suggest which items to show (picks.py) and draft a
rule (manager_agent.py), but only this engine, with an approved rule, gives a discount.

Order is fixed: rules are checked in rule_id order. When two rules discount the same item,
the bigger discount wins; a tie goes to the smaller rule_id. Deals come back sorted by sku.
"""
from .validator import validate_rule


def pct_now(then, hhmm):
    """The discount % at store-local time hhmm ("HH:MM"), or None before the first step."""
    if then["type"] == "percent_off":
        return then["value"]
    pct = None
    for step in then["steps"]:  # validated: rising "from"
        if step["from"] <= hhmm:
            pct = step["value"]
    return pct


def live_pct(rule, store_id, now, stock, guardrails, used_today=0):
    """Discount % if the rule is live at `now` ("YYYY-MM-DDTHH:MM", store-local), else None.
    Live = this store, active, passes the validator, inside its time window and valid_to,
    stock condition met, daily cap not reached. The cart is not checked here."""
    if rule.get("store_id") != store_id or rule.get("status") != "active":
        return None
    if validate_rule(rule, stock, guardrails):
        return None
    hhmm = now[11:16]
    when = rule["when"]
    if rule.get("valid_to") and not now < rule["valid_to"]:
        return None
    if "time_before" in when and not hhmm < when["time_before"]:
        return None
    if "time_after" in when and not hhmm >= when["time_after"]:
        return None
    sg = when.get("stock_gt")
    if sg and not stock.get(sg["sku"], {}).get("on_hand", 0) > sg["value"]:
        return None
    if stock.get(rule["then"]["sku"], {}).get("on_hand", 0) <= 0:
        return None
    if used_today >= rule["cap"]["per_day"]:
        return None
    return pct_now(rule["then"], hhmm)


def cart_ok(conds, cart, stock):
    for c in conds:
        if "sku" in c:
            have = cart.get(c["sku"], 0)
        else:
            have = sum(q for s, q in cart.items() if stock.get(s, {}).get("category") == c["category"])
        if have < c.get("min_qty", 1):
            return False
    return True


def evaluate(store_id, cart, now, rules, stock, guardrails, usage=None):
    """Deals for one cart.

    cart:  {sku: qty}
    now:   "YYYY-MM-DDTHH:MM" store-local
    usage: {rule_id: uses today}
    Each deal has status "applied" (the item is in the cart: one unit is discounted) or
    "unlocked" (conditions met, item not in the cart yet: the app says "add it").
    """
    usage = usage or {}
    best = {}
    for rule in sorted(rules, key=lambda r: r["rule_id"]):
        pct = live_pct(rule, store_id, now, stock, guardrails, usage.get(rule["rule_id"], 0))
        if pct is None or not cart_ok(rule["when"].get("cart_has", []), cart, stock):
            continue
        sku = rule["then"]["sku"]
        in_cart = cart.get(sku, 0) > 0
        if rule["kind"] == "clearance" and not in_cart:
            continue  # a clearance price applies to its own item only, never to any cart
        price = stock[sku]["price"]
        new_price = round(price * (1 - pct / 100), 2)
        deal = {"rule_id": rule["rule_id"], "sku": sku, "name": stock[sku].get("name", sku),
                "status": "applied" if in_cart else "unlocked", "label": rule["label"],
                "discount_pct": pct, "unit_price": price, "deal_price": new_price,
                "saving": round(price - new_price, 2) if in_cart else 0.0}
        cur = best.get(sku)
        if cur is None or deal["discount_pct"] > cur["discount_pct"]:
            best[sku] = deal
    return [best[s] for s in sorted(best)]


def pushed_items(store_id, now, rules, stock, guardrails, usage=None):
    """Live clearance rules at a store: the items the home page may push, biggest % first."""
    usage = usage or {}
    out = {}
    for rule in sorted(rules, key=lambda r: r["rule_id"]):
        if rule.get("kind") != "clearance":
            continue
        pct = live_pct(rule, store_id, now, stock, guardrails, usage.get(rule["rule_id"], 0))
        if pct is None:
            continue
        sku = rule["then"]["sku"]
        if sku not in out or pct > out[sku]["discount_pct"]:
            out[sku] = {"rule_id": rule["rule_id"], "sku": sku, "name": stock[sku].get("name", sku),
                        "discount_pct": pct, "unit_price": stock[sku]["price"],
                        "deal_price": round(stock[sku]["price"] * (1 - pct / 100), 2)}
    return sorted(out.values(), key=lambda o: (-o["discount_pct"], o["rule_id"]))


def teasers(store_id, now, rules, stock, guardrails, usage=None):
    """Live combo rules at a store, shown locked on the home page: "Buy 2 coffee, unlock 20%..."."""
    usage = usage or {}
    out = []
    for rule in sorted(rules, key=lambda r: r["rule_id"]):
        if rule.get("kind") != "combo":
            continue
        pct = live_pct(rule, store_id, now, stock, guardrails, usage.get(rule["rule_id"], 0))
        if pct is None:
            continue
        needs = " + ".join(f"{c.get('min_qty', 1)} {c.get('category') or stock[c['sku']]['name']}"
                           for c in rule["when"]["cart_has"])
        sku = rule["then"]["sku"]
        out.append({"rule_id": rule["rule_id"], "sku": sku, "discount_pct": pct,
                     "text": f"Buy {needs}, unlock {pct:g}% off {stock[sku]['name']}"})
    return out

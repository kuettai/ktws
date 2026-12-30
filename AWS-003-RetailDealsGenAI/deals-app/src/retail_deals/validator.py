"""Module 04: the guardrails validator. Plain code, never AI.

It runs when a draft is saved, when a manager approves, and again inside the deal engine on
every cart, so a rule that breaks a limit after a price change is never served.

Rule shape (docs/rule-format.md):
  rule_id, store_id, status (draft/active/rejected/archived), kind (combo/clearance),
  when {cart_has: [{sku|category, min_qty}], time_before, time_after, stock_gt: {sku, value}},
  then {type: percent_off, sku, value} or {type: time_steps, sku, steps: [{from: "HH:MM", value}]},
  cap {per_day}, label, reason, valid_to ("YYYY-MM-DDTHH:MM", store-local), created_by, approved_by
"""
from datetime import datetime

KINDS = ("combo", "clearance")
STATUSES = ("draft", "active", "rejected", "archived")
REQUIRED = ("rule_id", "store_id", "status", "kind", "when", "then", "cap", "label", "reason")


def _hhmm(s):
    h, m = str(s).split(":")
    if not (len(h) == 2 and len(m) == 2 and 0 <= int(h) <= 23 and 0 <= int(m) <= 59):
        raise ValueError(s)
    return s


def discount_values(then):
    if then.get("type") == "percent_off":
        return [then.get("value")]
    if then.get("type") == "time_steps":
        return [s.get("value") for s in then.get("steps", [])]
    return []


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def validate_rule(rule, stock, guardrails):
    """Return a list of error strings. Empty list = the rule is allowed.

    stock: {sku: {price, cost, category, on_hand, ...}} for the rule's store (World.store_stock).
    guardrails: {max_discount_pct, margin_floor_pct_above_cost, max_cap_per_day, blocked_categories}
    """
    errs = [f"V5 missing {k}" for k in REQUIRED if k not in rule]
    if errs:
        return errs
    when, then, cap = rule["when"], rule["then"], rule["cap"]
    if rule["kind"] not in KINDS:
        errs.append(f"V5 kind must be one of {KINDS}")
    if rule["status"] not in STATUSES:
        errs.append(f"V5 status must be one of {STATUSES}")
    if then.get("type") not in ("percent_off", "time_steps"):
        return errs + [f"V5 unsupported then.type {then.get('type')!r}"]

    # V4 the item: carried by this store, not in a blocked category
    sku = then.get("sku")
    blocked = set(guardrails.get("blocked_categories", []))
    for s in [sku] + [c["sku"] for c in when.get("cart_has", []) if "sku" in c] + \
             ([when["stock_gt"].get("sku")] if when.get("stock_gt") else []):
        if s not in stock:
            errs.append(f"V4 item {s!r} is not carried by store {rule['store_id']}")
        elif stock[s]["category"] in blocked and s == sku:
            errs.append(f"V4 item {s!r} is in a blocked category ({stock[s]['category']})")

    # V1 max discount, V2 margin floor
    values = discount_values(then)
    if not values or not all(_is_num(v) for v in values):
        errs.append("V5 discount value missing or not a number")
        values = []
    max_pct = float(guardrails["max_discount_pct"])
    floor = float(guardrails["margin_floor_pct_above_cost"])
    for v in values:
        if not 0 < v <= max_pct:
            errs.append(f"V1 discount {v}% is outside 0-{max_pct:g}%")
        if sku in stock:
            price, cost = stock[sku]["price"], stock[sku]["cost"]
            min_price = cost * (1 + floor / 100)
            if price * (1 - v / 100) < min_price - 1e-9:
                errs.append(f"V2 {v}% off gives {price * (1 - v / 100):.2f}, below the margin floor {min_price:.2f}")

    # V3 cap
    per_day = cap.get("per_day")
    if not isinstance(per_day, int) or isinstance(per_day, bool) or per_day < 1:
        errs.append("V3 cap.per_day must be an integer >= 1")
    elif per_day > guardrails.get("max_cap_per_day", per_day):
        errs.append(f"V3 cap.per_day {per_day} is over the limit {guardrails['max_cap_per_day']}")

    # V5 shape
    has_cart = bool(when.get("cart_has"))
    if rule["kind"] == "combo" and not has_cart:
        errs.append("V5 a combo needs when.cart_has")
    if rule["kind"] == "clearance" and has_cart:
        errs.append("V5 a clearance rule must not have when.cart_has")
    for c in when.get("cart_has", []):
        if ("sku" in c) == ("category" in c):
            errs.append("V5 each cart_has entry needs exactly one of sku or category")
        mq = c.get("min_qty", 1)
        if not isinstance(mq, int) or isinstance(mq, bool) or mq < 1:
            errs.append("V5 cart_has.min_qty must be an integer >= 1")
    if then.get("type") == "time_steps":
        try:
            starts = [_hhmm(s["from"]) for s in then.get("steps", [])]
            if not starts or starts != sorted(set(starts)):
                errs.append("V5 time steps need rising 'from' times")
            if values and values != sorted(values):
                errs.append("V5 time step discounts must rise through the day")
        except (KeyError, ValueError, TypeError, AttributeError):
            errs.append("V5 time step 'from' must be HH:MM")
    for k in ("time_before", "time_after"):
        if k in when:
            try:
                _hhmm(when[k])
            except (ValueError, TypeError):
                errs.append(f"V5 {k} must be HH:MM")
    if rule.get("valid_to"):
        try:
            datetime.strptime(rule["valid_to"], "%Y-%m-%dT%H:%M")
        except (TypeError, ValueError):
            errs.append("V5 valid_to must be YYYY-MM-DDTHH:MM")

    # V6 a live rule needs a human approver
    if rule["status"] == "active":
        who = str(rule.get("approved_by") or "")
        if not who or who.lower() == "ai":
            errs.append("V6 an active rule needs approved_by, a person (not the AI)")
    return errs

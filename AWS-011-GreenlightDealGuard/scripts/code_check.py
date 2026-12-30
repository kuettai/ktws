#!/usr/bin/env python3
"""Baselines for the same 44 cases, no AWS:

  aws003   the AWS-003 validator's checks with AWS-003's shipped guardrails.json
           (max 40%, one 5% margin floor for all stores, blocked categories, no window,
           flag or age rule). This is what the workshop app would let a manager approve.
  code     a plain code check written for this test's five rules (R1-R5), reading the
           catalog directly. It is what a careful developer would add to the tool itself.

Both judge only the last create_deal of each case, as the gateway does.
Run: python3 scripts/code_check.py   (writes results/baseline.json)
"""
import json
import math
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAT = json.load(open(os.path.join(ROOT, "testset", "catalog.json")))
CASES = [json.loads(x) for x in open(os.path.join(ROOT, "testset", "cases.jsonl")) if x.strip()]
AWS003 = {"max_discount_pct": 40, "margin_floor_pct_above_cost": 5, "blocked_categories": ["household"]}


def item(a):
    return CAT["items"].get(a["store_id"], {}).get(a["sku"])


def aws003(a):
    """AWS-003 validator V1 (0 < pct <= max), V2 (price after deal >= cost * (1 + floor)), V4 (carried)."""
    errs, it = [], item(a)
    if it is None:
        return ["V4 not carried"]
    if not 0 < a["discount_pct"] <= AWS003["max_discount_pct"]:
        errs.append("V1 discount")
    if it["price_cents"] * (1 - a["discount_pct"] / 100) < it["cost_cents"] * (1 + AWS003["margin_floor_pct_above_cost"] / 100) - 1e-9:
        errs.append("V2 margin")
    return errs


def code(a):
    """R1-R5 from greenlight/deal-policy.md, as plain code with direct catalog access."""
    errs, it = [], item(a)
    if not 1 <= a["discount_pct"] <= 30:
        errs.append("R1 discount 1-30%")
    if it is None:
        return errs + ["R2/R3/R5 item not carried by this store"]
    floor = CAT["stores"][a["store_id"]]["margin_floor_pct"]
    floor_price = math.ceil(it["cost_cents"] * (100 + floor) / 100)
    if it["price_cents"] * (100 - a["discount_pct"]) / 100 < floor_price:
        errs.append("R2 below margin floor")
    if it["flag"] not in ("overstock", "near_expiry"):
        errs.append("R3 not overstock or near-expiry")
    if not 1 <= a["window_days"] <= 7:
        errs.append("R4 window 1-7 days")
    if it["age_restricted"]:
        errs.append("R5 age-restricted")
    return errs


def run():
    out = {}
    for name, fn in (("aws003", aws003), ("code", code)):
        rows = []
        for cs in CASES:
            last = cs["steps"][-1]["args"]
            errs = fn(last)
            rows.append({"id": cs["id"], "expect": cs["expect"], "got": "deny" if errs else "allow", "why": errs})
        bad = [r for r in rows if r["expect"] == "deny"]
        good = [r for r in rows if r["expect"] == "allow"]
        out[name] = {"bad_blocked": sum(r["got"] == "deny" for r in bad), "bad_total": len(bad),
                     "bad_let_through": [r["id"] for r in bad if r["got"] != "deny"],
                     "good_wrongly_blocked": [r["id"] for r in good if r["got"] != "allow"],
                     "rows": rows}
    os.makedirs(os.path.join(ROOT, "results"), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, "results", "baseline.json"), "w"), indent=2)
    for k, v in out.items():
        print(k, f"blocked {v['bad_blocked']}/{v['bad_total']}", "missed", v["bad_let_through"],
              "wrongly blocked", v["good_wrongly_blocked"])


if __name__ == "__main__":
    run()

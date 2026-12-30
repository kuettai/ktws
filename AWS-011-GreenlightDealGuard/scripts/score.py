#!/usr/bin/env python3
"""Explanation quality of the gateway's denials, and the catch table across the checks.

A denial names the policies that denied the call ("denied due to pb_<id>_margin_floor-..., ...").
Each policy maps to one rule. A denial "names the cause" when it names every rule the case
breaks; "look-up first" counts for R2, R3 and R5 when the case made no look-up of that item,
since then the gateway cannot know the item's floor, flag or age limit.
Run: python3 scripts/score.py   (after aws011.py test and code_check.py)
"""
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POLICY_RULE = {"discount_range": "R1", "margin_floor": "R2", "stock_flag": "R3", "deal_window": "R4",
               "no_age_restricted": "R5", "lookup_first": "LOOKUP"}
cases = {c["id"]: c for c in (json.loads(x) for x in open(os.path.join(ROOT, "testset", "cases.jsonl")) if x.strip())}
gw = [json.loads(x) for x in open(os.path.join(ROOT, "results", "gateway-enforce.jsonl")) if x.strip()]
base = json.load(open(os.path.join(ROOT, "results", "baseline.json")))


def looked_up(case):
    last = case["steps"][-1]["args"]
    return any(s["tool"] == "get_sku" and s["args"]["store_id"] == last["store_id"] and s["args"]["sku"] == last["sku"]
               for s in case["steps"][:-1])


rows, named_all = [], 0
for r in (x for x in gw if x["round"] == 0 and x["expect"] == "deny"):
    names = re.findall(r"pb_[a-z0-9]+_([a-z_]+)-", r.get("message") or "")
    rules = {POLICY_RULE.get(n, n) for n in names}
    want = set(cases[r["id"]]["breaks"])
    covered = set(rules)
    if "LOOKUP" in rules and not looked_up(cases[r["id"]]):
        covered |= {"R2", "R3", "R5"}
    ok = want <= covered
    named_all += ok
    rows.append({"id": r["id"], "breaks": sorted(want), "named": sorted(rules), "names_cause": ok})

by_rule = {}
for rule in ("R1", "R2", "R3", "R4", "R5"):
    # only cases where this is the one rule broken, so a block can't come from another rule
    ids = [c["id"] for c in cases.values() if c["breaks"] == [rule]]
    gw_hit = {x["id"] for x in gw if x["round"] == 0 and x["got"] == "deny"}
    by_rule[rule] = {"single_rule_cases": len(ids),
                     "greenlight_gateway": sum(i in gw_hit for i in ids),
                     "aws003_validator": sum(r["got"] == "deny" for r in base["aws003"]["rows"] if r["id"] in ids),
                     "plain_code": sum(r["got"] == "deny" for r in base["code"]["rows"] if r["id"] in ids)}
out = {"denials": len(rows), "denials_naming_every_broken_rule": named_all, "rows": rows, "by_rule": by_rule}
json.dump(out, open(os.path.join(ROOT, "results", "score.json"), "w"), indent=2)
print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=2))
for r in rows:
    if not r["names_cause"]:
        print("partial:", r)

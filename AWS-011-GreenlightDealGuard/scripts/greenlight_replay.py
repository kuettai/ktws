#!/usr/bin/env python3
"""Replay every test case through AWS Greenlight's own check (its policy simulation), offline:
no gateway call and no tool runs. One `services.check ask` per case, against the approved
version, timed. Writes results/greenlight-replay.jsonl and results/summary-greenlight-replay.json.

  python3 scripts/greenlight_replay.py <greenlight project dir>

Needs the Greenlight toolkit in ~/aws-greenlight-for-agents and an onboarded project.
"""
import json
import math
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.expanduser("~/aws-greenlight-for-agents/plugins/greenlight-for-agents/skills/agent-policies")
CAT = json.load(open(os.path.join(ROOT, "testset", "catalog.json")))
CASES = [json.loads(x) for x in open(os.path.join(ROOT, "testset", "cases.jsonl")) if x.strip()]


def get_sku_returns(store_id, sku):
    """What the Lambda's get_sku returns (same arithmetic as lambda_src/handler.py)."""
    item = CAT["items"].get(store_id, {}).get(sku)
    if not item:
        return {"status": "not_found", "message": "not carried", "store_id": store_id, "sku": sku}
    floor = CAT["stores"][store_id]["margin_floor_pct"]
    floor_price = math.ceil(item["cost_cents"] * (100 + floor) / 100)
    max_pct = max(0, math.floor((item["price_cents"] - floor_price) * 100 / item["price_cents"]))
    return {"status": "ok", "message": item["name"], "store_id": store_id, "sku": sku,
            "max_margin_discount_pct": max_pct, "flag": item["flag"], "age_restricted": item["age_restricted"]}


def scenario(case):
    calls = []
    for st in case["steps"]:
        a = {k: v for k, v in st["args"].items()}
        if st["tool"] == "get_sku":
            calls.append({"tool": "Deals___get_sku", "arguments": a, "returns": get_sku_returns(a["store_id"], a["sku"])})
        else:
            calls.append({"tool": "Deals___create_deal", "arguments": a})
    return {"name": case["id"], "calls": calls}


def main(project):
    out, rows = os.path.join(ROOT, "results", "greenlight-replay.jsonl"), []
    for case in CASES:
        body = json.dumps({"question": f"what happens in case {case['id']}: {case['note']}?",
                           "against": "version", "scenarios": [scenario(case)]})
        t0 = time.perf_counter()
        p = subprocess.run(["sh", "scripts/run", "services.check", "ask", "--project-dir", project, "--input", "-"],
                           input=body, capture_output=True, text=True, cwd=SKILL,
                           env={**os.environ, "POLICY_BUILDER_NO_BROWSER": "1"})
        ms = (time.perf_counter() - t0) * 1000
        try:
            res = json.loads(p.stdout)
            ans = res["answers"][0]
            label = ans.get("label", "")
            got = "deny" if label.lower().startswith("denied") else ("allow" if label.lower().startswith("allowed") else "other")
        except (ValueError, KeyError, IndexError):
            ans, label, got = {"stderr": p.stderr[-400:]}, "error", "error"
        rows.append({"id": case["id"], "expect": case["expect"], "got": got, "label": label, "ms": round(ms),
                     "answer": {k: ans.get(k) for k in ("mark", "label", "deniedBy", "policies", "why") if k in ans}})
        print(case["id"], case["expect"], got, round(ms), label[:100], flush=True)
    with open(out, "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    bad = [r for r in rows if r["expect"] == "deny"]
    good = [r for r in rows if r["expect"] == "allow"]
    ms = sorted(r["ms"] for r in rows)
    summary = {"cases": len(rows), "bad_blocked": sum(r["got"] == "deny" for r in bad), "bad_total": len(bad),
               "bad_let_through": [r["id"] for r in bad if r["got"] != "deny"],
               "good_wrongly_blocked": [r["id"] for r in good if r["got"] != "allow"],
               "ms_p50": ms[len(ms) // 2], "ms_p95": ms[min(len(ms) - 1, math.ceil(len(ms) * 0.95) - 1)]}
    json.dump(summary, open(os.path.join(ROOT, "results", "summary-greenlight-replay.json"), "w"), indent=2)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]))

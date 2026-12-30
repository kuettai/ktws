"""Command line for every module. Run from the deals-app folder:

    uv run retail-deals profile C0001
    uv run retail-deals home --store S01 --customer C0001 [--fake-model]
    uv run retail-deals checkout --store S01 --cart K001=2,K007=1 --now 2026-12-28T09:30
    uv run retail-deals chat --store S01 "My storeroom is full of snacks"
    uv run retail-deals rules --store S01
    uv run retail-deals approve r-S01-002 --by manager-S01
    uv run retail-deals nearby --lat 10.05 --lon 100.05
    uv run retail-deals results [--html results.html]
    uv run retail-deals serve [--port 8770] [--fake-model]

Rules are kept in data/out/rules.json (made from data/seed_rules.json on first use).
The model is Amazon Bedrock (--model-id, --region) unless you pass --fake-model.
"""
import argparse
import json
import sys

from . import data, engine, manager_agent, nearby, picks, profiles, results
from .llm import BedrockModel, FakeModel
from .rules import ApprovalError, RuleStore


def _cart(text):
    out = {}
    for part in filter(None, (p.strip() for p in text.split(","))):
        sku, _, qty = part.partition("=")
        out[sku.strip()] = int(qty or 1)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="retail-deals", description="Sunbird Mart workshop (synthetic data)")
    ap.add_argument("--data-dir", help="default: data/out in the workshop folder")
    ap.add_argument("--rules-file", help="default: <data-dir>/rules.json")
    ap.add_argument("--fake-model", action="store_true", help="no AWS: a fake model")
    ap.add_argument("--model-id", help="Bedrock model or inference profile id (default: $DEALS_MODEL_ID)")
    ap.add_argument("--region", help="AWS Region for Bedrock (default: your profile's region)")
    ap.add_argument("--now", help="store-local time YYYY-MM-DDTHH:MM (default: data 'today' 10:00)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("profile"); p.add_argument("customer_id")
    p = sub.add_parser("home"); p.add_argument("--store", required=True); p.add_argument("--customer")
    p = sub.add_parser("checkout"); p.add_argument("--store", required=True); p.add_argument("--cart", required=True)
    p = sub.add_parser("chat"); p.add_argument("--store", required=True); p.add_argument("message")
    p = sub.add_parser("rules"); p.add_argument("--store")
    p = sub.add_parser("approve"); p.add_argument("rule_id"); p.add_argument("--by", required=True)
    p = sub.add_parser("reject"); p.add_argument("rule_id"); p.add_argument("--by", required=True)
    p = sub.add_parser("nearby"); p.add_argument("--lat", type=float, required=True)
    p.add_argument("--lon", type=float, required=True); p.add_argument("--radius-km", type=float, default=3.0)
    p = sub.add_parser("results"); p.add_argument("--html")
    p = sub.add_parser("serve"); p.add_argument("--port", type=int, default=8770)
    p.add_argument("--host", default="127.0.0.1")
    a = ap.parse_args(argv)

    world = data.load(a.data_dir)
    rules_file = a.rules_file or str(data.Path(a.data_dir or data.DEFAULT_DATA_DIR) / "rules.json")
    store = RuleStore(world.seed_rules, path=rules_file)
    now = a.now or f"{world.manifest['today']}T10:00"
    model = FakeModel() if a.fake_model else None

    def get_model():
        return model or BedrockModel(a.model_id, a.region)

    def out(obj):
        print(json.dumps(obj, indent=2, default=str))

    if a.cmd == "profile":
        out(profiles.build_profile(a.customer_id, world))
    elif a.cmd == "home":
        out(picks.home_page(world, store.all(a.store), a.store, now, get_model(), a.customer, store.uses_today(now[:10])))
    elif a.cmd == "checkout":
        out(engine.evaluate(a.store, _cart(a.cart), now, store.all(a.store), world.store_stock(a.store),
                            world.guardrails, store.uses_today(now[:10])))
    elif a.cmd == "chat":
        r = manager_agent.chat(a.message, get_model(), world, store, a.store, now)
        for c in r["tool_calls"]:
            print(f"[tool] {c['name']} {json.dumps(c['input'])} -> {json.dumps(c['output'])[:300]}")
        print(r["reply"])
        for rid in r["drafts"]:
            print("DRAFT (needs approval):", manager_agent.summarize(store.get(rid)))
    elif a.cmd == "rules":
        for r in store.all(a.store):
            print(manager_agent.summarize(r))
    elif a.cmd in ("approve", "reject"):
        try:
            rule = store.get(a.rule_id) or {}
            r = store.approve(a.rule_id, a.by, world.store_stock(rule.get("store_id")), world.guardrails) \
                if a.cmd == "approve" else store.reject(a.rule_id, a.by)
            print(manager_agent.summarize(r))
        except ApprovalError as e:
            sys.exit(f"refused: {e}")
    elif a.cmd == "nearby":
        out(nearby.nearby_deals(world, store.all(), a.lat, a.lon, now, a.radius_km, usage=store.uses_today(now[:10])))
    elif a.cmd == "results":
        res = results.did(world)
        for k, r in res["metrics"].items():
            print(f"{r['label']:<30} effect {r['effect']:+.3f}  (95%: {r['low']:+.3f} to {r['high']:+.3f})")
        print("basket lift:", "PASS" if res["basket_lift_pass"] else "NOT MET",
              "| margin not lower:", "PASS" if res["margin_guard_pass"] else "NOT MET")
        if a.html:
            data.Path(a.html).write_text(results.render_html(res), encoding="utf-8")
            print("wrote", a.html)
    elif a.cmd == "serve":
        from .server import App, make_server
        srv = make_server(App(world, store, get_model()), a.host, a.port)
        print(f"Open http://{a.host}:{a.port}/  (Ctrl+C to stop)")
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

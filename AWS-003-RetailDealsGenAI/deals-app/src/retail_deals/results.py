"""Module 06: did it work? Test stores against control stores.

Method: difference in differences, at store level.
  For each store and metric: change = (pilot period mean) - (before period mean).
  Effect = mean change in test stores - mean change in control stores.
  95% interval = effect +- 1.96 x sqrt(var_test / n_test + var_control / n_control),
  from the per-store changes, so a few busy stores cannot fake precision.

Pass lines (decided before the pilot, as in the pilot plan):
  basket lift:  items per basket effect, interval lower edge above 0
  margin guard: margin per basket effect, interval lower edge above -1% of the control
                stores' before-period margin per basket ("not lower")

With synthetic data the effect is whatever data/generate_data.py --effect put in.
"""
import html
import math
from statistics import mean, variance

METRICS = [  # key, label, money?
    ("items_per_basket", "Items per basket", False),
    ("spend_per_basket", "Spend per basket", True),
    ("margin_per_basket", "Margin per basket", True),
    ("digital_share", "Digital share (app baskets)", False),
]
MARGIN_TOLERANCE = 0.01


def basket_facts(b):
    units = sum(ln["qty"] for ln in b["lines"])
    spend = sum(ln["qty"] * ln["unit_price"] - ln["discount"] for ln in b["lines"])
    cost = sum(ln["qty"] * ln["unit_cost"] for ln in b["lines"])
    return {"items_per_basket": units, "spend_per_basket": spend, "margin_per_basket": spend - cost,
            "digital_share": 1.0 if b["channel"] == "app" else 0.0}


def store_period_means(world):
    """{store_id: {"before": {metric: mean}, "pilot": {...}}}"""
    pilot_start = world.manifest["pilot_start"]
    acc = {}
    for b in world.baskets:
        period = "pilot" if b["day"] >= pilot_start else "before"
        f = basket_facts(b)
        slot = acc.setdefault(b["store_id"], {}).setdefault(period, {k: [] for k, _, _ in METRICS})
        for k, _, _ in METRICS:
            slot[k].append(f[k])
    return {s: {p: {k: mean(v) for k, v in m.items()} for p, m in per.items()} for s, per in acc.items()}


def did(world):
    """Effect, interval and group means for every metric, plus the two pass checks."""
    means = store_period_means(world)
    groups = {"test": [], "control": []}
    for sid, s in world.stores.items():
        if sid in means and "before" in means[sid] and "pilot" in means[sid]:
            groups[s["group"]].append(sid)
    out = {"n_test": len(groups["test"]), "n_control": len(groups["control"]), "metrics": {}}
    for k, label, money in METRICS:
        row = {"label": label, "money": money}
        changes = {}
        for g, sids in groups.items():
            row[f"{g}_before"] = mean(means[s]["before"][k] for s in sids)
            row[f"{g}_pilot"] = mean(means[s]["pilot"][k] for s in sids)
            changes[g] = [means[s]["pilot"][k] - means[s]["before"][k] for s in sids]
        # TODO (Module 06 lab): the difference in differences (see the module docstring).
        # eff = mean change in test stores - mean change in control stores
        # se  = sqrt(variance(test changes) / n_test + variance(control changes) / n_control)
        # then: row.update(effect=eff, low=eff - 1.96 * se, high=eff + 1.96 * se)
        raise NotImplementedError("Module 06: difference in differences")
        out["metrics"][k] = row
    m = out["metrics"]
    out["basket_lift_pass"] = m["items_per_basket"]["low"] > 0
    out["margin_guard_pass"] = m["margin_per_basket"]["low"] > -MARGIN_TOLERANCE * m["margin_per_basket"]["control_before"]
    out["effect_inputs"] = world.manifest.get("effect"), world.manifest.get("effect_inputs")
    return out


def _fmt(v, money):
    return f"{v:,.2f}" if money else f"{v:.3f}"


def render_html(res):
    """One static page: no scripts, no network calls, every value escaped."""
    rows = []
    for k, r in res["metrics"].items():
        rows.append("<tr>" + "".join(f"<td>{html.escape(str(x))}</td>" for x in [
            r["label"], _fmt(r["test_before"], r["money"]), _fmt(r["test_pilot"], r["money"]),
            _fmt(r["control_before"], r["money"]), _fmt(r["control_pilot"], r["money"]),
            f"{_fmt(r['effect'], r['money'])} ({_fmt(r['low'], r['money'])} to {_fmt(r['high'], r['money'])})"]) + "</tr>")

    def badge(ok):
        return '<b class="ok">PASS</b>' if ok else '<b class="no">NOT MET</b>'
    name, inputs = res["effect_inputs"]
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pilot results (synthetic)</title>
<style>body{{font:15px system-ui,sans-serif;margin:2rem;max-width:60rem}}table{{border-collapse:collapse;width:100%}}
td,th{{border:1px solid #ccc;padding:.4rem;text-align:right}}td:first-child,th:first-child{{text-align:left}}
.ok{{color:#05631e}}.no{{color:#a30000}}.warn{{background:#fff4ce;padding:.6rem;border-radius:.3rem}}</style></head>
<body><h1>Pilot results: test vs control stores</h1>
<p class="warn">Synthetic data. The effect below was put in by the data generator
(effect "{html.escape(str(name))}": {html.escape(str(inputs))}). It shows how we measure, not that deals work.</p>
<p>{res['n_test']} test stores, {res['n_control']} control stores. Effect = difference in differences, 95% interval from per-store changes.</p>
<table><tr><th>Metric</th><th>Test before</th><th>Test pilot</th><th>Control before</th><th>Control pilot</th><th>Effect (95% interval)</th></tr>
{''.join(rows)}</table>
<h2>Pass lines</h2><ul>
<li>Basket lift (items per basket, lower edge above 0): {badge(res['basket_lift_pass'])}</li>
<li>Margin per basket not lower (lower edge above -1%): {badge(res['margin_guard_pass'])}</li></ul>
</body></html>"""

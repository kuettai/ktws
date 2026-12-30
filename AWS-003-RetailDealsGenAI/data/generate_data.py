#!/usr/bin/env python3
"""Synthetic data for the Sunbird Mart workshop (a fictional convenience-store chain).

Same seed and options -> byte-identical files. Standard library only.

    python3 data/generate_data.py                      # writes data/out/
    python3 data/generate_data.py --effect none        # no pilot effect: lift should be about 0
    python3 data/generate_data.py --out /some/dir --seed 7

Files written (all ids are fake: stores S01.., SKUs K001.., customers C0001..):
  stores.csv        store_id, name, group (test/control), lat, lon, next_delivery
  skus.csv          sku, name, category, cost, price, shelf_life_days
  customers.csv     customer_id, home_store, habit, joined (no names, no contact data)
  baskets.csv       basket_id, day, hour, store_id, customer_id (empty = walk-in), channel (app/till)
  basket_lines.csv  basket_id, sku, qty, unit_price, unit_cost, discount, rule_id
  stock.csv         today's stock: store_id, sku, on_hand, room_units, expires, daily_sales
  manifest.json     row counts, seed, dates, the pilot effect used

The pilot effect is an INPUT we choose (an assumption), not a result. In test stores from
the pilot start day: customers visit a bit more, use the app a bit more, and a basket that
takes a deal sometimes adds one more item. Control stores never change. So any "lift" the
results page shows comes from these numbers. Only a real pilot can prove lift.
"""
import argparse
import csv
import json
import math
import random
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent

STORES, SKUS, CUSTOMERS, DAYS, PILOT_DAY = 40, 60, 600, 56, 28
WALK_INS_PER_STORE_DAY = 12

# category: (share of SKUs, cost range, markup range, shelf life days, popularity)
CATEGORIES = {
    "coffee": (0.10, (0.40, 0.90), (2.5, 4.0), 1, 6.0),
    "bakery": (0.12, (0.50, 1.20), (1.8, 2.5), 2, 2.5),
    "sandwich": (0.12, (1.20, 2.20), (1.6, 2.2), 2, 2.5),
    "ready_meal": (0.08, (2.00, 3.50), (1.5, 2.0), 4, 1.5),
    "drinks": (0.18, (0.30, 1.00), (1.8, 2.8), 180, 3.0),
    "snacks": (0.18, (0.30, 1.20), (1.7, 2.5), 120, 2.0),
    "dairy": (0.10, (0.50, 1.50), (1.4, 1.9), 10, 1.5),
    "household": (0.12, (0.80, 3.00), (1.4, 1.8), 720, 0.5),
}
# habit: (share of customers, visits per day, app share of visits, mean items, coffee bias)
HABITS = {
    "coffee_regular": (0.35, 0.55, 0.70, 1.2, 0.90),
    "mixed": (0.45, 0.30, 0.55, 2.6, 0.30),
    "occasional": (0.20, 0.05, 0.40, 2.0, 0.15),
}
HOUR_WEIGHTS = [0, 0, 0, 0, 0, 1, 4, 9, 10, 6, 4, 4, 7, 6, 4, 4, 5, 7, 7, 5, 3, 2, 1, 0]
EFFECTS = {  # assumptions, named so nobody mistakes them for results
    "none": {"visit_multiplier": 1.0, "app_share_uplift": 0.0, "deal_rate": 0.0, "extra_item_prob": 0.0},
    "small": {"visit_multiplier": 1.05, "app_share_uplift": 0.05, "deal_rate": 0.25, "extra_item_prob": 0.30},
    "medium": {"visit_multiplier": 1.10, "app_share_uplift": 0.10, "deal_rate": 0.4, "extra_item_prob": 0.5},
}
DEAL_PCT = 15  # the history's deal: 15% off one pushed item


def r2(x):
    return round(x + 1e-9, 2)


def generate(seed=42, start=date(2026, 11, 2), effect="medium"):
    rng = random.Random(seed)
    eff = EFFECTS[effect]
    days = [start + timedelta(i) for i in range(DAYS)]
    pilot_start = days[PILOT_DAY]
    today = days[-1] + timedelta(1)

    # stores: 20 test, 20 control, picked at random so the groups are alike
    ids = [f"S{i:02d}" for i in range(1, STORES + 1)]
    test = set(rng.sample(ids, STORES // 2))
    stores = []
    for i, s in enumerate(ids):
        stores.append({
            "store_id": s, "name": f"Sunbird Mart {s} (synthetic)",
            "group": "test" if s in test else "control",
            # a synthetic 20 km x 20 km grid; not a real place
            "lat": round(10.0 + rng.uniform(0, 0.18), 5),
            "lon": round(100.0 + rng.uniform(0, 0.18), 5),
            "next_delivery": (today + timedelta(rng.choice([1, 2, 3]))).isoformat(),
        })

    # SKUs
    cats = []
    for cat, (share, *_r) in CATEGORIES.items():
        cats += [cat] * max(1, round(share * SKUS))
    cats = (cats + ["snacks"] * SKUS)[:SKUS]
    skus = []
    for i, cat in enumerate(cats, start=1):
        _, (clo, chi), (mlo, mhi), shelf, _ = CATEGORIES[cat]
        cost = r2(rng.uniform(clo, chi))
        skus.append({"sku": f"K{i:03d}", "name": f"{cat.replace('_', ' ').title()} {i:03d}",
                     "category": cat, "cost": cost, "price": r2(cost * rng.uniform(mlo, mhi)),
                     "shelf_life_days": shelf})
    by_cat = {}
    for k in skus:
        by_cat.setdefault(k["category"], []).append(k)
    sku_by_id = {k["sku"]: k for k in skus}

    # customers
    habit_names = list(HABITS)
    habit_w = [HABITS[h][0] for h in habit_names]
    customers = []
    for i in range(1, CUSTOMERS + 1):
        customers.append({"customer_id": f"C{i:04d}", "home_store": rng.choice(ids),
                          "habit": rng.choices(habit_names, habit_w)[0],
                          "joined": (start - timedelta(rng.randrange(30, 700))).isoformat()})

    # each store pushes two items in the pilot (as if a manager had picked overstock / near-expiry)
    pushed = {s: rng.sample([k["sku"] for k in skus if k["category"] != "household"], 2) for s in ids}

    def pick_sku(coffee_bias):
        if rng.random() < coffee_bias:
            return rng.choice(by_cat["coffee"])
        names = [c for c in CATEGORIES if c != "coffee"]
        cat = rng.choices(names, [CATEGORIES[c][4] for c in names])[0]
        return rng.choice(by_cat[cat])

    baskets, lines = [], []

    def add_basket(day, store, customer_id, channel, mean_items, coffee_bias):
        in_pilot = store in test and day >= pilot_start
        bid = f"B{len(baskets) + 1:07d}"
        hour = rng.choices(range(24), HOUR_WEIGHTS)[0]
        baskets.append({"basket_id": bid, "day": day.isoformat(), "hour": hour, "store_id": store,
                        "customer_id": customer_id, "channel": channel})
        n = max(1, round(rng.expovariate(1 / mean_items)))
        chosen = {}
        for _ in range(n):
            k = pick_sku(coffee_bias)
            chosen[k["sku"]] = chosen.get(k["sku"], 0) + 1
        deal_sku = None
        if in_pilot and channel == "app" and rng.random() < eff["deal_rate"]:
            deal_sku = rng.choice(pushed[store])
            chosen[deal_sku] = chosen.get(deal_sku, 0) + 1
            if rng.random() < eff["extra_item_prob"]:  # the assumed "one more item" effect
                k = pick_sku(coffee_bias)
                chosen[k["sku"]] = chosen.get(k["sku"], 0) + 1
        for sku in sorted(chosen):
            k = sku_by_id[sku]
            disc = r2(k["price"] * DEAL_PCT / 100) if sku == deal_sku else 0.0
            lines.append({"basket_id": bid, "sku": sku, "qty": chosen[sku], "unit_price": k["price"],
                          "unit_cost": k["cost"], "discount": disc,
                          "rule_id": f"hist-{store}" if sku == deal_sku else ""})

    for day in days:
        for c in customers:
            _, visits, app_share, mean_items, coffee_bias = HABITS[c["habit"]]
            store = c["home_store"] if rng.random() < 0.85 else rng.choice(ids)
            in_pilot = store in test and day >= pilot_start
            p = visits * (eff["visit_multiplier"] if in_pilot else 1.0)
            if rng.random() < p:
                share = min(0.95, app_share + (eff["app_share_uplift"] if in_pilot else 0.0))
                add_basket(day, store, c["customer_id"], "app" if rng.random() < share else "till",
                           mean_items, coffee_bias)
        for s in ids:  # walk-ins: no customer id, always at the till
            for _ in range(WALK_INS_PER_STORE_DAY):
                add_basket(day, s, "", "till", 2.0, 0.25)

    # today's stock. Scenario A (overstock): S01 has 120 of the first snack, room for 60.
    # Scenario B (near expiry): S02 has 24 of the first sandwich, expiring tomorrow.
    over_sku, exp_sku = by_cat["snacks"][0]["sku"], by_cat["sandwich"][0]["sku"]
    sold = {}
    last14 = {d.isoformat() for d in days[-14:]}
    store_of = {b["basket_id"]: b["store_id"] for b in baskets if b["day"] in last14}
    for ln in lines:
        s = store_of.get(ln["basket_id"])
        if s:
            sold[(s, ln["sku"])] = sold.get((s, ln["sku"]), 0) + ln["qty"]
    stock = []
    for s in ids:
        for k in skus:
            daily = r2(sold.get((s, k["sku"]), 0) / 14)
            room = max(6, math.ceil(daily * 4))
            on_hand = rng.randint(0, room)
            expires = (today + timedelta(min(k["shelf_life_days"], rng.randint(1, k["shelf_life_days"])))).isoformat()
            if (s, k["sku"]) == ("S01", over_sku):
                on_hand, room, daily = 120, 60, 10.0
            if (s, k["sku"]) == ("S02", exp_sku):
                on_hand, room, daily, expires = 24, 30, 8.0, (today + timedelta(1)).isoformat()
            stock.append({"store_id": s, "sku": k["sku"], "on_hand": on_hand, "room_units": room,
                          "expires": expires, "daily_sales": daily})

    manifest = {"data_class": "synthetic", "seed": seed, "effect": effect, "effect_inputs": eff,
                "first_day": days[0].isoformat(), "last_day": days[-1].isoformat(),
                "pilot_start": pilot_start.isoformat(), "today": today.isoformat(),
                "scenarios": {"overstock": {"store_id": "S01", "sku": over_sku},
                              "near_expiry": {"store_id": "S02", "sku": exp_sku}},
                "rows": {"stores": len(stores), "skus": len(skus), "customers": len(customers),
                         "baskets": len(baskets), "basket_lines": len(lines), "stock": len(stock)}}
    return {"stores": stores, "skus": skus, "customers": customers, "baskets": baskets,
            "basket_lines": lines, "stock": stock}, manifest


def write(tables, manifest, out):
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        with open(out / f"{name}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path, default=HERE / "out")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--start", type=date.fromisoformat, default=date(2026, 11, 2), help="first day, YYYY-MM-DD")
    ap.add_argument("--effect", choices=sorted(EFFECTS), default="medium", help="assumed pilot effect (an input)")
    a = ap.parse_args()
    tables, manifest = generate(a.seed, a.start, a.effect)
    write(tables, manifest, a.out)
    print(json.dumps(manifest["rows"]), "->", a.out)


if __name__ == "__main__":
    main()

"""Load the synthetic data (data/out/*.csv from data/generate_data.py) into plain dicts.

World is read-only in this workshop: everything else (profiles, picks, deals, results) is a
function of it. Rules live in rules.RuleStore, not here.
"""
import csv
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

# The workshop folder: the nearest parent that holds data/generate_data.py (starter and
# solutions sit at different depths).
WORKSHOP = next((p for p in Path(__file__).resolve().parents if (p / "data" / "generate_data.py").exists()),
                Path.cwd())
DEFAULT_DATA_DIR = Path(os.environ.get("DEALS_DATA_DIR", WORKSHOP / "data" / "out"))
DEFAULT_CONFIG_DIR = Path(os.environ.get("DEALS_CONFIG_DIR", WORKSHOP / "data"))


def _rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@dataclass
class World:
    stores: dict            # store_id -> {name, group, lat, lon, next_delivery}
    skus: dict              # sku -> {name, category, cost, price, shelf_life_days}
    customers: dict         # customer_id -> {home_store, habit, joined}
    baskets: list           # [{basket_id, day, hour, store_id, customer_id, channel, lines: [...]}]
    stock: dict             # store_id -> sku -> {on_hand, room_units, expires, daily_sales}
    manifest: dict
    guardrails: dict
    seed_rules: list = field(default_factory=list)

    def baskets_of(self, customer_id):
        """One customer's baskets (an index built on first use)."""
        if not hasattr(self, "_by_customer"):
            self._by_customer = {}
            for b in self.baskets:
                self._by_customer.setdefault(b["customer_id"], []).append(b)
        return self._by_customer.get(customer_id, [])

    def store_stock(self, store_id):
        """{sku: {price, cost, category, name, on_hand, ...}} for one store: what the engine needs."""
        out = {}
        for sku, s in self.stock.get(store_id, {}).items():
            out[sku] = {**self.skus[sku], **s}
        return out


def load(data_dir=None, config_dir=None):
    d = Path(data_dir or DEFAULT_DATA_DIR)
    c = Path(config_dir or DEFAULT_CONFIG_DIR)
    if not (d / "manifest.json").exists():
        raise FileNotFoundError(f"No data in {d}. Run: python3 data/generate_data.py")
    stores = {r["store_id"]: {**r, "lat": float(r["lat"]), "lon": float(r["lon"])} for r in _rows(d / "stores.csv")}
    skus = {r["sku"]: {**r, "cost": float(r["cost"]), "price": float(r["price"]),
                       "shelf_life_days": int(r["shelf_life_days"])} for r in _rows(d / "skus.csv")}
    customers = {r["customer_id"]: r for r in _rows(d / "customers.csv")}
    baskets = {}
    for r in _rows(d / "baskets.csv"):
        baskets[r["basket_id"]] = {**r, "hour": int(r["hour"]), "lines": []}
    for r in _rows(d / "basket_lines.csv"):
        baskets[r["basket_id"]]["lines"].append({**r, "qty": int(r["qty"]), "unit_price": float(r["unit_price"]),
                                                 "unit_cost": float(r["unit_cost"]),
                                                 "discount": float(r["discount"])})
    stock = {}
    for r in _rows(d / "stock.csv"):
        stock.setdefault(r["store_id"], {})[r["sku"]] = {
            "on_hand": int(r["on_hand"]), "room_units": int(r["room_units"]),
            "expires": r["expires"], "daily_sales": float(r["daily_sales"])}
    guardrails = json.loads((c / "guardrails.json").read_text(encoding="utf-8"))
    seed_rules = json.loads((c / "seed_rules.json").read_text(encoding="utf-8"))
    manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    return World(stores, skus, customers, list(baskets.values()), stock, manifest, guardrails, seed_rules)

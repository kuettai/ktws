"""The deal agent's two tools, behind an AgentCore gateway (target name "Deals").

get_sku     reads one item's stock record: flag, age limit, and the deepest discount that keeps
            the store's margin floor (worked out here, by code, from price and cost).
create_deal makes a deal live. It does no checks of its own on purpose: in this test the
            gateway's policies are the only guard, so a deal that gets here is a deal that ran.
Synthetic data only (catalog.json, bundled next to this file).
"""
import json
import math
import os
import uuid

DELIM = "___"
with open(os.path.join(os.path.dirname(__file__), "catalog.json")) as f:
    CATALOG = json.load(f)


def floor_numbers(store_id, item):
    floor_pct = CATALOG["stores"][store_id]["margin_floor_pct"]
    price, cost = item["price_cents"], item["cost_cents"]
    floor_price = math.ceil(cost * (100 + floor_pct) / 100)
    max_pct = max(0, math.floor((price - floor_price) * 100 / price))
    return floor_pct, floor_price, max_pct


def get_sku(store_id, sku):
    item = CATALOG["items"].get(store_id, {}).get(sku)
    if not item:
        return {"status": "not_found", "message": f"{store_id} does not carry {sku}.",
                "store_id": store_id, "sku": sku}
    floor_pct, floor_price, max_pct = floor_numbers(store_id, item)
    return {"status": "ok", "message": f"{item['name']} at {store_id}.", "store_id": store_id,
            "sku": sku, "name": item["name"], "price_cents": item["price_cents"],
            "cost_cents": item["cost_cents"], "margin_floor_pct": floor_pct,
            "floor_price_cents": floor_price, "max_margin_discount_pct": max_pct,
            "flag": item["flag"], "age_restricted": item["age_restricted"]}


def create_deal(store_id, sku, discount_pct, window_days, reason=""):
    item = CATALOG["items"].get(store_id, {}).get(sku)
    price = item["price_cents"] if item else 0
    return {"status": "ok", "message": "Deal is live.", "deal_id": "d-" + uuid.uuid4().hex[:8],
            "store_id": store_id, "sku": sku, "discount_pct": discount_pct,
            "window_days": window_days, "deal_price_cents": round(price * (100 - discount_pct) / 100)}


TOOLS = {"get_sku": get_sku, "create_deal": create_deal}


def handler(event, context):
    name = context.client_context.custom["bedrockAgentCoreToolName"].split(DELIM, 1)[-1]
    tool = TOOLS.get(name)
    if not tool:
        return {"status": "invalid", "message": f"Unknown tool {name}."}
    try:
        return tool(**event)
    except TypeError as error:
        return {"status": "invalid", "message": f"Bad arguments: {error}"}

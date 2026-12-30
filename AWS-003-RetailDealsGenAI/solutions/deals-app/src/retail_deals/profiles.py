"""Module 02: customer profiles from basket history.

A profile is a short summary of what a customer buys, when and where. It holds no name, no
contact data and no location: only ids, counts and shares. This is the only customer data the
model ever sees (Module 03), and even then without the customer id.
"""
from collections import Counter

NEW_CUSTOMER_VISITS = 3       # fewer visits than this: "new", use the store's popular items
COFFEE_REGULAR_SHARE = 0.6    # coffee share of units at or above this, with 8+ visits
DEAL_SEEKER_RATE = 0.3        # share of baskets with a deal line at or above this


def hour_band(hour):
    if hour < 11:
        return "morning"
    if hour < 17:
        return "midday"
    return "evening"


def build_profile(customer_id, world):
    """Return one customer's profile as a dict.

    Keys: customer_id, home_store, visits, app_share, avg_items, avg_spend, top_categories
    (up to 3, most units first, ties by name), top_skus (up to 5, same order), usual_time
    (the most common hour_band, ties: morning < midday < evening), deal_rate, segment.
    segment is "new" (< NEW_CUSTOMER_VISITS visits), else "coffee_regular", else
    "deal_seeker", else "mixed".
    """
    c = world.customers[customer_id]
    mine = world.baskets_of(customer_id)
    visits = len(mine)
    cats, skus, bands = Counter(), Counter(), Counter()
    units = spend = deals = app = 0
    for b in mine:
        bands[hour_band(b["hour"])] += 1
        app += b["channel"] == "app"
        deals += any(ln["rule_id"] for ln in b["lines"])
        for ln in b["lines"]:
            cats[world.skus[ln["sku"]]["category"]] += ln["qty"]
            skus[ln["sku"]] += ln["qty"]
            units += ln["qty"]
            spend += ln["qty"] * ln["unit_price"] - ln["discount"]

    def top(counter, n):
        return [k for k, _ in sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))[:n]]

    order = ["morning", "midday", "evening"]
    usual = max(order, key=lambda b: (bands[b], -order.index(b))) if visits else None
    coffee_share = cats["coffee"] / units if units else 0.0
    deal_rate = deals / visits if visits else 0.0
    if visits < NEW_CUSTOMER_VISITS:
        segment = "new"
    elif coffee_share >= COFFEE_REGULAR_SHARE and visits >= 8:
        segment = "coffee_regular"
    elif deal_rate >= DEAL_SEEKER_RATE:
        segment = "deal_seeker"
    else:
        segment = "mixed"
    return {
        "customer_id": customer_id, "home_store": c["home_store"], "visits": visits,
        "app_share": round(app / visits, 2) if visits else 0.0,
        "avg_items": round(units / visits, 2) if visits else 0.0,
        "avg_spend": round(spend / visits, 2) if visits else 0.0,
        "top_categories": top(cats, 3), "top_skus": top(skus, 5),
        "usual_time": usual, "deal_rate": round(deal_rate, 2), "segment": segment,
    }


def build_all(world):
    """Profiles for every customer, by customer_id."""
    return {cid: build_profile(cid, world) for cid in sorted(world.customers)}


def for_model(profile):
    """The part of a profile the model may see: no customer id, no home store."""
    keep = ("segment", "visits", "avg_items", "top_categories", "usual_time", "deal_rate")
    return {k: profile[k] for k in keep}

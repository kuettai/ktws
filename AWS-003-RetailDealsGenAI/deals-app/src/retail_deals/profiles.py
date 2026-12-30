"""Module 02: customer profiles from basket history.

A profile is a short summary of what a customer buys, when and where. It holds no name, no
contact data and no location: only ids, counts and shares. This is the only customer data the
model ever sees (Module 03), and even then without the customer id.
"""
from collections import Counter  # noqa: F401  (you will need it)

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
    # TODO (Module 02 lab). Follow these steps:
    # 1. c = world.customers[customer_id]; baskets = world.baskets_of(customer_id); visits = len(baskets)
    # 2. Walk every basket and line. Count units per category and per sku (Counter), baskets per
    #    hour_band(b["hour"]), app baskets (b["channel"] == "app"), and deal baskets (any line
    #    with a non-empty "rule_id"). Spend per line = qty * unit_price - discount.
    # 3. Round app_share, avg_items, avg_spend, deal_rate to 2 places. With 0 visits they are 0.0
    #    and usual_time is None.
    # 4. coffee_regular needs coffee units / all units >= COFFEE_REGULAR_SHARE AND visits >= 8.
    # 5. Return exactly the keys in the docstring. Never add names, contact data or locations.
    raise NotImplementedError("Module 02: build_profile")


def build_all(world):
    """Profiles for every customer, by customer_id."""
    return {cid: build_profile(cid, world) for cid in sorted(world.customers)}


def for_model(profile):
    """The part of a profile the model may see: no customer id, no home store."""
    keep = ("segment", "visits", "avg_items", "top_categories", "usual_time", "deal_rate")
    return {k: profile[k] for k in keep}

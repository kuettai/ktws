"""M02: customer profiles."""
from retail_deals.profiles import build_all, build_profile, for_model, hour_band


def test_hour_bands():
    assert [hour_band(h) for h in (6, 10, 11, 16, 17, 23)] == \
        ["morning", "morning", "midday", "midday", "evening", "evening"]


def test_profile_keys_and_counts(world):
    cid = "C0001"
    p = build_profile(cid, world)
    assert set(p) == {"customer_id", "home_store", "visits", "app_share", "avg_items", "avg_spend",
                      "top_categories", "top_skus", "usual_time", "deal_rate", "segment"}
    assert p["visits"] == len(world.baskets_of(cid))
    assert len(p["top_categories"]) <= 3 and len(p["top_skus"]) <= 5
    assert 0 <= p["app_share"] <= 1


def test_top_skus_are_most_bought(world):
    cid = "C0002"
    units = {}
    for b in world.baskets_of(cid):
        for ln in b["lines"]:
            units[ln["sku"]] = units.get(ln["sku"], 0) + ln["qty"]
    expected = sorted(units, key=lambda s: (-units[s], s))[:5]
    assert build_profile(cid, world)["top_skus"] == expected


def test_segments_cover_the_habits(world):
    profiles = build_all(world)
    segs = {p["segment"] for p in profiles.values()}
    assert {"coffee_regular", "mixed", "new"} <= segs
    regulars = [p for p in profiles.values() if p["segment"] == "coffee_regular"]
    assert all(p["top_categories"][0] == "coffee" for p in regulars)


def test_new_customer_has_safe_defaults(world):
    world.customers["CTEST"] = {"customer_id": "CTEST", "home_store": "S01", "habit": "mixed", "joined": "2026-12-27"}
    try:
        p = build_profile("CTEST", world)
        assert p["segment"] == "new" and p["visits"] == 0 and p["usual_time"] is None
    finally:
        del world.customers["CTEST"]


def test_model_sees_no_ids(world):
    m = for_model(build_profile("C0001", world))
    assert "customer_id" not in m and "home_store" not in m

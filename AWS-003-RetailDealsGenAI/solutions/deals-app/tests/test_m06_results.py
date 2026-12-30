"""M06: test vs control measurement."""
import copy

import pytest

from retail_deals import results
from retail_deals.data import World


def tiny_world():
    """Two test and two control stores, one basket each per period: easy to count by hand."""
    stores = {"T1": {"group": "test"}, "T2": {"group": "test"}, "C1": {"group": "control"}, "C2": {"group": "control"}}

    def basket(store, day, qty, price=2.0, cost=1.0, channel="till"):
        return {"basket_id": f"{store}{day}", "day": day, "hour": 9, "store_id": store, "customer_id": "",
                "channel": channel, "lines": [{"sku": "K1", "qty": qty, "unit_price": price, "unit_cost": cost,
                                               "discount": 0.0, "rule_id": ""}]}
    b = [basket("T1", "2026-01-01", 1), basket("T1", "2026-01-10", 3, channel="app"),
         basket("T2", "2026-01-01", 2), basket("T2", "2026-01-10", 3),
         basket("C1", "2026-01-01", 1), basket("C1", "2026-01-10", 2),
         basket("C2", "2026-01-01", 2), basket("C2", "2026-01-10", 2)]
    return World(stores, {}, {}, b, {}, {"pilot_start": "2026-01-05"}, {})


def test_hand_counted_effect():
    res = results.did(tiny_world())
    m = res["metrics"]["items_per_basket"]
    # test change: T1 +2, T2 +1 -> 1.5; control change: C1 +1, C2 0 -> 0.5; effect 1.0
    assert m["effect"] == pytest.approx(1.0)
    assert m["test_before"] == 1.5 and m["test_pilot"] == 3.0
    assert res["metrics"]["margin_per_basket"]["effect"] == pytest.approx(1.0)  # 1.00 margin per unit
    assert res["metrics"]["digital_share"]["effect"] == pytest.approx(0.5)


def test_generated_data_passes_both_lines(world):
    res = results.did(world)
    assert res["n_test"] == 20 and res["n_control"] == 20
    assert res["basket_lift_pass"] and res["margin_guard_pass"]


def test_no_effect_shows_no_basket_lift(gen, tmp_path):
    from retail_deals import data
    gen.write(*gen.generate(effect="none"), tmp_path)
    res = results.did(data.load(tmp_path))
    assert not res["basket_lift_pass"]
    assert abs(res["metrics"]["items_per_basket"]["effect"]) < 0.1


def test_margin_guard_catches_a_costly_pilot():
    w = tiny_world()
    w2 = copy.deepcopy(w)
    for b in w2.baskets:  # same items, but pilot baskets in test stores got 60% off
        if b["store_id"].startswith("T") and b["day"] >= "2026-01-05":
            for ln in b["lines"]:
                ln["discount"] = round(ln["qty"] * ln["unit_price"] * 0.6, 2)
    res = results.did(w2)
    assert res["metrics"]["margin_per_basket"]["effect"] < 0 and not res["margin_guard_pass"]


def test_results_page_is_static_and_says_synthetic(world):
    page = results.render_html(results.did(world))
    assert "Synthetic data" in page and "<script" not in page and "http" not in page.replace("http-equiv", "")

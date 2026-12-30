"""Rules used by more than one test file."""


def overstock_draft(sku, pct=20, cap=60, valid_to="2026-12-30T06:00"):
    """Scenario A: two coffees unlock pct% off the overstocked item at S01."""
    return {"store_id": "S01", "kind": "combo",
            "when": {"cart_has": [{"category": "coffee", "min_qty": 2}], "stock_gt": {"sku": sku, "value": 60}},
            "then": {"type": "percent_off", "sku": sku, "value": pct}, "cap": {"per_day": cap},
            "label": "Combo unlocked", "reason": "120 on hand, room for 60: 60 must go before delivery.",
            "valid_to": valid_to}

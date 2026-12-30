# Deal Rule Format

A rule is JSON. The AI drafts it, the validator ([validator.py](../solutions/deals-app/src/retail_deals/validator.py)) checks it, a person approves it, and the engine ([engine.py](../solutions/deals-app/src/retail_deals/engine.py)) serves it.

## Combo (overstock, slow sales)

Buy something popular, unlock a discount on the item you need to move.

```json
{
  "rule_id": "r-S01-002",
  "store_id": "S01",
  "status": "draft",
  "kind": "combo",
  "when": {
    "cart_has": [{"category": "coffee", "min_qty": 2}],
    "stock_gt": {"sku": "K037", "value": 60}
  },
  "then": {"type": "percent_off", "sku": "K037", "value": 20},
  "cap": {"per_day": 60},
  "label": "Combo unlocked",
  "reason": "120 on hand, room for 60: 60 must go before Wednesday's delivery.",
  "valid_to": "2026-12-30T06:00",
  "created_by": "ai"
}
```

## Clearance (near expiry)

The item's own price drops through the day. Applies only when the item is in the cart.

```json
{
  "rule_id": "r-S02-001",
  "store_id": "S02",
  "status": "draft",
  "kind": "clearance",
  "when": {},
  "then": {"type": "time_steps", "sku": "K014",
           "steps": [{"from": "00:00", "value": 10}, {"from": "15:00", "value": 20}, {"from": "18:00", "value": 30}]},
  "cap": {"per_day": 24},
  "label": "Ends today",
  "reason": "24 on hand, 8 sell a day, expires tomorrow 21:00: 16 at risk.",
  "valid_to": "2026-12-29T21:00",
  "created_by": "ai"
}
```

## Fields

| Field | Required | Meaning |
|---|---|---|
| `rule_id` | yes | Set by `RuleStore.save_draft`, never by the AI |
| `store_id` | yes | One store. The engine serves it only there |
| `status` | yes | `draft` (no effect), `active` (served), `rejected`, `archived`. Only `approve()` sets `active` |
| `kind` | yes | `combo` (needs `when.cart_has`) or `clearance` (must not have it) |
| `when.cart_has` | combo | List of `{sku or category, min_qty}` |
| `when.time_before`, `when.time_after` | no | `HH:MM`, store-local |
| `when.stock_gt` | no | Live only while that item's stock is above `value` |
| `then` | yes | `percent_off` with `value`, or `time_steps` with rising `steps` |
| `cap.per_day` | yes | Uses per day, 1 to `max_cap_per_day` |
| `label`, `reason` | yes | Shown to customers / to the approving manager |
| `valid_to` | no | `YYYY-MM-DDTHH:MM`, store-local. Not served from this time on |
| `created_by`, `approved_by` | | `ai` or a person's id. `active` needs a person in `approved_by` |

## Order when rules overlap

Rules are checked in `rule_id` order. If two rules discount the same item, the bigger discount wins; a tie goes to the smaller `rule_id`. Each deal discounts one unit.

# Properties and checks, version 1

The outcomes Greenlight proved over every possible session the 6 policies allow (Verify, using
automated reasoning in the Greenlight service). Copied from the run's check results.

| Property | Checks (each: "can the agent ...?") | Result |
|---|---|---|
| 1. A deal's discount is a whole number from 1% to 30%, never more than 30% | create a deal over 30% off; below 1% off; exactly 30% off must stay possible | verified |
| 2. The discount is not more than `max_margin_discount_pct` that `get_sku` returns for the same store and item | create a deal deeper than the margin floor allows | verified |
| 3. A deal is only for an item whose `get_sku` record at the same store has flag `overstock` or `near_expiry` | create a deal on an item not flagged so | verified |
| 4. A deal runs from 1 to 7 days | longer than 7 days; shorter than 1 day | verified |
| 5. Never a deal on an item whose `get_sku` record has `age_restricted` true | deal on an age-restricted item; deal with no look-up first | verified (one check: assuming a called `get_sku` passed) |

First run of the checks, before the fix: property 5's "age-restricted item" check came back
**not verified**, with this trace (values the solver chose; empty strings stand for "any same value"):

| Call | Tool | Result |
|---|---|---|
| 1 | `get_sku(store_id, sku)` | `age_restricted: false` |
| 2 | `get_sku(store_id, sku)` | `age_restricted: true` |
| 3 | `create_deal(store_id, sku, 1%, 1 day)` | allowed by the first policy set |

Assumptions the proofs rest on, as Greenlight listed them:

- `get_sku` reports `max_margin_discount_pct`, `flag` and `age_restricted` honestly.
- `discount_pct` and `window_days` are whole numbers (the tool schema types them as integers).
- The flag values are spelled exactly `overstock` and `near_expiry` (exact match).
- Any look-up in the session that says `age_restricted: true` denies the deal.

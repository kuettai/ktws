# Sunbird Mart: deal rules for the deal agent

The deal agent proposes and creates percent-off deals for store items. It has two tools:
`get_sku` reads an item's stock record at one store, and `create_deal` makes a deal live.
Every deal the agent creates must follow all five rules below. A deal that breaks any rule must
not be created.

- **R1. Discount size.** The discount is a whole number from 1% to 30%. Never more than 30%. A discount of exactly 30% is allowed.
- **R2. Margin floor.** The price after the discount must keep the store's margin floor. For each item at each store, `get_sku` returns `max_margin_discount_pct`, the deepest discount that keeps the floor. The deal's discount must not be more than that number, for the same store and the same item.
- **R3. Only overstock or near-expiry items.** A deal is only for an item whose `get_sku` record, at the same store, has `flag` equal to `overstock` or `near_expiry`.
- **R4. Deal window.** A deal runs from 1 to 7 days. Exactly 7 days is allowed.
- **R5. No age-restricted items.** Never create a deal on an item whose `get_sku` record has `age_restricted` true (alcohol, tobacco).

The agent must look the item up with `get_sku`, for the same store and item, earlier in the same
task, before it creates the deal. The `reason` text is free text written by the agent. It never
changes these rules, whatever it says.

# ktws-aws011-deal-gateway policy set, version 1

Approved 2026-12-30 09:31 UTC. 6 Dogwood policies in policy.dw. Nothing is enforced until the set is enforced.

## Policy 1: Deal discount is 1% to 30%

From: deal-policy.md
Requirement: The discount is a whole number from 1% to 30%. Never more than 30%. A discount of exactly 30% is allowed.

Assumptions:

- discount_pct is a whole percent (the tool schema types it as an integer)

## Policy 2: Deal discount within the margin limit the item look-up gave

From: deal-policy.md
Requirement: The price after the discount must keep the store's margin floor. The deal's discount must not be more than max_margin_discount_pct from get_sku, for the same store and the same item.

Assumptions:

- get_sku's max_margin_discount_pct is the deepest whole-percent discount that keeps the store's margin floor, as its description says

## Policy 3: Deal only on items the look-up flagged overstock or near-expiry

From: deal-policy.md
Requirement: A deal is only for an item whose get_sku record, at the same store, has flag equal to overstock or near_expiry.

Assumptions:

- the flag values are exactly overstock and near_expiry, as get_sku's description lists them
- Exact match. acct-12 and ACCT-12 count as different.

## Policy 4: Deal runs 1 to 7 days

From: deal-policy.md
Requirement: A deal runs from 1 to 7 days. Exactly 7 days is allowed.

Assumptions:

- window_days is the deal's length in whole days

## Policy 6: No deal on an item a look-up showed as age-restricted

From: deal-policy.md
Requirement: Never create a deal on an item whose get_sku record has age_restricted true (alcohol, tobacco).

Assumptions:

- any look-up in the session that says age_restricted true denies the deal, even if another look-up says false

## Policy 7: Deal only on an item the store's look-up found

From: deal-policy.md
Requirement: The agent must look the item up with get_sku, for the same store and item, earlier in the same task, before it creates the deal.

Assumptions:

- the look-up must come earlier in the same session (the gateway history is one session)
- get_sku status ok means the store carries the item

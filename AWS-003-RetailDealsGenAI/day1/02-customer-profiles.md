# D1 M02: Customer Profiles (60m)

## Objectives
- Turn basket history into a short profile: what, when, how often, how deal-minded.
- Put customers into simple segments that a campaign can target.
- Decide what part of a profile a model may see.

## What a profile holds

```json
{
  "customer_id": "C0001", "home_store": "S38", "visits": 17,
  "app_share": 0.71, "avg_items": 3.53, "avg_spend": 7.45,
  "top_categories": ["coffee", "bakery", "drinks"],
  "top_skus": ["K003", "K004", "K006", "K001", "K002"],
  "usual_time": "morning", "deal_rate": 0.18, "segment": "mixed"
}
```

| Field | Used for |
|---|---|
| `top_categories`, `top_skus` | Home page candidates (M03) |
| `usual_time` | Which items to show at which hour |
| `segment` | Campaign targeting: `coffee_regular`, `deal_seeker`, `mixed`, `new` |
| `deal_rate` | Who responds to deals; who would buy anyway |
| `app_share` | Who to nudge toward the app |

No name, phone, email or address. No exact location. A profile is counts and shares.

## Pre-built
- `world.baskets_of(customer_id)` in `data.py`: one customer's baskets with their lines.
- `hour_band(hour)`: `morning` (before 11), `midday` (11-16), `evening` (17 on).
- `for_model(profile)`: the fields the model may see (no `customer_id`, no `home_store`).

## Steps

1. **Lab: `build_profile` with Kiro (30m).** In `deals-app/src/retail_deals/profiles.py`. Prompt Kiro with:

    > Complete the TODO in `build_profile` in `deals-app/src/retail_deals/profiles.py`. Follow the numbered comments and the docstring. Make `tests/test_m02_profiles.py` pass without changing the tests. Use only the standard library.

    Review, check:

    - Ties are broken the same way every time (`sorted(..., key=lambda kv: (-kv[1], kv[0]))`), so two runs give the same profile.
    - Spend subtracts the line's `discount`.
    - 0 visits gives 0.0 values and `usual_time` None, not a divide-by-zero.
    - The segment order is: `new`, then `coffee_regular`, then `deal_seeker`, then `mixed`.
    - The returned dict has exactly the keys in the docstring. Nothing personal was added.

    ```bash
    uv run pytest tests/test_m02_profiles.py
    ```

    ```powershell
    uv run pytest tests/test_m02_profiles.py
    ```

2. **Look at a few profiles (10m).**

    ```bash
    uv run retail-deals profile C0001
    uv run retail-deals profile C0042
    ```

    ```powershell
    uv run retail-deals profile C0001
    uv run retail-deals profile C0042
    ```

    Compare with `customers.csv`. Does the `habit` the generator used match the `segment` you computed? It should, mostly. Where it does not, why?

3. **Segments for a campaign (10m).** In a Python shell (`uv run python`):

    ```python
    from collections import Counter
    from retail_deals import data, profiles
    w = data.load()
    ps = profiles.build_all(w)
    Counter(p["segment"] for p in ps.values())
    [p["customer_id"] for p in ps.values() if p["segment"] == "coffee_regular" and p["app_share"] < 0.6][:10]
    ```

    ```text
    Counter({'mixed': 327, 'coffee_regular': 215, 'new': 47, 'deal_seeker': 11})
    ['C0102', 'C0205', 'C0405', 'C0554', 'C0560', 'C0600']
    ```

    The last line is a real campaign list: coffee regulars who pay at the till more often than the others (most coffee regulars use the app for about 70% of visits). A "2nd coffee 50% off in the app" offer is aimed at them.

4. **What the model may see (10m).** Read `for_model()`. Discuss why `customer_id` and `home_store` are left out, even though the model is in your own AWS account.

## Check
- `tests/test_m02_profiles.py`: all pass.
- `test_model_sees_no_ids` passes: the model's view has no ids.

## Discuss
- Which segment would you test first in a real pilot, and why?
- What would you need from the customer (consent) before using purchase history for offers?

# D2 M05: Nearby-Store Deals (45m)

## Objectives
- Show live deals at stores near the customer, nearest first.
- Treat location as sensitive: ask first, round it, never store it, never send it to a model.

## Privacy rules for location

| Rule | Where in code |
|---|---|
| The app sends a location only when the customer turns it on | App side (not in this repo) |
| The server rounds it to about 1 km **before** using it | `nearby.coarse()`: 2 decimal places |
| It is never stored or logged | `nearby_deals` keeps nothing; `server.py` logs method and path only |
| It never goes to the model | Nothing in `nearby.py` calls a model |
| The search radius is capped | 10 km at most |

## Steps

1. **Lab: `nearby_deals` with Kiro (20m).** In `deals-app/src/retail_deals/nearby.py`. Prompt Kiro with:

    > Complete the TODO in `nearby_deals` in `deals-app/src/retail_deals/nearby.py`. Follow the numbered comments and the docstring. Make `tests/test_m05_nearby.py` pass without changing the tests.

    Review, check:

    - `coarse()` is the **first** line, so the exact location is never used.
    - The radius is capped at 10 km.
    - Stores with no live deal are left out.
    - Sort is by distance, then `store_id`, so ties come out the same way every time.

    ```bash
    uv run pytest tests/test_m05_nearby.py
    ```

    ```powershell
    uv run pytest tests/test_m05_nearby.py
    ```

2. **Try it (10m).** S01 is near 10.13, 100.08 on the synthetic map.

    ```bash
    uv run retail-deals --now 2026-12-28T09:00 nearby --lat 10.13 --lon 100.07 --radius-km 8
    uv run retail-deals --now 2026-12-28T12:00 nearby --lat 10.13 --lon 100.07 --radius-km 8
    ```

    ```powershell
    uv run retail-deals --now 2026-12-28T09:00 nearby --lat 10.13 --lon 100.07 --radius-km 8
    uv run retail-deals --now 2026-12-28T12:00 nearby --lat 10.13 --lon 100.07 --radius-km 8
    ```

    At 09:00, S01 (about 0.7 km) and S03 show their seed deals. At 12:00 the S01 morning combo is over, so only S03 is left. If you approved a rule in M04, it shows here too.

3. **Why round to 1 km (10m).** Run `uv run python -c "from retail_deals.nearby import coarse; print(coarse(10.123456, 100.076543))"`. Discuss: 1 km is enough to pick stores. A 10 m location is enough to find someone's home.

## Check
- `tests/test_m05_nearby.py`: all pass.

## Discuss
- Nearby deals for a store that is not the customer's home store: good for the customer, but does it just move sales between your own stores?
- How would you show "deals near you" without asking for location at all? (The customer picks a store; the app remembers it.)

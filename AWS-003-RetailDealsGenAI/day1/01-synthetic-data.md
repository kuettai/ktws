# D1 M01: Synthetic Data (45m)

## Objectives
- Generate stores, SKUs, customers, baskets and stock with one command.
- Know why the data is synthetic and repeatable.
- Find the two scenarios you will use all day 2: overstock at S01, near expiry at S02.

## Why synthetic, why repeatable
- **No real customer data** ever enters this workshop. Ids are fake (`S01`, `K001`, `C0001`), and there are no names, phones, emails or home addresses.
- **Same seed, same files.** Tests check exact numbers, and everyone in the room sees the same data.
- **The edge cases are planted.** Real data may not have an overstock today. The generator makes sure it does.

## Steps

1. **Generate (5m).**

    ```bash
    python3 data/generate_data.py
    ```

    ```powershell
    py data/generate_data.py
    ```

    ```text
    {"stores": 40, "skus": 60, "customers": 600, "baskets": 38841, "basket_lines": 81465, "stock": 2400} -> .../data/out
    ```

2. **Look at the files (15m).** Open `data/out/` in Kiro. The columns are in [docs/data-dictionary.md](../docs/data-dictionary.md).

    | File | One row is | Watch for |
    |---|---|---|
    | `stores.csv` | A store | `group` is `test` or `control`, 20 each, picked at random |
    | `skus.csv` | An item | `cost` and `price`: the margin floor uses both |
    | `customers.csv` | A customer | Only `customer_id`, `home_store`, `habit`, `joined` |
    | `baskets.csv` | A visit | `channel` is `app` or `till`; walk-ins have no `customer_id` |
    | `basket_lines.csv` | An item in a basket | `discount` and `rule_id` are set only for deals in test stores during the pilot |
    | `stock.csv` | An item at a store today | `on_hand`, `room_units`, `expires`, `daily_sales` |
    | `manifest.json` | The run | `seed`, dates, `effect`, `scenarios` |

3. **Find the scenarios (10m).** `manifest.json` names them:

    ```json
    "scenarios": {
      "overstock":   {"store_id": "S01", "sku": "K037"},
      "near_expiry": {"store_id": "S02", "sku": "K014"}
    }
    ```

    Find their rows in `stock.csv`:

    - S01, K037 (a snack): 120 on hand, room for 60, sells 10 a day. 60 must go before the next delivery.
    - S02, K014 (a sandwich): 24 on hand, sells 8 a day, expires tomorrow. About 16 will be thrown away.

4. **The pilot effect is an input (10m).** Read the top of `data/generate_data.py`. From the pilot start day, test stores get a small change: more app use, and baskets that take a deal sometimes add one more item. The size comes from `--effect` (`none`, `small`, `medium`; default `medium`).

    > This matters in Module 06. Any "lift" you measure on this data is the number we typed in. The method is real; the result is not.

5. **Run the test (5m).**

    ```bash
    cd deals-app
    uv sync
    uv run pytest tests/test_m01_data.py
    ```

    ```powershell
    cd deals-app
    uv sync
    uv run pytest tests/test_m01_data.py
    ```

    Read the six tests. Each one guards a promise: same seed same files, 20 vs 20, no personal columns, both scenarios present, about 15% app share before the pilot, no deals in control stores.

## Check
- `6 passed`.
- You can say, without looking, what is wrong at S01 and at S02.

## Discuss
- Your real data: which edge cases would you plant in a synthetic copy?
- What could go wrong if the demo used a copy of real customer data instead?

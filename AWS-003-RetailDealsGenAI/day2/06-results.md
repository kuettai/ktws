# D2 M06: Results, Test vs Control (60m)

## Objectives
- Measure a pilot by comparing test stores with control stores, before and during the pilot.
- Set the pass lines **before** you look: basket lift above 0, margin per basket not lower.
- Read an interval, and know what a synthetic "lift" does and does not prove.

## The method: difference in differences

Comparing test stores before and after is not enough: December is busier than November in every store. So we take the change in test stores **minus** the change in control stores.

```text
effect = (test pilot - test before) - (control pilot - control before)
```

Done **per store**: each store gives one "change" number per metric. With 20 test and 20 control stores, the 95% interval is

```text
effect +- 1.96 x sqrt( var(test changes) / 20 + var(control changes) / 20 )
```

Per store, not per basket, because baskets in one store are alike. Counting 20,000 baskets as 20,000 separate facts makes the interval look far too narrow.

| Pass line | Rule | Why |
|---|---|---|
| Basket lift | Items per basket: interval **lower edge above 0** | We want more items per basket |
| Margin guard | Margin per basket: lower edge **above -1%** of control stores' before-period margin | Deals must not buy volume with margin |

## Steps

1. **Lab: the effect and interval with Kiro (20m).** In `deals-app/src/retail_deals/results.py`, inside `did()`. Prompt Kiro with:

    > Complete the TODO in `did()` in `deals-app/src/retail_deals/results.py`, using the method in the module docstring. Make `tests/test_m06_results.py` pass without changing the tests.

    Review, check:

    - The effect is test change **minus** control change, not the other way round.
    - The interval uses per-store changes (`changes["test"]`, `changes["control"]`), not baskets.
    - `test_hand_counted_effect` passes: a 4-store example you can check on paper.

    ```bash
    uv run pytest tests/test_m06_results.py
    uv run pytest                                # all labs together: all green
    ```

    ```powershell
    uv run pytest tests/test_m06_results.py
    uv run pytest                                # all labs together: all green
    ```

2. **Run the results (10m).**

    ```bash
    uv run retail-deals results --html results.html
    ```

    ```powershell
    uv run retail-deals results --html results.html
    ```

    ```text
    Items per basket               effect +0.173  (95%: +0.112 to +0.234)
    Spend per basket               effect +0.304  (95%: +0.148 to +0.461)
    Margin per basket              effect +0.157  (95%: +0.081 to +0.233)
    Digital share (app baskets)    effect +0.051  (95%: +0.039 to +0.063)
    basket lift: PASS | margin not lower: PASS
    ```

    Open `results.html` in a browser. Read the yellow box: it names the effect the generator put in.

3. **Change the input, watch the result (20m).** Generate data with each effect into its own folder, and run the results on each:

    ```bash
    python3 ../data/generate_data.py --effect none --out ../data/out-none
    uv run retail-deals --data-dir ../data/out-none results
    python3 ../data/generate_data.py --effect small --out ../data/out-small
    uv run retail-deals --data-dir ../data/out-small results
    ```

    ```powershell
    py ../data/generate_data.py --effect none --out ../data/out-none
    uv run retail-deals --data-dir ../data/out-none results
    py ../data/generate_data.py --effect small --out ../data/out-small
    uv run retail-deals --data-dir ../data/out-small results
    ```

    | `--effect` | Items per basket effect (95%) | Basket lift | Margin guard |
    |---|---|---|---|
    | `none` | -0.037 (-0.116 to +0.043) | NOT MET | NOT MET |
    | `small` | +0.053 (-0.018 to +0.125) | NOT MET | NOT MET |
    | `medium` (default) | +0.173 (+0.112 to +0.234) | PASS | PASS |

    Three lessons:

    - **`none`**: no effect was put in, and none is found. Good.
    - **`small`**: an effect was put in, but 20 vs 20 stores for 4 weeks cannot see it. "Not met" does not mean "no effect". A real pilot needs a power check (how many stores, how many weeks) before it starts.
    - **`none`, digital share**: the interval is just above 0 by chance. That is why you choose your **main** measure and pass lines before the pilot, and don't go looking afterwards.

4. **What this does not prove (10m).** Read the disclaimer on the page aloud. The method is what you would use in a real pilot. The numbers are ours.

## Check
- `uv run pytest` in `deals-app/` is all green.
- You can explain why "margin not lower" failed with `--effect none`, even though nothing got worse. (The interval is too wide to prove "not lower" within 1%.)

## Discuss
- Which stores would you pair for a real 20 vs 20 pilot, and on what (size, area, today's app share)?
- Digital share is the chain's goal (15% to 40%). Why is it not the basket-lift pass line?

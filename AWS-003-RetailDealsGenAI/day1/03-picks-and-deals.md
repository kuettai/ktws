# D1 M03: Home Page Picks and Checkout Deals (90m)

## Objectives
- Build a home page from three parts: picks for this customer, pushed items, locked combo teasers.
- Use Amazon Bedrock to rank a candidate list that code built, and check the answer in code.
- Run checkout deals with a pure rule engine, and see why the model never sets a price.

![Data flow, home page picks. Customer with history: 1, code builds the profile and up to 12 in-stock candidates; 2, Amazon Bedrock gets a summary with no ids and the candidates (sku and name); 3, it answers JSON picks and check_picks drops unknown skus and repeats and keeps why to 80 characters; 4, prices come from stock and the page shows 5 picks, up to 3 pushed clearance items and up to 2 combo teasers, source model; bad JSON or a model error gives the candidate order, source fallback. New customer: no model call; the store's popular items for this time band, source popular](../img/flow-1-home-picks.svg)

*Where the model sits on the home page: it ranks a list code built, and code checks the answer.*

## Two jobs, two tools

| | Home page picks | Checkout deals |
|---|---|---|
| Question | Which 5 items will this person like now? | What does this cart cost? |
| Wrong answer costs | A less useful tile | Money, trust, a complaint |
| Who decides | The model **ranks** a list code built; code checks it | Code only (`engine.py`) |
| Same input, same output? | Not needed | **Required** (tested 100 times) |

## How a home page is built (`picks.home_page`)

1. Code takes the customer's profile (M02). New customers get the store's popular items for this time of day, with no model call.
2. Code builds up to 12 **candidates**: the customer's own top items, then popular items in their top categories, then other popular items. Only items **in stock at this store**.
3. The model gets the profile summary (no ids) and the candidates, and answers JSON: `{"picks": [{"sku", "why"}]}`.
4. `check_picks` keeps only real candidates, drops repeats, cleans the "why" text, and fills any gap from the candidate list. Bad JSON or a model error: the candidate list is used as it is.
5. Prices come from stock data. The model never sends a price.
6. Pushed items (live **clearance** rules) and teasers (live **combo** rules) come from the engine.

## Steps

1. **Lab: `check_picks` with Kiro (25m).** In `deals-app/src/retail_deals/picks.py`. Prompt Kiro with:

    > Complete the TODO in `check_picks` in `deals-app/src/retail_deals/picks.py`. Follow the numbered comments and the docstring. Make the `check_picks` tests in `tests/test_m03_picks_and_deals.py` pass without changing the tests.

    Review, check:

    - A sku that is not in `candidate_skus` is dropped, even if it is a real item.
    - Repeats are dropped; order is the model's order.
    - "why" goes through `_clean()` (no `<`, `>` or line breaks, at most 80 characters).
    - No path raises an exception on bad model text.

    ```bash
    uv run pytest tests/test_m03_picks_and_deals.py
    ```

    ```powershell
    uv run pytest tests/test_m03_picks_and_deals.py
    ```

    The home page tests also need your M02 `build_profile`.

2. **Read how the tests talk to "the model" (10m).** Open `test_home_page_only_in_stock_items_and_model_order`. `ScriptedModel` returns a reply the test wrote, and records what it was sent. The test then checks two things you cannot see in a demo: every pick is in stock, and the model was never sent `C0001`.

3. **The home page with no AWS (10m).**

    ```bash
    uv run retail-deals --fake-model --now 2026-12-28T08:30 home --store S01 --customer C0001
    uv run retail-deals --fake-model --now 2026-12-28T08:30 home --store S01
    uv run retail-deals --fake-model --now 2026-12-28T12:00 home --store S01
    ```

    ```powershell
    uv run retail-deals --fake-model --now 2026-12-28T08:30 home --store S01 --customer C0001
    uv run retail-deals --fake-model --now 2026-12-28T08:30 home --store S01
    uv run retail-deals --fake-model --now 2026-12-28T12:00 home --store S01
    ```

    - With a customer: `"source": "fallback"` (the fake model does not rank, so the candidate order is used).
    - Without a customer: `"source": "popular"`.
    - At 08:30 there is a teaser "Buy 2 coffee, unlock 20% off Bakery 007". At 12:00 it is gone: the seed rule ends at 11:00.

4. **Checkout deals (20m).** Read `engine.py` top to bottom; it is short. Then:

    ```bash
    uv run retail-deals --now 2026-12-28T09:30 checkout --store S01 --cart K001=1
    uv run retail-deals --now 2026-12-28T09:30 checkout --store S01 --cart K001=2
    uv run retail-deals --now 2026-12-28T09:30 checkout --store S01 --cart K001=2,K007=1
    uv run retail-deals --now 2026-12-28T11:00 checkout --store S01 --cart K001=2,K007=1
    ```

    ```powershell
    uv run retail-deals --now 2026-12-28T09:30 checkout --store S01 --cart K001=1
    uv run retail-deals --now 2026-12-28T09:30 checkout --store S01 --cart K001=2
    uv run retail-deals --now 2026-12-28T09:30 checkout --store S01 --cart K001=2,K007=1
    uv run retail-deals --now 2026-12-28T11:00 checkout --store S01 --cart K001=2,K007=1
    ```

    | Cart | Expected |
    |---|---|
    | 1 coffee | No deal |
    | 2 coffees | `"status": "unlocked"`: the app says "add Bakery 007 for 20% off" |
    | 2 coffees + Bakery 007 | `"status": "applied"`, a `deal_price` below `unit_price` |
    | Same, at 11:00 | No deal: the rule says `time_before: 11:00` |

    Then read the tests that guard money: `test_same_cart_same_deal_100_times`, `test_draft_rule_never_gives_a_deal`, `test_other_store_rule_not_served`, `test_deal_gone_after_time_or_cap`.

5. **Optional: with Amazon Bedrock (15m).** Needs [model access](../prereqs.md#aws-profile-and-bedrock-model-access).

    ```bash
    export AWS_PROFILE=workshop
    uv run retail-deals --region <region> --model-id <model id> --now 2026-12-28T08:30 home --store S01 --customer C0001
    ```

    ```powershell
    $env:AWS_PROFILE = "workshop"
    uv run retail-deals --region <region> --model-id <model id> --now 2026-12-28T08:30 home --store S01 --customer C0001
    ```

    Expected: `"source": "model"` and a short "why" per pick. Run it three times: the order may change, the prices never do. Try a different `--customer`.

    Three real runs with `us.amazon.nova-lite-v1:0` in us-east-1 (picks as sku, price, why):

    ```text
    model [K003 1.42 "Morning coffee, liked."     K001 2.46 "Morning coffee, popular."  K011 1.75 "Morning bakery, liked."  K029 1.33 "Morning drink, liked."  K012 2.33 "Morning bakery, popular."]
    model [K003 1.42 "Morning visit, coffee favorite."  K008 1.55 ...  K011 1.75 ...  K029 1.33 ...  K004 3.28 "Morning visit, coffee liked."]
    model [K001 2.46 "Frequent morning visitor, coffee preferred."  K008 1.55 ...  K011 1.75 ...  K029 1.33 ...  K012 2.33 ...]
    ```

    The model mixes in bakery and drinks that the fallback list (five coffees) did not show first. K003 is 1.42 in every run: the price comes from stock data.

    If you still see `"source": "fallback"`, read the line the app prints on stderr: `home page: model call failed, using candidate order (AccessDeniedException: ...)`. Usually it is model access, or the wrong credentials: Python uses `AWS_DEFAULT_PROFILE` before `AWS_PROFILE`, so if `AWS_DEFAULT_PROFILE` is set in your shell, set it to the same profile (or unset it).

## Check
- `tests/test_m03_picks_and_deals.py`: all pass.
- You can explain, in one sentence each, why the model ranks picks but does not touch the checkout.

## Discuss
- The model writes "why" text that customers read. What else would you check before showing it? (Tone, claims like "cheapest", health claims.)
- Would you cache the model's picks per customer per hour? What would that save, and what would it lose?

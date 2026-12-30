# Data Dictionary

All data is **synthetic**, made by [data/generate_data.py](../data/generate_data.py) into `data/out/`. Same seed and options give byte-identical files. Ids are fake. There are no names, contact details or home addresses.

## stores.csv

| Column | Type | Meaning |
|---|---|---|
| `store_id` | text | `S01` to `S40` |
| `name` | text | `Sunbird Mart S01 (synthetic)` |
| `group` | text | `test` (gets the new app features in the pilot) or `control`; 20 each, picked at random |
| `lat`, `lon` | number | A point on a made-up 20 km grid. Not a real place |
| `next_delivery` | date | Next stock delivery, 1-3 days after "today" |

## skus.csv

| Column | Type | Meaning |
|---|---|---|
| `sku` | text | `K001` to `K060` |
| `name` | text | Category and number, e.g. `Snacks 037` |
| `category` | text | `coffee`, `bakery`, `sandwich`, `ready_meal`, `drinks`, `snacks`, `dairy`, `household` |
| `cost`, `price` | number | Per unit. The margin floor uses both |
| `shelf_life_days` | int | 1 (coffee) to 720 (household) |

## customers.csv

| Column | Type | Meaning |
|---|---|---|
| `customer_id` | text | `C0001` to `C0600` |
| `home_store` | text | Where they shop most (85% of visits) |
| `habit` | text | The generator's input: `coffee_regular`, `mixed`, `occasional`. Profiles (M02) work out a `segment` from baskets; it should mostly agree |
| `joined` | date | When they joined the app |

## baskets.csv

| Column | Type | Meaning |
|---|---|---|
| `basket_id` | text | `B0000001` ... |
| `day`, `hour` | date, int | Store-local |
| `store_id` | text | |
| `customer_id` | text | Empty for walk-ins (no app, no loyalty scan) |
| `channel` | text | `app` (app-linked: counts toward digital share) or `till` |

## basket_lines.csv

| Column | Type | Meaning |
|---|---|---|
| `basket_id`, `sku`, `qty` | | |
| `unit_price`, `unit_cost` | number | At the time of sale |
| `discount` | number | Money off this line; 0 unless a deal was used |
| `rule_id` | text | `hist-<store>` for deals in test stores during the pilot; empty otherwise |

## stock.csv (today's stock)

| Column | Type | Meaning |
|---|---|---|
| `store_id`, `sku` | | |
| `on_hand` | int | Units in the store now |
| `room_units` | int | Shelf + storeroom space. `on_hand > room_units` is overstock |
| `expires` | date | Earliest expiry of what is on hand (21:00 that day) |
| `daily_sales` | number | Mean units a day, last 14 days |

## manifest.json

`seed`, `effect` and `effect_inputs` (the assumed pilot effect), `first_day`, `last_day`, `pilot_start`, `today`, `scenarios`, and row counts.

| Scenario | Store | SKU | Facts |
|---|---|---|---|
| Overstock | S01 | K037 (snack) | 120 on hand, room 60, sells 10 a day |
| Near expiry | S02 | K014 (sandwich) | 24 on hand, sells 8 a day, expires tomorrow |

## Config files (in `data/`, checked in)

| File | Holds |
|---|---|
| `guardrails.json` | `max_discount_pct` 40, `margin_floor_pct_above_cost` 5, `max_cap_per_day` 80, `blocked_categories` |
| `seed_rules.json` | Two approved rules: S01 morning combo (2 coffees before 11:00, 20% off K007) and S03 drink + snack |

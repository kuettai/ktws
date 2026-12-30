# Starter deals app

Your working copy for the labs. It is the [reference app](../solutions/deals-app/README.md) with five functions left as TODOs:

| Module | File (`src/retail_deals/`) | TODO | Tests that turn green |
|---|---|---|---|
| M02 | `profiles.py` | `build_profile` | `tests/test_m02_profiles.py` |
| M03 | `picks.py` | `check_picks` | `tests/test_m03_picks_and_deals.py` |
| M04 | `rules.py` | `RuleStore.approve` | `tests/test_m04_manager_ai.py` |
| M05 | `nearby.py` | `nearby_deals` | `tests/test_m05_nearby.py` |
| M06 | `results.py` | the effect and interval in `did` | `tests/test_m06_results.py` |

`uv run pytest` fails on purpose until all five are done. Do the labs in order: some later tests also use earlier labs (the M03 home page needs your M02 profiles). Run one module's tests at a time:

```bash
uv sync
uv run pytest tests/test_m01_data.py          # passes from the start
uv run pytest tests/test_m02_profiles.py      # passes after the M02 lab
```

```powershell
uv sync
uv run pytest tests/test_m01_data.py          # passes from the start
uv run pytest tests/test_m02_profiles.py      # passes after the M02 lab
```

Stuck? Compare with `../solutions/deals-app/src/retail_deals/`.

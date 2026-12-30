"""The data generator: same input, same rows; versions only go up."""
import copy
from datetime import date, timedelta

from hcd.mockgen import CBASE, DEFAULT_CONFIG, Mock
from hcd.tables import TABLES, key_cols, source_cols

ANCHOR = "2026-12-30"


def small_cfg():
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    cfg["scale"] = 0.1          # 200 / 100 rows a day
    cfg["history_days"] = 12
    return cfg


def state(cycles=0):
    return {"anchor": ANCHOR, "cycles": [{"k": k, "date": ANCHOR, "ts": "2026-12-30T04:00:00+00:00"}
                                         for k in range(1, cycles + 1)]}


def test_same_input_gives_the_same_rows():
    a = Mock(small_cfg(), state(2)).query("sales_txn", 0)
    b = Mock(small_cfg(), state(2)).query("sales_txn", 0)
    assert a == b and len(a) > 0


def test_rows_have_the_source_column_order():
    for t in TABLES:
        r = Mock(small_cfg(), state()).hist_row(t, 0, 0)
        assert len(r) == len(source_cols(t))
        assert r[-1] == "synthetic"


def test_live_changes_are_above_history_and_increase():
    m = Mock(small_cfg(), state(3))
    for t in TABLES:
        vs = [r[-3] for c in m.state["cycles"] for _, _, r in m.cycle_events(t, c)]
        assert vs == sorted(vs) and min(vs) >= CBASE


def test_query_returns_one_latest_row_per_key():
    m = Mock(small_cfg(), state(2))
    for t in TABLES:
        cols = [c for c, _ in source_cols(t)]
        idx = [cols.index(k) for k in key_cols(t)]
        rows = m.query(t, 0)
        keys = [tuple(r[i] for i in idx) for r in rows]
        assert len(keys) == len(set(keys))


def test_query_from_a_version_only_returns_newer_rows():
    m = Mock(small_cfg(), state(1))
    rows = m.query("stock_txn", CBASE)
    assert rows and all(r[-3] >= CBASE for r in rows)


def test_history_has_same_day_deletes():
    m = Mock(small_cfg(), state())
    assert any(r[-2] for r in m.history_day("sales_txn", 0))


def test_late_updates_hit_days_older_than_the_hot_window():
    m = Mock(small_cfg(), state(1))
    cutoff = date.fromisoformat(ANCHOR) - timedelta(days=m.hot_days - 1)
    days = [m.day(j) for j, i, r in m.cycle_events("sales_txn", m.state["cycles"][0])]
    assert any(d < cutoff for d in days)


def test_truth_matches_the_full_query():
    m = Mock(small_cfg(), state(2))
    t = "sales_txn"
    b = [c for c, _ in source_cols(t)].index(TABLES[t]["bdate"])
    live = {}
    for r in m.query(t, 0):
        if not r[-2]:
            live[r[b].isoformat()] = live.get(r[b].isoformat(), 0) + 1
    assert {d: v["live"] for d, v in m.truth(t).items() if v["live"]} == live

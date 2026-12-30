"""The design rules, one test each. No database, no AWS."""
from datetime import date, datetime, timezone

import pytest

from hcd.plan import (apply_merge, hot_from, latest_per_key, local_today, partition_day, partition_name,
                      partitions_to_move, pull_from)

KEY = ["invoice_no"]


def row(no, version, deleted=False, amount=1):
    return {"invoice_no": no, "version": version, "deleted": deleted, "amount": amount}


def test_hot_window_is_seven_days_including_today():
    assert hot_from(date(2026, 12, 30), 7) == date(2026, 12, 24)
    with pytest.raises(ValueError):
        hot_from(date(2026, 12, 30), 0)


def test_local_today_uses_the_offset():
    late_utc = datetime(2026, 12, 30, 17, 0, tzinfo=timezone.utc)     # 01:00 next day at +08:00
    assert local_today("+08:00", late_utc) == date(2026, 12, 31)
    assert local_today("+00:00", late_utc) == date(2026, 12, 30)
    with pytest.raises(ValueError):
        local_today("8")


def test_pull_starts_a_margin_below_the_watermark():
    assert pull_from(10_000, 2_000) == 8_000
    assert pull_from(500, 2_000) == 0


def test_partition_names_round_trip():
    name = partition_name("sales_txn", date(2026, 12, 30))
    assert name == "sales_txn_p20261230"
    assert partition_day(name) == date(2026, 12, 30)
    with pytest.raises(ValueError):
        partition_day("sales_txn_default")


def test_only_days_older_than_the_window_move_oldest_first():
    names = [partition_name("sales_txn", date(2026, 12, d)) for d in (31, 22, 30, 23, 24, 21)]
    # today 2026-12-30, 7 hot days: keep 24..30 (and the future 31), move 21, 22, 23
    assert partitions_to_move(names, date(2026, 12, 30), 7) == [
        "sales_txn_p20261221", "sales_txn_p20261222", "sales_txn_p20261223"]
    assert partitions_to_move(names, date(2026, 12, 20), 7) == []


def test_latest_version_per_key_inside_a_batch():
    out = latest_per_key([row(1, 5), row(1, 9), row(2, 3), row(1, 7)], KEY)
    assert sorted((r["invoice_no"], r["version"]) for r in out) == [(1, 9), (2, 3)]


def test_merge_keeps_the_higher_version_and_soft_deletes():
    target = {}
    assert apply_merge(target, [row(1, 10), row(2, 10)], KEY)["inserted"] == 2
    c = apply_merge(target, [row(1, 20, amount=5), row(2, 5, amount=99)], KEY)
    assert (c["updated"], c["unchanged"]) == (1, 1)
    assert target[(1,)]["amount"] == 5 and target[(2,)]["amount"] == 1     # lower version ignored
    c = apply_merge(target, [row(2, 30, deleted=True)], KEY)
    assert c["deleted"] == 1 and target[(2,)]["deleted"] is True           # the row stays


def test_replaying_the_same_rows_changes_nothing():
    target = {}
    batch = [row(1, 10), row(2, 11), row(1, 12)]
    apply_merge(target, batch, KEY)
    before = {k: dict(v) for k, v in target.items()}
    c = apply_merge(target, batch, KEY)
    assert c == {"inserted": 0, "updated": 0, "deleted": 0, "unchanged": 2}
    assert target == before

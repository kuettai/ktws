"""Small pure helpers: dates, the hot window, partition names, the pull window.

No database and no AWS here, so every rule of the design has a fast unit test.
"""
import re
from datetime import date, datetime, timedelta, timezone

PARTITION = re.compile(r"^(?P<table>[a-z_]+)_p(?P<day>\d{8})$")


def parse_tz(offset: str) -> timezone:
    """'+08:00' -> a fixed UTC offset. Business dates are local dates."""
    if not re.fullmatch(r"[+-]\d{2}:\d{2}", offset):
        raise ValueError(f"bad UTC offset {offset!r}, expected like +08:00")
    sign = 1 if offset[0] == "+" else -1
    hh, mm = int(offset[1:3]), int(offset[4:6])
    return timezone(sign * timedelta(hours=hh, minutes=mm))


def local_today(offset: str, now: datetime | None = None) -> date:
    return (now or datetime.now(timezone.utc)).astimezone(parse_tz(offset)).date()


def hot_from(today: date, hot_days: int) -> date:
    """First business date kept in Aurora. hot_days=7 keeps today-6 .. today (7 days);
    anything older (T-7 and before) belongs in the lake."""
    if hot_days < 1:
        raise ValueError("hot_days must be at least 1")
    return today - timedelta(days=hot_days - 1)


def pull_from(watermark: int, margin: int) -> int:
    """Where the next pull starts. We ask again for a margin below the highest version we
    committed, because a source can commit versions slightly out of order. The MERGE makes
    the overlap harmless: a row we already have is 'unchanged'."""
    # TODO M01 (lab step 4): watermark minus margin, never below 0.
    raise NotImplementedError("TODO M01: pull_from")


def partition_name(table: str, d: date) -> str:
    """One partition per business day: sales_txn_p20261230."""
    return f"{table}_p{d:%Y%m%d}"


def partition_day(name: str) -> date:
    m = PARTITION.match(name)
    if not m:
        raise ValueError(f"not a day partition: {name!r}")
    return datetime.strptime(m["day"], "%Y%m%d").date()


def partitions_to_move(names: list[str], today: date, hot_days: int) -> list[str]:
    """Day partitions older than the hot window, oldest first. The Glue job moves exactly
    these; a partition inside the window is never touched."""
    # TODO M03 (lab step 2): use hot_from() and partition_day(). Keep only days BEFORE
    # the first hot day, and return them oldest first.
    raise NotImplementedError("TODO M03: partitions_to_move")


def latest_per_key(rows: list[dict], key: list[str]) -> list[dict]:
    """Keep the highest version of each key inside one batch (a page can hold an insert
    and then its update). This is what DISTINCT ON (...) ORDER BY version DESC does in SQL."""
    # TODO M01 (lab step 4): a dict from the key tuple to the row with the highest version.
    raise NotImplementedError("TODO M01: latest_per_key")


def apply_merge(target: dict[tuple, dict], rows: list[dict], key: list[str]) -> dict[str, int]:
    """The MERGE rule in plain Python (the SQL in sql.py does the same):
    a new key is inserted; a known key is replaced ONLY by a higher version;
    a delete is a version with deleted=True (soft delete, the row stays).
    Running it twice with the same rows changes nothing."""
    counts = {"inserted": 0, "updated": 0, "deleted": 0, "unchanged": 0}
    for r in latest_per_key(rows, key):
        k = tuple(r[c] for c in key)
        old = target.get(k)
        if old is None:
            target[k] = dict(r)
            counts["deleted" if r["deleted"] else "inserted"] += 1
        elif r["version"] > old["version"]:
            target[k] = dict(r)
            counts["deleted" if r["deleted"] else "updated"] += 1
        else:
            counts["unchanged"] += 1
    return counts

"""Data generator behind the mock provider. SYNTHETIC data only.

Every row is a pure function of (seed, table, day j, row i, version tag), so the same
config and the same mock state always give the same rows. No random module, no clock.

Version numbers (one counter per table) only go up with time:
  history row (j, i), never changed:   j*VSTEP + i
  history row changed the same day:    j*VSTEP + CHANGED + i
  live cycle k, event n:               CBASE + k*KSTEP + n
so a live change is always above any history version.

History (days 0 .. history_days-1; the last one is the anchor day, "today"):
  i % 100 == 3   deleted the same day (a delete is the row's last version, deleted=true)
  i % 10 == 7    updated the same day
Live cycle k (the stream of changes):
  inserts        new keys on the cycle's business date
  updates        keys in the hot window (the last hot_days days)
  deletes        keys with i % 100 in 10..14, each deleted at most once
  late_updates   keys older than the hot window: a late change to a row already in the lake
"""
from datetime import date, datetime, timedelta
from decimal import Decimal

from .plan import parse_tz
from .tables import TABLES, source_cols

VSTEP = 10_000_000
CHANGED = 5_000_000
CBASE = 10_000 * VSTEP
KSTEP = 1_000_000
M64 = (1 << 64) - 1
TABLE_NO = {"sales_txn": 1, "stock_txn": 2}

DEFAULT_CONFIG = {
    "seed": 7,
    "history_days": 30,      # days of history, ending today
    "page_rows": 10_000,     # rows per result page
    "job_seconds": 2,        # how long a submitted job stays RUNNING
    "scale": 1.0,            # multiplies every row count below
    "tables": {
        "sales_txn": {"rows_per_day": 2000, "inserts": 60, "updates": 20, "deletes": 5,
                      "late_updates": 2, "margin": 2000},
        "stock_txn": {"rows_per_day": 1000, "inserts": 30, "updates": 10, "deletes": 3,
                      "late_updates": 1, "margin": 1000},
    },
}


def _h(*xs):
    """A small, stable 64-bit hash (same result on every machine and Python version)."""
    x = 0xCBF29CE484222325
    for v in xs:
        x = ((x ^ (v & M64)) * 0x100000001B3) & M64
        x ^= x >> 29
    x = (x * 0xBF58476D1CE4E5B9) & M64
    return x ^ (x >> 31)


class Mock:
    def __init__(self, cfg, state, hot_days=7, tz="+08:00"):
        self.seed = int(cfg["seed"])
        self.scale = float(cfg.get("scale", 1.0))
        self.days = int(cfg["history_days"])
        self.tcfg = cfg["tables"]
        self.hot_days = int(hot_days)
        self.state = state
        self.tz = parse_tz(tz)
        self.anchor = date.fromisoformat(state["anchor"])
        self.epoch = self.anchor - timedelta(days=self.days - 1)

    # ---- sizes and days ---------------------------------------------------
    def n(self, t, what):
        return max(1, int(self.tcfg[t][what] * self.scale))

    def day(self, j):
        return self.epoch + timedelta(days=j)

    def j_of(self, d):
        return (d - self.epoch).days

    # ---- one row ----------------------------------------------------------
    def row(self, t, j, i, tag, version, deleted, changed_at):
        """Business columns + version, deleted, data_class (the source column order)."""
        h = _h(self.seed, TABLE_NO[t], j, i)         # stable per key
        p = _h(self.seed, TABLE_NO[t], j, i, tag)    # changes per version
        d = self.day(j)
        no = (j + 1) * VSTEP + i
        qty = Decimal(1 + p % 4000).scaleb(-2)
        if t == "sales_txn":
            amount = Decimal((p >> 16) % 1_000_000 - 100_000).scaleb(-2)   # returns are negative
            biz = (100, no, 1 + h % 9, d, f"S{1 + h % 40:03d}", f"SKU{h % 3000:05d}", qty, amount,
                   "USD" if h % 10 == 0 else "SGD", changed_at)
        else:
            biz = (100, f"W{1 + h % 6:02d}", no, 1 + h % 20, d, f"SKU{h % 3000:05d}",
                   (10, 20, 30, 40)[h % 4], qty, changed_at)
        return biz + (version, deleted, "synthetic")

    def hist_row(self, t, j, i):
        n = self.n(t, "rows_per_day")
        start = datetime.combine(self.day(j), datetime.min.time(), self.tz) + timedelta(hours=8)
        ts = start + timedelta(seconds=i * 36000 / n)          # 08:00 to 18:00 local
        if i % 100 == 3:
            return self.row(t, j, i, 1, j * VSTEP + CHANGED + i, True, ts + timedelta(hours=3))
        if i % 10 == 7:
            return self.row(t, j, i, 1, j * VSTEP + CHANGED + i, False, ts + timedelta(hours=3))
        return self.row(t, j, i, 0, j * VSTEP + i, False, ts)

    def history_day(self, t, j):
        """History rows of day j, without live changes (used to seed the lake)."""
        return [self.hist_row(t, j, i) for i in range(self.n(t, "rows_per_day"))]

    def max_history_version_before(self, t, d):
        """Highest history version of the days before date d: the puller's first watermark
        when everything before d is already in the lake."""
        j = self.j_of(d) - 1
        if j < 0:
            return 0
        n = self.n(t, "rows_per_day")
        changed = [i for i in range(n) if i % 100 == 3 or i % 10 == 7]
        return j * VSTEP + CHANGED + max(changed) if changed else j * VSTEP + n - 1

    # ---- live cycles ------------------------------------------------------
    def cycle_events(self, t, c):
        """Yield (j, i, row) for live cycle c = {"k", "date", "ts"}."""
        k = int(c["k"])
        cj = self.j_of(date.fromisoformat(c["date"]))
        ts0 = datetime.fromisoformat(c["ts"])
        n_rows = self.n(t, "rows_per_day")
        last = self.days - 1
        hot_lo, hot_hi = max(0, cj - (self.hot_days - 1)), min(last, cj)
        cold_hi = min(last, cj - self.hot_days)
        seq = 0

        def ev(j, i, tag, deleted):
            nonlocal seq
            r = self.row(t, j, i, tag, CBASE + k * KSTEP + seq, deleted, ts0 + timedelta(milliseconds=seq))
            seq += 1
            return j, i, r

        for x in range(self.n(t, "inserts")):
            yield ev(cj, n_rows + (k - 1) * self.n(t, "inserts") + x, 0, False)
        if hot_hi >= hot_lo:
            span = hot_hi - hot_lo + 1
            for x in range(self.n(t, "updates")):
                hh = _h(self.seed, TABLE_NO[t], k, x, 11)
                i = hh % n_rows
                if i % 100 == 3 or 10 <= i % 100 <= 14:        # keep off the delete classes
                    i = (i // 100) * 100 + 20 + i % 10
                    if i >= n_rows:
                        i -= 100
                yield ev(hot_lo + (hh >> 20) % span, i, 100 + k, False)
            for x in range(self.n(t, "deletes")):
                cidx = (k - 1) * self.n(t, "deletes") + x
                i = 100 * (cidx // 5) + 10 + cidx % 5
                if i >= n_rows:
                    break
                hh = _h(self.seed, TABLE_NO[t], k, x, 13)
                yield ev(hot_lo + hh % span, i, 0 if i % 10 != 7 else 1, True)
        if cold_hi >= 0:
            for x in range(self.n(t, "late_updates")):
                hh = _h(self.seed, TABLE_NO[t], k, x, 17)
                i = 100 * (hh % max(1, n_rows // 100)) + 50 + (hh >> 8) % 10
                if i >= n_rows:
                    i = max(0, i - 100)
                yield ev((hh >> 24) % (cold_hi + 1), i, 500 + k, False)

    # ---- what a submitted job returns ---------------------------------------
    def query(self, t, from_version):
        """The latest version of each key with version >= from_version, live AND deleted
        rows, ordered by version. This is what the provider puts in the result pages."""
        rows = {}
        n = self.n(t, "rows_per_day")
        for j in range(self.days):
            if j * VSTEP + CHANGED + n < from_version:      # the whole day is older
                continue
            for i in range(n):
                r = self.hist_row(t, j, i)
                if r[-3] >= from_version:
                    rows[(j, i)] = r
        for c in self.state.get("cycles", []):
            for j, i, r in self.cycle_events(t, c):
                if r[-3] >= from_version:
                    rows[(j, i)] = r
        return sorted(rows.values(), key=lambda r: r[-3])

    # ---- the expected answer ---------------------------------------------
    def truth(self, t):
        """Per business date: live rows, deleted rows and the sum of the measure over live
        rows (in cents). The checks compare the reader view with this."""
        cols = [c for c, _ in source_cols(t)]
        b, m = cols.index(TABLES[t]["bdate"]), cols.index(TABLES[t]["measure"])
        latest = {}
        for j in range(self.days):
            for i in range(self.n(t, "rows_per_day")):
                latest[(j, i)] = self.hist_row(t, j, i)
        for c in self.state.get("cycles", []):
            for j, i, r in self.cycle_events(t, c):
                latest[(j, i)] = r
        out = {}
        for r in latest.values():
            a = out.setdefault(r[b].isoformat(), {"live": 0, "deleted": 0, "sum_cents": 0})
            if r[-2]:
                a["deleted"] += 1
            else:
                a["live"] += 1
                a["sum_cents"] += int(r[m].scaleb(2))
        return out

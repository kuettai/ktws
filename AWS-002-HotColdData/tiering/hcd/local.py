"""Local lab: the whole hot/cold flow on your laptop, no AWS.

PostgreSQL 17 in Docker stands in for Aurora, a plain table lake.<t> stands in for the
S3 Tables history, and the mock provider keeps its state in ./.local-state/.

    uv run python -m hcd.local setup        # schema, watermark, lake seed, views
    uv run python -m hcd.local pull         # submit, poll, fetch, load (every table)
    uv run python -m hcd.local advance      # the provider makes one cycle of changes
    uv run python -m hcd.local tier-move    # move days older than the hot window to the lake
    uv run python -m hcd.local check        # compare the reader views with the expected answer
    uv run python -m hcd.local sql "SELECT tier, count(*) FROM rpt.sales_txn GROUP BY 1"
    uv run python -m hcd.local reset        # start over: drop the lab schemas and the provider state

Connection: HCD_PG_URL, default postgresql://postgres:workshop@127.0.0.1:55432/hcd
(the docker-compose.yml in the workshop folder).
"""
import argparse
import csv
import io
import json
import os
import shutil
import time
import uuid
from datetime import date, timedelta
from urllib.parse import urlparse

from .config import settings
from .lake import history_rows
from .plan import hot_from as hot_window_start
from .plan import local_today
from .provider import FileStore, Provider, csv_value
from .pull import abort, begin, load
from .sql import setup_statements, view_statements
from .tables import TABLES, all_cols
from .tier import move_table

DEFAULT_URL = "postgresql://postgres:workshop@127.0.0.1:55432/hcd"


def connect(url: str | None = None):
    import pg8000.native
    u = urlparse(url or os.environ.get("HCD_PG_URL", DEFAULT_URL))
    return pg8000.native.Connection(user=u.username, password=u.password, host=u.hostname or "127.0.0.1",
                                    port=u.port or 5432, database=(u.path or "/hcd").lstrip("/"))


STATE_DIR = ".local-state"


def provider(cfg, state_dir=STATE_DIR):
    return Provider(FileStore(state_dir), cfg["mock"], cfg["hot_days"], cfg["tz"])


def seed_boundary(cfg, anchor: date) -> date:
    """First day left in Aurora by the seed: the hot window plus a few extra old days."""
    return hot_window_start(anchor, cfg["hot_days"]) - timedelta(days=cfg["seed_extra_hot_days"])


def copy_rows(conn, table_sql: str, cols: list[str], rows) -> None:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    for r in rows:
        w.writerow([csv_value(v) for v in r])
    conn.run(f"COPY {table_sql} ({', '.join(cols)}) FROM STDIN WITH (FORMAT csv)",
             stream=io.BytesIO(buf.getvalue().encode()))


def cmd_setup(conn, cfg, prov, anchor=None):
    st = prov.init(anchor=anchor)["state"]
    m = prov.mock(st)
    boundary = seed_boundary(cfg, date.fromisoformat(st["anchor"]))
    for s in setup_statements(aurora=False):
        conn.run(s)
    for t in TABLES:
        if conn.run("SELECT 1 FROM etl.watermark WHERE table_name = :t", t=t):
            continue
        conn.run("INSERT INTO etl.watermark (table_name, last_version, hot_from) VALUES (:t, :w, :h)",
                 t=t, w=m.max_history_version_before(t, boundary), h=boundary)
        rows = history_rows(m, t, boundary)
        copy_rows(conn, f"lake.{t}", [c for c, _ in all_cols(t)], rows)
        print(f"lake {t}: {len(rows)} history rows before {boundary}")
    hf = conn.run("SELECT min(hot_from) FROM etl.watermark")[0][0]
    for s in view_statements(hf):
        conn.run(s)
    print(f"setup done: anchor {st['anchor']}, Aurora holds from {hf}")


def pull_table(conn, cfg, prov, t, replay_from=None):
    run_id = f"local-{uuid.uuid4().hex[:8]}"
    b = begin(conn, t, run_id, cfg, replay_from)
    if not b["acquired"]:
        print(f"{t}: skipped, another run holds the lock")
        return None
    try:
        job_id = prov.submit(t, b["from_version"])["job_id"]
        while prov.status(job_id)["status"] != "FINISHED":   # poll, like the Step Functions loop
            time.sleep(0.5)
        job = prov.fetch(job_id)
        pages = (io.BytesIO(prov.store.get(p["key"])) for p in job["pages"])
        return load(conn, t, run_id, job, pages, cfg)
    except Exception as e:
        abort(conn, t, run_id, type(e).__name__)
        raise


def cmd_check(conn, prov) -> bool:
    """Per business date: live rows and the sum of the measure, view vs expected answer."""
    m = prov.mock()
    ok = True
    for t, spec in TABLES.items():
        truth = m.truth(t)
        b, ms = spec["bdate"], spec["measure"]
        got = {r[0].isoformat(): (r[1], int(r[2] or 0)) for r in conn.run(
            f"SELECT {b}, count(*), sum({ms} * 100) FROM rpt.{t} GROUP BY 1")}
        late = conn.run(f"SELECT count(*) FROM etl.{t}_late")[0][0]
        bad = [d for d, v in truth.items() if got.get(d, (0, 0))[0] != v["live"]
               or (late == 0 and got.get(d, (0, 0))[1] != v["sum_cents"])]
        tiers = dict(conn.run(f"SELECT tier, count(*) FROM rpt.{t} GROUP BY 1"))
        print(f"{t}: {len(truth)} days, tiers {tiers}, late changes waiting {late}, "
              f"{'OK' if not bad else 'MISMATCH on ' + ', '.join(sorted(bad)[:5])}")
        ok = ok and not bad
    return ok


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["setup", "pull", "advance", "tier-move", "check", "sql", "reset"])
    ap.add_argument("query", nargs="?", help="SQL for the sql command (read only)")
    ap.add_argument("--today", help="pretend today is this date (tier-move), e.g. 2026-12-31")
    ap.add_argument("--anchor", help="setup: the provider's 'today' (default: real today)")
    ap.add_argument("--replay-from", type=int, help="pull: start at this version instead of watermark - margin")
    a = ap.parse_args(argv)
    cfg = settings()
    prov = provider(cfg)
    conn = connect()
    try:
        if a.command == "reset":
            # local lab only: the URL is the Docker database (HCD_PG_URL), never Aurora
            conn.run("DROP SCHEMA IF EXISTS hot, etl, rpt, lake CASCADE")
            shutil.rmtree(STATE_DIR, ignore_errors=True)
            print("local lab reset: schemas hot, etl, rpt, lake dropped; provider state removed")
        elif a.command == "setup":
            cmd_setup(conn, cfg, prov, a.anchor)
        elif a.command == "pull":
            for t in TABLES:
                pull_table(conn, cfg, prov, t, a.replay_from)
        elif a.command == "advance":
            print(json.dumps(prov.advance()))
        elif a.command == "tier-move":
            today = date.fromisoformat(a.today) if a.today else local_today(cfg["tz"])
            run_id = f"local-tier-{uuid.uuid4().hex[:8]}"
            for t in TABLES:
                print(json.dumps(move_table(conn, t, today, cfg["hot_days"], run_id), default=str))
        elif a.command == "check":
            raise SystemExit(0 if cmd_check(conn, prov) else 1)
        elif a.command == "sql":
            if not a.query:
                raise SystemExit("give the SQL as one argument")
            conn.run("START TRANSACTION READ ONLY")
            try:
                rows = conn.run(a.query)
                cols = [c["name"] for c in conn.columns] if conn.columns else []
            finally:
                conn.run("ROLLBACK")
            print(" | ".join(cols))
            for r in rows:
                print(" | ".join(str(v) for v in r))
    finally:
        conn.close()


if __name__ == "__main__":
    main()

"""The whole flow on a real PostgreSQL 17 (the local lab). Skipped unless HCD_PG_URL is set:

    docker compose up -d                  # from the workshop folder
    HCD_PG_URL=postgresql://postgres:workshop@127.0.0.1:55432/hcd uv run pytest

The tests run in their own database, hcd_test, made on the same server.
"""
import copy
import os
from datetime import timedelta
from urllib.parse import urlparse, urlunparse

import pytest

from hcd import local
from hcd.config import settings
from hcd.mockgen import Mock
from hcd.provider import FileStore, Provider
from hcd.pull import begin
from hcd.tables import TABLES
from hcd.tier import move_table

pytestmark = pytest.mark.skipif(not os.environ.get("HCD_PG_URL"), reason="set HCD_PG_URL to run on PostgreSQL")


@pytest.fixture
def lab(tmp_path):
    cfg = settings()
    cfg["mock"] = copy.deepcopy(cfg["mock"])
    cfg["mock"].update(scale=0.1, history_days=14, job_seconds=0)
    # The tests use their own database, hcd_test, so the lab database (hcd) keeps the state
    # the guides build up from M02 to M04.
    admin = local.connect()
    if not admin.run("SELECT 1 FROM pg_database WHERE datname = 'hcd_test'"):
        admin.run("CREATE DATABASE hcd_test")
    admin.close()
    u = urlparse(os.environ["HCD_PG_URL"])
    conn = local.connect(urlunparse(u._replace(path="/hcd_test")))
    conn.run("DROP SCHEMA IF EXISTS hot, etl, rpt, lake CASCADE")
    prov = Provider(FileStore(tmp_path), cfg["mock"], cfg["hot_days"], cfg["tz"])
    local.cmd_setup(conn, cfg, prov)
    yield conn, cfg, prov
    conn.close()


def pull_all(conn, cfg, prov, **kw):
    return {t: local.pull_table(conn, cfg, prov, t, **kw) for t in TABLES}


def hot_from(conn, t):
    return conn.run("SELECT hot_from FROM etl.watermark WHERE table_name = :t", t=t)[0][0]


def test_initial_load_then_the_views_match_the_truth(lab):
    conn, cfg, prov = lab
    res = pull_all(conn, cfg, prov)
    assert all(r["rows_read"] > 0 and r["inserted"] > 0 for r in res.values())
    assert local.cmd_check(conn, prov)


def test_a_replay_changes_nothing(lab):
    conn, cfg, prov = lab
    pull_all(conn, cfg, prov)
    before = conn.run("SELECT count(*), sum(version) FROM hot.sales_txn")[0]
    r = local.pull_table(conn, cfg, prov, "sales_txn", replay_from=0)
    assert r["inserted"] == r["updated"] == r["deleted"] == 0
    assert conn.run("SELECT count(*), sum(version) FROM hot.sales_txn")[0] == before


def test_changes_flow_in_and_deletes_are_soft(lab):
    conn, cfg, prov = lab
    pull_all(conn, cfg, prov)
    prov.advance()
    r = pull_all(conn, cfg, prov)["sales_txn"]
    assert r["inserted"] > 0 and r["updated"] > 0 and r["deleted"] > 0
    assert r["unchanged"] > 0                     # the margin re-read rows we already had
    assert conn.run("SELECT count(*) FROM hot.sales_txn WHERE deleted AND deleted_at IS NOT NULL")[0][0] > 0
    assert local.cmd_check(conn, prov)


def test_one_run_per_table(lab):
    conn, cfg, _ = lab
    assert begin(conn, "sales_txn", "run-a", cfg)["acquired"] is True
    assert begin(conn, "sales_txn", "run-b", cfg)["acquired"] is False


def test_tier_move_then_views_still_match_and_a_rerun_is_a_no_op(lab):
    conn, cfg, prov = lab
    pull_all(conn, cfg, prov)
    prov.advance()
    pull_all(conn, cfg, prov)
    m = Mock(cfg["mock"], prov.state(), cfg["hot_days"], cfg["tz"])
    today = m.anchor
    before = {t: hot_from(conn, t) for t in TABLES}
    for t in TABLES:
        r = move_table(conn, t, today, cfg["hot_days"], "tier-1")
        assert r["status"] == "ok" and len(r["moved"]) == 2          # the 2 extra seed days
        assert all(x["rows"] == x["verified"] for x in r["moved"])
        assert hot_from(conn, t) == before[t] + timedelta(days=2)
    assert all(conn.run(f"SELECT count(*) FROM etl.{t}_late")[0][0] == 0 for t in TABLES)
    assert local.cmd_check(conn, prov)                                 # sums too: late rows applied
    again = move_table(conn, "sales_txn", today, cfg["hot_days"], "tier-2")
    assert again["moved"] == [] and again["late_applied"] == 0

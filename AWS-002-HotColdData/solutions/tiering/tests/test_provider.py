"""The mock provider's API: submit, poll, fetch pages."""
import copy
import csv
import gzip
import io

import pytest

from hcd.mockgen import DEFAULT_CONFIG
from hcd.provider import FileStore, MemoryStore, Provider


class Clock:
    def __init__(self):
        self.now = 1_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def setup():
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    cfg.update(scale=0.1, history_days=10, page_rows=500, job_seconds=5)
    clock = Clock()
    p = Provider(MemoryStore(), cfg, clock=clock)
    p.init(anchor="2026-12-30")
    return p, clock


def test_init_is_kept_unless_forced(setup):
    p, _ = setup
    assert p.init(anchor="2027-01-01")["created"] is False
    assert p.state()["anchor"] == "2026-12-30"
    assert p.init(anchor="2027-01-01", force=True)["created"] is True


def test_a_job_runs_then_finishes(setup):
    p, clock = setup
    job = p.submit("sales_txn", 0)["job_id"]
    assert p.status(job)["status"] == "RUNNING"
    with pytest.raises(RuntimeError):
        p.fetch(job)
    clock.now += 5
    assert p.status(job)["status"] == "FINISHED"


def test_pages_hold_at_most_page_rows(setup):
    p, clock = setup
    job = p.submit("sales_txn", 0)["job_id"]
    clock.now += 5
    res = p.fetch(job)
    assert len(res["pages"]) > 1
    assert all(pg["rows"] <= 500 for pg in res["pages"])
    assert sum(pg["rows"] for pg in res["pages"]) == res["rows"]
    first = list(csv.reader(io.StringIO(gzip.decompress(p.store.get(res["pages"][0]["key"])).decode())))
    assert len(first) == res["pages"][0]["rows"] and first[0][-1] == "synthetic"


def test_a_job_is_a_snapshot(setup):
    p, clock = setup
    job = p.submit("stock_txn", 0)["job_id"]
    p.advance()                                   # changes after submit are not in the job
    clock.now += 5
    assert p.fetch(job)["cycle"] == 0


def test_advance_makes_changes_newer_than_the_last_job(setup):
    p, clock = setup
    job = p.submit("sales_txn", 0)["job_id"]
    clock.now += 5
    top = p.fetch(job)["max_version"]
    p.advance()
    job2 = p.submit("sales_txn", top + 1)["job_id"]
    clock.now += 5
    assert p.fetch(job2)["rows"] > 0


def test_bad_input_is_refused(setup):
    p, _ = setup
    with pytest.raises(ValueError):
        p.submit("sales_txn; DROP TABLE x", 0)
    with pytest.raises(ValueError):
        p.status("../state")
    with pytest.raises(ValueError):
        p.handle({"action": "delete_everything"})


def test_file_store_keeps_state_between_runs(tmp_path):
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    Provider(FileStore(tmp_path), cfg).init(anchor="2026-12-30")
    assert Provider(FileStore(tmp_path), cfg).state()["anchor"] == "2026-12-30"
    with pytest.raises(ValueError):
        FileStore(tmp_path).get("../outside")

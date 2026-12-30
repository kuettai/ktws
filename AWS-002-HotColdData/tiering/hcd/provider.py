"""Mock data provider: an asynchronous query API like many ERP data services.
SYNTHETIC data only.

    submit(table, from_version) -> job_id     the job is a snapshot taken now
    status(job_id)               -> RUNNING | FINISHED
    fetch(job_id)                -> pages of at most page_rows rows (gzip CSV)

Plus two actions to drive the demo:
    init(anchor?)   create the state (anchor day = "today")
    advance()       add one live cycle of inserts, updates and deletes

The same class runs on your laptop (MemoryStore) and in Lambda (S3Store, see
handlers/provider_lambda.py).
"""
import csv
import gzip
import io
import json
import time
import uuid
from datetime import datetime, timezone

from .mockgen import Mock
from .plan import local_today
from .tables import check_table


class MemoryStore:
    """Objects in a dict: for tests and the local lab."""

    def __init__(self):
        self.objects: dict[str, bytes] = {}

    def put(self, key: str, body: bytes) -> None:
        self.objects[key] = body

    def get(self, key: str) -> bytes:
        if key not in self.objects:
            raise KeyError(key)
        return self.objects[key]


class FileStore:
    """Objects as files under one folder: the local lab keeps its state between commands."""

    def __init__(self, root):
        from pathlib import Path
        self.root = Path(root)

    def _path(self, key: str):
        if ".." in key.split("/"):
            raise ValueError("bad key")
        return self.root / key

    def put(self, key: str, body: bytes) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body)

    def get(self, key: str) -> bytes:
        p = self._path(key)
        if not p.exists():
            raise KeyError(key)
        return p.read_bytes()


def csv_value(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "t" if v else "f"
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return str(v)


def to_csv_gz(rows) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    for r in rows:
        w.writerow([csv_value(v) for v in r])
    return gzip.compress(buf.getvalue().encode())


class Provider:
    STATE = "mock/state.json"

    def __init__(self, store, cfg: dict, hot_days: int = 7, tz: str = "+08:00", clock=time.time):
        self.store, self.cfg, self.hot_days, self.tz, self.clock = store, cfg, hot_days, tz, clock

    def _json(self, key):
        return json.loads(self.store.get(key))

    def _put_json(self, key, obj):
        self.store.put(key, json.dumps(obj).encode())

    def state(self) -> dict:
        return self._json(self.STATE)

    def mock(self, state=None) -> Mock:
        return Mock(self.cfg, state or self.state(), self.hot_days, self.tz)

    def handle(self, event: dict) -> dict:
        """One entry point, so the Lambda and the local lab call it the same way."""
        actions = {"init": self.init, "advance": self.advance, "submit": self.submit,
                   "status": self.status, "fetch": self.fetch, "state": lambda **_: self.state()}
        a = event.get("action")
        if a not in actions:
            raise ValueError("unknown action")
        return actions[a](**{k: v for k, v in event.items() if k != "action"})

    def init(self, anchor: str | None = None, force: bool = False) -> dict:
        if not force:
            try:
                return {"created": False, "state": self.state()}
            except KeyError:
                pass
        st = {"anchor": anchor or local_today(self.tz).isoformat(), "cycles": [], "data_class": "synthetic"}
        self._put_json(self.STATE, st)
        return {"created": True, "state": st}

    def advance(self) -> dict:
        # shortcut: no optimistic locking on the state object; one caller at a time
        # (the puller's schedule). The Lambda adds S3 conditional writes for that.
        st = self.state()
        k = len(st["cycles"]) + 1
        day = max(local_today(self.tz).isoformat(), st["anchor"])
        st["cycles"].append({"k": k, "date": day, "ts": datetime.now(timezone.utc).isoformat()})
        self._put_json(self.STATE, st)
        m = self.mock(st)
        return {"cycle": k, "events": {t: sum(1 for _ in m.cycle_events(t, st["cycles"][-1]))
                                       for t in self.cfg["tables"]}}

    def submit(self, table: str, from_version: int) -> dict:
        t = check_table(table)
        st = self.state()
        rows = self.mock(st).query(t, int(from_version))
        job = f"{t}-{int(self.clock())}-{uuid.uuid4().hex[:8]}"
        size = int(self.cfg["page_rows"])
        pages = []
        for p in range(0, len(rows), size):
            key = f"mock/results/{job}/page-{len(pages) + 1:05d}.csv.gz"
            chunk = rows[p:p + size]
            self.store.put(key, to_csv_gz(chunk))
            pages.append({"key": key, "rows": len(chunk)})
        self._put_json(f"mock/jobs/{job}.json", {
            "job_id": job, "table": t, "from_version": int(from_version), "cycle": len(st["cycles"]),
            "rows": len(rows), "max_version": rows[-1][-3] if rows else None,
            "ready_at": self.clock() + float(self.cfg["job_seconds"]), "pages": pages})
        return {"job_id": job}

    def _job(self, job_id: str) -> dict:
        if not isinstance(job_id, str) or "/" in job_id:
            raise ValueError("bad job id")
        return self._json(f"mock/jobs/{job_id}.json")

    def status(self, job_id: str) -> dict:
        meta = self._job(job_id)
        return {"job_id": job_id, "status": "FINISHED" if self.clock() >= meta["ready_at"] else "RUNNING"}

    def fetch(self, job_id: str) -> dict:
        meta = self._job(job_id)
        if self.clock() < meta["ready_at"]:
            raise RuntimeError("job not finished")
        return {k: meta[k] for k in ("job_id", "table", "rows", "max_version", "cycle", "pages")}

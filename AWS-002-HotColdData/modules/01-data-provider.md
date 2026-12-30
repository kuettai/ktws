# M01 — The data provider (60m)

## Objectives
- Call an asynchronous query API: submit a job, poll it, fetch its pages.
- Read a row: business key, business date, `version`, `deleted`.
- Finish two rules: where the next pull starts, and which row wins inside one batch.

![M01 data flow on AWS. 1: Step Functions calls the puller Lambda to take the table's run lock and read the watermark; from_version is watermark minus a margin. 2: it calls the provider Lambda to submit a job. 3: it waits and polls until FINISHED. 4: fetch, the provider writes gzip CSV pages to the S3 bucket. 5: Step Functions calls the puller to load the job. 6: the puller reads the pages through the S3 gateway endpoint. 7: it loads them into the Aurora writer in one transaction](../img/flow-1-provider.svg)

*One pull on AWS: Step Functions does the waiting, the puller in the VPC never calls the provider itself.*

## Pre-built (`tiering/hcd/`)

```
tables.py     the two tables: columns, key, business date
mockgen.py    the data generator: every row is a pure function of (seed, table, day, row, version)
provider.py   the mock provider: init, advance, submit, status, fetch
plan.py       the rules (two TODOs for this module)
```

The mock behaves like many ERP data services:

```mermaid
sequenceDiagram
    participant P as Puller
    participant API as Provider
    P->>API: submit(table, from_version)
    API-->>P: job_id (a snapshot taken now)
    loop until FINISHED
      P->>API: status(job_id)
      API-->>P: RUNNING / FINISHED
    end
    P->>API: fetch(job_id)
    API-->>P: pages: gzip CSV, at most page_rows rows each
```

A job returns the **latest version of each key** with `version >= from_version`, live rows and
deleted rows. A delete is not a missing row: it is a new version with `deleted = true`.

## Steps

1. Set up the starter package:

    ```bash
    cd tiering && uv sync
    ```

2. Read `hcd/mockgen.py`, the docstring at the top. Answer for yourself: why is a live change
   always above any history version? (Look at `CBASE`.)

3. Try the provider in Python. Start `uv run python` in `tiering/` and paste:

    ```python
    from hcd.config import settings
    from hcd.provider import MemoryStore, Provider
    cfg = settings()
    p = Provider(MemoryStore(), cfg["mock"], clock=lambda: 0)   # clock=0: jobs never finish...
    p.init(anchor="2026-12-30")
    job = p.submit("sales_txn", 0)["job_id"]
    p.status(job)                                               # RUNNING
    p.clock = lambda: 10                                        # ...until time moves on
    res = p.fetch(job)
    res["rows"], len(res["pages"]), res["max_version"]
    p.advance()                                                 # one cycle of changes
    job2 = p.submit("sales_txn", res["max_version"] + 1)["job_id"]
    p.clock = lambda: 100
    p.fetch(job2)["rows"]                                       # only the changes
    ```

    Exit with `exit()`.

4. **Your turn: two TODOs in `hcd/plan.py`.**

    - `pull_from(watermark, margin)`: the next pull starts a **margin below** the highest version we committed (a source can commit versions slightly out of order). Never below 0.
    - `latest_per_key(rows, key)`: inside one batch, keep the row with the **highest version** for each key. A page can hold an insert and then its update.

    Ask Kiro, or write them yourself (each is 2-5 lines). Then run:

    ```bash
    uv run pytest tests/test_plan.py -k "pull or latest" -q
    ```

5. Read `apply_merge` in the same file. It is the whole `MERGE` rule in plain Python: insert a new key; replace a known key only with a higher version; a delete is a version with `deleted=True`. The test `test_replaying_the_same_rows_changes_nothing` shows why that matters.

## Check

- [ ] `pytest -k "pull or latest"` passes.
- [ ] You can say why asking again from `watermark - margin` does no harm.

<details>
<summary>Suggested answers</summary>

- Live changes start at `CBASE = 10,000 × VSTEP`, far above any history version, so a change always beats the history row it changes.
- The overlap only brings rows we already have, with the same version. The `MERGE` replaces a row only for a **higher** version, so those rows count as "unchanged".
- `pull_from`: `return max(0, int(watermark) - int(margin))`.
- `latest_per_key`: build `best = {}`; for each row, key it by `tuple(r[c] for c in key)` and keep it if the key is new or its version is higher; return `list(best.values())`.

</details>

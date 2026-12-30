"""All SQL, generated from tables.py so both tables keep the same shape.

Schemas:
  hot    the Aurora tables, one partition per business day (the hot tier)
  etl    control tables: watermark + run lock, run log, late changes
  lake   the S3 Tables history (on Aurora: foreign tables; locally: plain tables)
  rpt    the reader views: hot UNION ALL lake

aurora=True is the real thing (aurora_analytics extension, IAM database auth, foreign
tables on S3 Tables ARNs). aurora=False is the local lab on PostgreSQL 17 in Docker.
Only names from tables.py are put into SQL text; values always go in as parameters.
"""
from datetime import date

from .tables import TABLES, all_cols, check_table, key_cols

DB_USERS = ("etl_puller", "tier_mover", "rpt_reader")
OWNER = "hcd_owner"


def col_defs(t):
    keys = set(key_cols(t))
    out = []
    for c, ty in all_cols(t):
        extra = {
            "version": " NOT NULL",
            "deleted": " NOT NULL DEFAULT false",
            "load_time": " NOT NULL DEFAULT now()",
            "data_class": " NOT NULL DEFAULT 'synthetic' CHECK (data_class = 'synthetic')",
        }.get(c, " NOT NULL" if c in keys else "")
        out.append(f"{c} {ty}{extra}")
    return ",\n  ".join(out)


def setup_statements(lake_arns: dict | None = None, aurora: bool = True) -> list[str]:
    """Idempotent setup, in order. lake_arns: {table: S3 Tables table ARN} (Aurora only)."""
    s = []
    if aurora:
        s.append("CREATE EXTENSION IF NOT EXISTS aurora_analytics")
    s.append("DO $$ BEGIN "
             f"IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{OWNER}') THEN CREATE ROLE {OWNER} NOLOGIN; END IF; "
             + " ".join(f"IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{u}') THEN CREATE ROLE {u} LOGIN; END IF;"
                        for u in DB_USERS)
             + " END $$")
    if aurora:
        s.append("GRANT rds_iam TO " + ", ".join(DB_USERS))   # IAM database auth: no passwords
    s += [f"GRANT {OWNER} TO etl_puller, tier_mover", f"GRANT {OWNER} TO CURRENT_USER"]
    for sc in ("hot", "etl", "rpt", "lake"):
        s += [f"CREATE SCHEMA IF NOT EXISTS {sc}", f"ALTER SCHEMA {sc} OWNER TO {OWNER}"]
    s += [
        """CREATE TABLE IF NOT EXISTS etl.watermark (
  table_name   text PRIMARY KEY,
  last_version bigint NOT NULL,         -- highest source version committed
  hot_from     date NOT NULL,           -- first business date kept in Aurora (the tier boundary)
  last_run     timestamptz,
  locked_by    text,                    -- run lock: one run per table at a time
  locked_until timestamptz)             -- lease, so a crashed run frees the lock""",
        """CREATE TABLE IF NOT EXISTS etl.run_log (
  run_id text NOT NULL, kind text NOT NULL, table_name text NOT NULL,
  started_at timestamptz NOT NULL, finished_at timestamptz, status text NOT NULL,
  from_version bigint, job_id text, rows_read int, inserted int, updated int, deleted int,
  unchanged int, late_rows int, watermark_before bigint, watermark_after bigint,
  partitions text, note text,
  PRIMARY KEY (run_id, table_name))""",
        f"ALTER TABLE etl.watermark OWNER TO {OWNER}",
        f"ALTER TABLE etl.run_log OWNER TO {OWNER}",
        # One partition per day. SECURITY DEFINER so the partitions are owned by hcd_owner
        # whoever calls it (the tier mover must be able to drop them later).
        """CREATE OR REPLACE FUNCTION etl.ensure_partitions(p_table text, p_from date, p_to date)
RETURNS int LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, hot AS $f$
DECLARE d date; part text; made int := 0;
BEGIN
  IF p_table NOT IN (""" + ", ".join(f"'{t}'" for t in TABLES) + """) THEN
    RAISE EXCEPTION 'unknown table %', p_table;
  END IF;
  FOR d IN SELECT g::date FROM generate_series(p_from, p_to, interval '1 day') g LOOP
    part := p_table || '_p' || to_char(d, 'YYYYMMDD');
    IF to_regclass('hot.' || part) IS NULL THEN
      EXECUTE format('CREATE TABLE hot.%I PARTITION OF hot.%I FOR VALUES FROM (%L) TO (%L)',
                     part, p_table, d, d + 1);
      made := made + 1;
    END IF;
  END LOOP;
  RETURN made;
END $f$""",
        f"ALTER FUNCTION etl.ensure_partitions(text, date, date) OWNER TO {OWNER}",
        "REVOKE ALL ON FUNCTION etl.ensure_partitions(text, date, date) FROM PUBLIC",
        "GRANT EXECUTE ON FUNCTION etl.ensure_partitions(text, date, date) TO etl_puller, tier_mover",
    ]
    for t, spec in TABLES.items():
        pk = ", ".join(key_cols(t))
        s += [
            f"""CREATE TABLE IF NOT EXISTS hot.{t} (
  {col_defs(t)},
  PRIMARY KEY ({pk})
) PARTITION BY RANGE ({spec['bdate']})""",
            f"ALTER TABLE hot.{t} OWNER TO {OWNER}",
            f"CREATE INDEX IF NOT EXISTS {t}_load_time ON hot.{t} (load_time)",
            # Late changes to rows already in the lake. The tier mover applies them and
            # empties this table.
            f"CREATE TABLE IF NOT EXISTS etl.{t}_late (LIKE hot.{t} INCLUDING DEFAULTS INCLUDING CONSTRAINTS, "
            f"PRIMARY KEY ({pk}))",
            f"ALTER TABLE etl.{t}_late OWNER TO {OWNER}",
        ]
        cols = ",\n  ".join(f"{c} {ty}" for c, ty in all_cols(t))
        if aurora:
            s.append(f"CREATE FOREIGN TABLE IF NOT EXISTS lake.{t} (\n  {cols}\n) "
                     f"SERVER aurora_analytics_server OPTIONS (location '{lake_arns[t]}')")
            s.append(f"ALTER FOREIGN TABLE lake.{t} OWNER TO {OWNER}")
        else:
            s.append(f"CREATE TABLE IF NOT EXISTS lake.{t} (\n  {cols},\n  PRIMARY KEY ({pk}))")
            s.append(f"ALTER TABLE lake.{t} OWNER TO {OWNER}")
    s += ["GRANT USAGE ON SCHEMA hot, etl, rpt, lake TO rpt_reader",
          "GRANT SELECT ON ALL TABLES IN SCHEMA hot, etl, rpt, lake TO rpt_reader"]
    return s


def view_sql(t: str, hot_from: date | str) -> str:
    """rpt.<t>: hot rows from Aurora UNION ALL history from the lake, deletes left out.
    The boundary is a LITERAL date, so the planner prunes at plan time: a query for an old
    day reads only the lake, a query for a hot day reads one partition. A row in both
    places (during a move) is counted once, from Aurora."""
    check_table(t)
    hf = date.fromisoformat(str(hot_from)).isoformat()    # only a real date goes into the text
    spec = TABLES[t]
    cols = ", ".join(c for c, _ in spec["cols"]) + ", version, load_time, data_class"
    b = spec["bdate"]
    # TODO M04 (lab step 2): return
    #   CREATE OR REPLACE VIEW rpt.<t> AS
    #   SELECT <cols>, 'aurora'::text AS tier FROM hot.<t>  WHERE <b> >= DATE '<hf>' AND NOT deleted
    #   UNION ALL
    #   SELECT <cols>, 'lake'::text AS tier   FROM lake.<t> WHERE <b> <  DATE '<hf>' AND NOT deleted
    raise NotImplementedError(f"TODO M04: view_sql ({cols}, {b}, {hf})")


def view_statements(hot_from) -> list[str]:
    s = [view_sql(t, hot_from) for t in TABLES]
    s += [f"ALTER VIEW rpt.{t} OWNER TO {OWNER}" for t in TABLES]
    s += ["""CREATE OR REPLACE VIEW rpt.data_freshness AS
SELECT table_name, last_run AS data_as_of, hot_from AS aurora_holds_from, last_version
FROM etl.watermark""", f"ALTER VIEW rpt.data_freshness OWNER TO {OWNER}",
          "GRANT SELECT ON ALL TABLES IN SCHEMA rpt TO rpt_reader"]
    return s


def merge_sql(t: str, target: str, source: str) -> str:
    """MERGE de-duplicated staging rows into hot.<t> or etl.<t>_late.
    Only a HIGHER version replaces a row, so replaying the same pages changes nothing.
    A delete is just a version with deleted = true: the row stays (soft delete)."""
    check_table(t)
    spec = TABLES[t]
    biz = [c for c, _ in spec["cols"]]
    keys = key_cols(t)
    on = " AND ".join(f"t.{k} = s.{k}" for k in keys)
    upd = ", ".join(f"{c} = s.{c}" for c in biz if c not in keys)
    ch = spec["changed"]
    ins_cols = biz + ["version", "deleted", "deleted_at", "load_time", "data_class"]
    ins_vals = [f"s.{c}" for c in biz] + ["s.version", "s.deleted", f"CASE WHEN s.deleted THEN s.{ch} END",
                                          "now()", "s.data_class"]
    # TODO M02 (lab step 3): when a key already exists, update it ONLY when the incoming
    # version is higher. Replace the condition below (it updates every match).
    matched = "TRUE"
    return f"""MERGE INTO {target} AS t
USING {source} AS s ON {on}
WHEN MATCHED AND {matched} THEN
  UPDATE SET {upd}, version = s.version, deleted = s.deleted,
             deleted_at = CASE WHEN s.deleted THEN s.{ch} END, load_time = now()
WHEN NOT MATCHED THEN
  INSERT ({", ".join(ins_cols)}) VALUES ({", ".join(ins_vals)})
RETURNING merge_action() AS action, s.deleted AS is_delete"""


def lake_merge_sql(t: str, lake: str, source: str = "src", spark: bool = True) -> str:
    """The same rule for the lake, as one MERGE: Iceberg MERGE in Spark SQL (Glue job), or
    plain PostgreSQL for the local lab (spark=False). All columns are copied as they are."""
    check_table(t)
    on = " AND ".join(f"t.{k} = s.{k}" for k in key_cols(t))
    head = f"MERGE INTO {lake} t USING {source} s ON {on}\nWHEN MATCHED AND s.version > t.version THEN "
    if spark:   # source and lake have the same columns, so Iceberg's short form works
        return head + "UPDATE SET *\nWHEN NOT MATCHED THEN INSERT *"
    cols = [c for c, _ in all_cols(t)]
    upd = ", ".join(f"{c} = s.{c}" for c in cols if c not in key_cols(t))
    return (head + f"UPDATE SET {upd}\n"
            f"WHEN NOT MATCHED THEN INSERT ({', '.join(cols)}) VALUES ({', '.join('s.' + c for c in cols)})")


def lake_verify_sql(t: str, lake: str, source: str = "src") -> str:
    """How many source rows are in the lake with an equal or higher version. The partition
    is dropped from Aurora only when this equals the number of source rows."""
    check_table(t)
    on = " AND ".join(f"t.{k} = s.{k}" for k in key_cols(t))
    return f"SELECT count(*) FROM {source} s JOIN {lake} t ON {on} WHERE t.version >= s.version"

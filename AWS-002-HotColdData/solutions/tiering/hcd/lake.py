"""The lake side: history rows for the seed, and Iceberg helpers (PyIceberg).

PyIceberg is only needed for the seed and for schema changes; install it with the
`lake` extra, which pulls in pyiceberg-core (docs/gotchas.md, gotcha 3).
"""
from datetime import datetime, timezone

from .tables import TABLES, all_cols


def lake_row(t: str, r: tuple, load_time: datetime) -> tuple:
    """A provider row (source order) as a lake row (all_cols order)."""
    biz, version, deleted, data_class = r[:-3], r[-3], r[-2], r[-1]
    changed = biz[[c for c, _ in TABLES[t]["cols"]].index(TABLES[t]["changed"])]
    return biz + (version, deleted, changed if deleted else None, load_time, data_class)


def history_rows(mock, t: str, before) -> list[tuple]:
    """History of every day before `before`, as lake rows. This stands in for a one-time
    backfill of old data straight into the lake."""
    now = datetime.now(timezone.utc)
    return [lake_row(t, r, now) for j in range(mock.days) if mock.day(j) < before
            for r in mock.history_day(t, j)]


def arrow_schema(t: str):
    import pyarrow as pa
    arrow = {"int": pa.int32(), "bigint": pa.int64(), "text": pa.string(), "date": pa.date32(),
             "numeric(12,2)": pa.decimal128(12, 2), "numeric(14,2)": pa.decimal128(14, 2),
             "timestamptz": pa.timestamp("us", tz="UTC"), "boolean": pa.bool_()}
    return pa.schema([pa.field(c, arrow[ty]) for c, ty in all_cols(t)])


def to_arrow(t: str, rows: list[tuple]):
    import pyarrow as pa
    schema = arrow_schema(t)
    return pa.Table.from_arrays([pa.array([r[i] for r in rows], type=schema.field(i).type)
                                 for i in range(len(schema))], schema=schema)


def _iceberg_types():
    from pyiceberg.types import (BooleanType, DateType, DecimalType, IntegerType, LongType, StringType,
                                 TimestamptzType)
    return {"int": IntegerType(), "bigint": LongType(), "text": StringType(), "date": DateType(),
            "numeric(12,2)": DecimalType(12, 2), "numeric(14,2)": DecimalType(14, 2),
            "timestamptz": TimestamptzType(), "boolean": BooleanType()}


def iceberg_schema(t: str):
    """The Iceberg schema of a lake table: same columns, same order, all optional."""
    from pyiceberg.schema import Schema
    from pyiceberg.types import NestedField
    ty = _iceberg_types()
    return Schema(*[NestedField(i + 1, c, ty[k], required=False) for i, (c, k) in enumerate(all_cols(t))])


def evolve_in_place(tbl, t: str) -> list[str]:
    """Add the columns tables.py has and the lake table does not, AT THE END, in place.

    Why in place: changing the schema in the CloudFormation (CDK) table resource REPLACES
    the table, which deletes its data. Why at the end: the S3 Tables Iceberg REST endpoint
    rejects a column reorder (move_after / move_first). So: never reorder, only append.
    Returns the names of the columns added."""
    ty = _iceberg_types()
    have = {f.name for f in tbl.schema().fields}
    missing = [(c, k) for c, k in all_cols(t) if c not in have]
    if missing:
        with tbl.update_schema() as up:
            for c, k in missing:
                up.add_column(c, ty[k])
    return [c for c, _ in missing]

"""The lake side with PyIceberg on a local catalog (SQLite + local files): the same calls the
AWS seed makes against the S3 Tables REST endpoint, without AWS."""
import copy
from datetime import date

import pytest

pytest.importorskip("pyiceberg")

from pyiceberg.catalog.sql import SqlCatalog  # noqa: E402
from pyiceberg.partitioning import PartitionField, PartitionSpec  # noqa: E402
from pyiceberg.schema import Schema  # noqa: E402
from pyiceberg.transforms import DayTransform  # noqa: E402

from hcd.lake import evolve_in_place, history_rows, iceberg_schema, to_arrow  # noqa: E402
from hcd.mockgen import DEFAULT_CONFIG, Mock  # noqa: E402
from hcd.tables import TABLES, all_cols  # noqa: E402


@pytest.fixture
def catalog(tmp_path):
    cat = SqlCatalog("local", uri=f"sqlite:///{tmp_path}/cat.db", warehouse=f"file://{tmp_path}/wh")
    cat.create_namespace("history")
    return cat


def day_spec(t, schema):
    src = schema.find_field(TABLES[t]["bdate"]).field_id
    return PartitionSpec(PartitionField(source_id=src, field_id=1000, transform=DayTransform(),
                                        name=f"{TABLES[t]['bdate']}_day"))


def small_mock():
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    cfg.update(scale=0.05, history_days=5)
    return Mock(cfg, {"anchor": "2026-12-30", "cycles": []})


def test_seed_a_day_partitioned_table(catalog):
    # Writing a table partitioned by day() needs pyiceberg-core (gotcha 3).
    t = "sales_txn"
    schema = iceberg_schema(t)
    tbl = catalog.create_table(("history", t), schema=schema, partition_spec=day_spec(t, schema))
    rows = history_rows(small_mock(), t, date(2026, 12, 29))
    tbl.append(to_arrow(t, rows))
    assert tbl.scan().to_arrow().num_rows == len(rows) == 3 * 100     # 26, 27, 28 Dec


def test_new_columns_are_added_in_place_at_the_end(catalog):
    # The CDK table resource keeps its first schema (a change there would REPLACE the table).
    # A later column is added in place, at the end, without a reorder (gotchas 1 and 2).
    t = "stock_txn"
    full = iceberg_schema(t)
    old = Schema(*full.fields[:-1])                     # the lake table before data_class existed
    tbl = catalog.create_table(("history", t), schema=old, partition_spec=day_spec(t, old))
    assert evolve_in_place(tbl, t) == ["data_class"]
    assert [f.name for f in tbl.schema().fields] == [c for c, _ in all_cols(t)]
    assert evolve_in_place(tbl, t) == []                 # running it again does nothing

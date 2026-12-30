"""The generated SQL: the rules are in the text, and only known names get in."""
import pytest

from hcd.sql import lake_merge_sql, lake_verify_sql, merge_sql, setup_statements, view_sql
from hcd.tables import TABLES, all_cols, check_table

# Frozen column order of the lake tables. S3 Tables rejects a column reorder, so a change
# here must only ADD names at the end (docs/gotchas.md, gotcha 1).
FROZEN = {
    "sales_txn": ["company", "invoice_no", "line_no", "sale_date", "store_code", "sku", "qty", "amount",
                  "currency", "changed_at", "version", "deleted", "deleted_at", "load_time", "data_class"],
    "stock_txn": ["company", "warehouse", "movement_no", "line_no", "move_date", "sku", "move_type", "qty",
                  "changed_at", "version", "deleted", "deleted_at", "load_time", "data_class"],
}


def test_lake_columns_are_append_only():
    for t, frozen in FROZEN.items():
        cols = [c for c, _ in all_cols(t)]
        assert cols[:len(frozen)] == frozen, f"{t}: columns were reordered or removed"


def test_merge_only_takes_a_higher_version():
    s = merge_sql("sales_txn", "hot.sales_txn", "src_hot")
    assert "WHEN MATCHED AND s.version > t.version THEN" in s
    assert "t.invoice_no = s.invoice_no" in s and "t.sale_date = s.sale_date" in s
    assert "CASE WHEN s.deleted THEN s.changed_at END" in s     # soft delete keeps the row


def test_lake_merge_has_the_same_rule():
    for spark in (True, False):
        s = lake_merge_sql("stock_txn", "lake.history.stock_txn", "src", spark=spark)
        assert "WHEN MATCHED AND s.version > t.version" in s
    assert "UPDATE SET *" in lake_merge_sql("stock_txn", "x", spark=True)
    assert "t.version >= s.version" in lake_verify_sql("stock_txn", "x")


def test_view_uses_a_literal_boundary_and_hides_deletes():
    v = view_sql("sales_txn", "2026-12-24")
    assert "sale_date >= DATE '2026-12-24' AND NOT deleted" in v
    assert "sale_date < DATE '2026-12-24' AND NOT deleted" in v
    assert v.count("UNION ALL") == 1


def test_only_known_names_and_real_dates_get_into_sql():
    with pytest.raises(ValueError):
        check_table("sales_txn; DROP TABLE hot.sales_txn")
    with pytest.raises(ValueError):
        merge_sql("orders", "hot.orders", "src")
    with pytest.raises(ValueError):
        view_sql("sales_txn", "2026-12-24'; DROP TABLE x; --")


def test_setup_has_one_partitioned_table_and_one_lake_table_each():
    arns = {t: f"arn:aws:s3tables:region:111122223333:bucket/b/table/{t}" for t in TABLES}
    aws = "\n".join(setup_statements(arns, aurora=True))
    local = "\n".join(setup_statements(aurora=False))
    for t, spec in TABLES.items():
        assert f"PARTITION BY RANGE ({spec['bdate']})" in aws
        assert f"CREATE FOREIGN TABLE IF NOT EXISTS lake.{t}" in aws
        assert f"CREATE TABLE IF NOT EXISTS lake.{t}" in local
    assert "aurora_analytics" in aws and "aurora_analytics" not in local
    assert "rds_iam" in aws and "rds_iam" not in local

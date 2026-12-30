"""The two source tables of Lumen Trading (a fictional wholesaler). SYNTHETIC data only.

One place for every table's shape. The mock provider, the puller, the SQL, the lake seed,
the Glue job and the CDK stack (through spec.json) all read it, so they never disagree.
"""

TABLES = {
    "sales_txn": {
        "desc": "invoice lines, the large table",
        "key": ["company", "invoice_no", "line_no"],
        "bdate": "sale_date",          # business date = partition key
        "changed": "changed_at",       # when the source system last changed the row
        "measure": "amount",
        "cols": [("company", "int"), ("invoice_no", "bigint"), ("line_no", "int"),
                 ("sale_date", "date"), ("store_code", "text"), ("sku", "text"),
                 ("qty", "numeric(12,2)"), ("amount", "numeric(14,2)"), ("currency", "text"),
                 ("changed_at", "timestamptz")],
    },
    "stock_txn": {
        "desc": "stock movements",
        "key": ["company", "warehouse", "movement_no", "line_no"],
        "bdate": "move_date",
        "changed": "changed_at",
        "measure": "qty",
        "cols": [("company", "int"), ("warehouse", "text"), ("movement_no", "bigint"),
                 ("line_no", "int"), ("move_date", "date"), ("sku", "text"), ("move_type", "int"),
                 ("qty", "numeric(12,2)"), ("changed_at", "timestamptz")],
    },
}

# Columns the provider returns after the business columns.
SOURCE_META = [("version", "bigint"), ("deleted", "boolean"), ("data_class", "text")]
# Columns added in Aurora (and kept in the lake).
AURORA_META = [("deleted_at", "timestamptz"), ("load_time", "timestamptz")]

ICEBERG_TYPE = {"int": "int", "bigint": "long", "text": "string", "date": "date",
                "numeric(12,2)": "decimal(12,2)", "numeric(14,2)": "decimal(14,2)",
                "timestamptz": "timestamptz", "boolean": "boolean"}


def check_table(t: str) -> str:
    """Table names end up inside SQL text, so only known names pass."""
    if t not in TABLES:
        raise ValueError(f"unknown table {t!r}")
    return t


def source_cols(t):
    """Column order of a provider result page (and of the staging table)."""
    return TABLES[t]["cols"] + SOURCE_META


def all_cols(t):
    """Column order in Aurora and in the lake. New columns go at the END only:
    the S3 Tables Iceberg REST endpoint rejects column reorders (docs/gotchas.md)."""
    return TABLES[t]["cols"] + SOURCE_META[:2] + AURORA_META + SOURCE_META[2:]


def key_cols(t):
    """Business key plus business date: the primary key in Aurora and the MERGE key."""
    return TABLES[t]["key"] + [TABLES[t]["bdate"]]

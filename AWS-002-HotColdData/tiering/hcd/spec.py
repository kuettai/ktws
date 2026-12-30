"""Write spec.json for the CDK stack: table shapes (for the S3 Tables schemas) and the
workshop settings. One source of truth (tables.py, config.py); TypeScript only reads it.

    uv run python -m hcd.spec ../../build/spec.json
"""
import json
import sys

from .config import settings
from .tables import ICEBERG_TYPE, TABLES, all_cols


def spec() -> dict:
    tables = {}
    for t, s in TABLES.items():
        cols = all_cols(t)
        tables[t] = {
            "desc": s["desc"],
            "bdate": s["bdate"],
            "bdate_field_id": [c for c, _ in cols].index(s["bdate"]) + 1,
            "fields": [{"id": i + 1, "name": c, "type": ICEBERG_TYPE[ty]} for i, (c, ty) in enumerate(cols)],
        }
    return {"tables": tables, "settings": settings()}


if __name__ == "__main__":
    out = json.dumps(spec(), indent=1, default=str)
    if len(sys.argv) > 1:
        with open(sys.argv[1], "w") as f:
            f.write(out + "\n")
    else:
        print(out)

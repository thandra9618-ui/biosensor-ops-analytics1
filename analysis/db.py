"""DuckDB connection over the parquet files, plus a runner for the named KPI queries in sql/."""
import re
from functools import lru_cache
from pathlib import Path

import duckdb
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


@lru_cache(maxsize=1)
def connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    mapping = yaml.safe_load(open(ROOT / "config" / "metric_dictionary.yaml"))["reason_taxonomy"]["site_b_map"]
    con.execute("CREATE TABLE siteb_code_map (site_code VARCHAR, std_code VARCHAR)")
    con.executemany("INSERT INTO siteb_code_map VALUES (?, ?)", list(mapping.items()))
    model = (ROOT / "sql" / "01_model.sql").read_text().replace("${DATA}", DATA.as_posix())
    con.execute(model)
    return con


@lru_cache(maxsize=1)
def queries() -> dict[str, str]:
    text = (ROOT / "sql" / "02_kpis.sql").read_text()
    parts = re.split(r"^-- name: (\w+)\s*$", text, flags=re.M)
    return {parts[i]: parts[i + 1].strip().rstrip(";") for i in range(1, len(parts), 2)}


def q(name: str) -> pd.DataFrame:
    return connect().execute(queries()[name]).df()


def sql(text: str) -> pd.DataFrame:
    return connect().execute(text).df()

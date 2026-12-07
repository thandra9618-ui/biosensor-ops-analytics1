"""The Databricks (PySpark) medallion pipeline must reproduce the DuckDB KPI layer exactly."""
import pytest

pyspark = pytest.importorskip("pyspark")

from analysis import db  # noqa: E402
from databricks import medallion as M  # noqa: E402


@pytest.fixture(scope="module")
def spark_run():
    out = M.run()
    return M.spark_session(), out


def _gold(spark, name):
    return M.read(spark, "gold", name).toPandas()


def test_gold_oee_matches_duckdb(spark_run):
    spark, _ = spark_run
    g = _gold(spark, "oee_weekly").sort_values(["site", "line", "week"]).reset_index(drop=True)
    d = db.q("oee_weekly").sort_values(["site", "line", "week"]).reset_index(drop=True)
    assert len(g) == len(d)
    for c in ["availability", "performance", "quality", "oee"]:
        assert (g[c] - d[c]).abs().max() < 1e-9, c


def test_site_b_harmonised_in_spark(spark_run):
    spark, _ = spark_run
    p = _gold(spark, "oee_period").set_index("line")
    d = db.q("oee_period").set_index("line")
    assert abs(p.loc["STRIP-B1", "oee"] - d.loc["STRIP-B1", "oee"]) < 1e-9


def test_unbooked_stops_match(spark_run):
    _, out = spark_run
    d = db.q("historian_vs_mes")
    assert out["gold"]["unbooked_stops"] == len(d) and out["gold"]["unbooked_minutes"] == int(d.minutes.sum())


def test_expectations_quarantine_bad_rows(spark_run):
    spark, _ = spark_run
    df = spark.createDataFrame([("L1", 400.0, 480.0, 10, 9, 1.0), (None, 400.0, 480.0, 10, 9, 1.0), ("L3", 500.0, 480.0, 10, 9, 1.0)],
                               "lot_id string, run_min double, scheduled_min double, total_count long, first_pass_good long, ideal_rate_per_min double")
    good, bad, rep = M.apply_expectations(df, M.EXPECTATIONS["shift"])
    assert good.count() == 1 and bad.count() == 2
    assert rep["lot_id_present"] == 1 and rep["run_not_over_scheduled"] == 1

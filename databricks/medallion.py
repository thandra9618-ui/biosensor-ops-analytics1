# Databricks notebook source
# MAGIC %md
# MAGIC # Biosensor operations: medallion pipeline (bronze -> silver -> gold)
# MAGIC Runs as a Databricks notebook (Delta tables in Unity Catalog) or locally with `python -m databricks.medallion`
# MAGIC (Spark local mode, parquet). The gold tables must equal the DuckDB KPI layer in `sql/`; `tests/test_spark.py` checks it.

# COMMAND ----------
import os
from pathlib import Path

import yaml
from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

ROOT = Path(__file__).resolve().parent.parent if "__file__" in globals() else Path(".")
ON_DATABRICKS = "DATABRICKS_RUNTIME_VERSION" in os.environ
FMT = "delta" if ON_DATABRICKS else "parquet"
SOURCE = "/Volumes/ops/raw/biosensor" if ON_DATABRICKS else str(ROOT / "data")
LAKE = "ops" if ON_DATABRICKS else str(ROOT / "data" / "lake")
RAW_TABLES = ["production_shift", "downtime_event", "lot", "material_lot", "ncr", "defect_count", "historian",
              "siteb_raw_shift", "siteb_raw_downtime", "dim_line", "dim_reason"]


def spark_session() -> SparkSession:
    if ON_DATABRICKS:
        return SparkSession.builder.getOrCreate()
    return (SparkSession.builder.master("local[2]").appName("biosensor-medallion")
            .config("spark.sql.shuffle.partitions", "8").config("spark.sql.session.timeZone", "UTC")
            .config("spark.ui.enabled", "false").config("spark.driver.memory", "2g").getOrCreate())


def write(df: DataFrame, layer: str, name: str) -> None:
    if ON_DATABRICKS:
        df.write.format("delta").mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{LAKE}.{layer}_{name}")
    else:
        df.write.mode("overwrite").parquet(f"{LAKE}/{layer}/{name}")


def read(spark: SparkSession, layer: str, name: str) -> DataFrame:
    return spark.table(f"{LAKE}.{layer}_{name}") if ON_DATABRICKS else spark.read.parquet(f"{LAKE}/{layer}/{name}")

# COMMAND ----------
# MAGIC %md ## Bronze: land the source extracts as-is, with load metadata

# COMMAND ----------
def bronze(spark: SparkSession) -> dict:
    counts = {}
    for t in RAW_TABLES:
        df = (spark.read.parquet(f"{SOURCE}/{t}.parquet")
              .withColumn("_source_file", F.lit(f"{t}.parquet")).withColumn("_ingested_at", F.current_timestamp()))
        write(df, "bronze", t)
        counts[t] = df.count()
    return counts

# COMMAND ----------
# MAGIC %md ## Silver: typed, harmonised to the network standard, with data-quality expectations
# MAGIC Rows that fail an expectation go to a quarantine table with the reason, instead of silently disappearing.

# COMMAND ----------
EXPECTATIONS = {   # name -> SQL condition that a valid row must satisfy
    "shift": {"lot_id_present": "lot_id IS NOT NULL", "run_not_over_scheduled": "run_min <= scheduled_min + 0.01",
              "counts_non_negative": "total_count >= 0 AND first_pass_good >= 0 AND first_pass_good <= total_count",
              "ideal_rate_positive": "ideal_rate_per_min > 0"},
    "downtime": {"duration_positive": "duration_min > 0", "known_reason": "reason_code IS NOT NULL"},
}


def apply_expectations(df: DataFrame, rules: dict) -> tuple[DataFrame, DataFrame, dict]:
    fail = F.concat_ws(", ", *[F.when(~F.expr(cond), F.lit(name)) for name, cond in rules.items()])
    tagged = df.withColumn("_failed", fail)
    good = tagged.filter(F.col("_failed") == "").drop("_failed")
    bad = tagged.filter(F.col("_failed") != "")
    report = {name: tagged.filter(~F.expr(cond)).count() for name, cond in rules.items()}
    return good, bad, report


def silver(spark: SparkSession) -> dict:
    mapping = yaml.safe_load(open(ROOT / "config" / "metric_dictionary.yaml"))["reason_taxonomy"]["site_b_map"]
    code_map = spark.createDataFrame(list(mapping.items()), ["site_code", "std_code"])

    a = read(spark, "bronze", "production_shift").select(
        "site", "line", "lot_id", F.to_date("date").alias("date"), "week", "shift", "scheduled_min", "planned_stop_min",
        "downtime_min", "run_min", "ideal_rate_per_min", "total_count", "first_pass_good", "reworked_good", "scrap_count",
        F.lit(None).cast("double").alias("oee_reported_by_site"))

    bstop = (read(spark, "bronze", "siteb_raw_downtime").join(code_map, F.col("STOP_CODE") == F.col("site_code"))
             .select(F.col("LINE_ID").alias("line"), F.to_date("PROD_DATE").alias("date"), "SHIFT_NO",
                     F.col("std_code").alias("reason_code"), (F.col("STOP_HRS") * 60).alias("duration_min")))
    planned = F.col("reason_code").isin("BRK", "PM")
    bagg = bstop.groupBy("line", "date", "SHIFT_NO").agg(
        F.sum(F.when(planned, F.col("duration_min")).otherwise(0)).alias("planned_stop_min"),
        F.sum(F.when(~planned, F.col("duration_min")).otherwise(0)).alias("downtime_min"))
    s = read(spark, "bronze", "siteb_raw_shift").withColumn("date", F.to_date("PROD_DATE"))
    shift_letter = F.expr("char(64 + s.SHIFT_NO)")
    s, bagg = s.alias("s"), bagg.alias("g")
    b = (s.join(bagg, (F.col("g.line") == F.col("s.LINE_ID")) & (F.col("g.date") == F.col("s.date")) & (F.col("g.SHIFT_NO") == F.col("s.SHIFT_NO")))
         .select(F.lit("B").alias("site"), s.LINE_ID.alias("line"),
                 F.concat(F.col("s.LINE_ID"), F.lit("-"), F.date_format(F.col("s.date"), "yyMMdd"), shift_letter).alias("lot_id"),
                 F.col("s.date").alias("date"), (F.floor(F.datediff(F.col("s.date"), F.lit("2026-06-01")) / 7) + 1).cast("int").alias("week"),
                 shift_letter.alias("shift"), (s.SHIFT_HRS * 60).alias("scheduled_min"), "g.planned_stop_min", "g.downtime_min",
                 (s.RUN_HRS * 60).alias("run_min"), s.RATED_SPEED_UPM.alias("ideal_rate_per_min"),
                 (s.BOXES_GOOD * 50 + s.UNITS_REJECTED).alias("total_count"), (s.BOXES_GOOD * 50).alias("first_pass_good"),
                 F.lit(0).cast("long").alias("reworked_good"), s.UNITS_REJECTED.alias("scrap_count"),
                 s.OEE_REPORTED.alias("oee_reported_by_site")))
    shift = a.unionByName(b.select(*a.columns))
    good, bad, rep_shift = apply_expectations(shift, EXPECTATIONS["shift"])
    write(good, "silver", "fact_shift")
    write(bad, "silver", "quarantine_shift")

    da = read(spark, "bronze", "downtime_event").select("site", "line", "reason_code", "start_ts", "duration_min")
    dgood, dbad, rep_dt = apply_expectations(da, EXPECTATIONS["downtime"])
    write(dgood, "silver", "fact_downtime")
    write(dbad, "silver", "quarantine_downtime")
    write(read(spark, "bronze", "historian").drop("_source_file", "_ingested_at"), "silver", "historian")
    defects = read(spark, "bronze", "defect_count").drop("_source_file", "_ingested_at")
    write(defects, "silver", "fact_defect")
    return {"shift": rep_shift, "downtime": rep_dt, "shift_rows": good.count(), "quarantined_shift_rows": bad.count()}

# COMMAND ----------
# MAGIC %md ## Gold: KPI tables for Power BI / Databricks SQL dashboards

# COMMAND ----------
def oee(df: DataFrame, keys: list[str]) -> DataFrame:
    """Correct roll-up: sum times and counts, then divide (never average shift OEE)."""
    g = df.groupBy(*keys).agg(F.sum("run_min").alias("run"), F.sum(F.col("scheduled_min") - F.col("planned_stop_min")).alias("ppt"),
                              F.sum(F.col("total_count") / F.col("ideal_rate_per_min")).alias("ideal"),
                              F.sum("first_pass_good").alias("good"), F.sum("total_count").alias("total"),
                              F.sum("scrap_count").alias("scrap_count"))
    return (g.withColumn("availability", F.col("run") / F.col("ppt")).withColumn("performance", F.col("ideal") / F.col("run"))
             .withColumn("quality", F.col("good") / F.col("total"))
             .withColumn("oee", F.col("availability") * F.col("performance") * F.col("quality"))
             .select(*keys, "availability", "performance", "quality", "oee", F.col("total").alias("total_count"), "scrap_count"))


def unbooked_stops(spark: SparkSession) -> DataFrame:
    """Gaps-and-islands with Spark window functions: line-speed stops >= 5 min with no overlapping MES event."""
    h = read(spark, "silver", "historian").filter(F.col("tag") == "line_speed_mpm").withColumn("stopped", F.col("value") == 0)
    w_all = Window.partitionBy("line").orderBy("ts")
    w_state = Window.partitionBy("line", "stopped").orderBy("ts")
    isl = (h.withColumn("grp", F.row_number().over(w_all) - F.row_number().over(w_state)).filter("stopped")
           .groupBy("line", "grp").agg(F.min("ts").alias("start_ts"), (F.max("ts") + F.expr("INTERVAL 1 MINUTE")).alias("end_ts"),
                                        F.count("*").alias("minutes"))
           .filter("minutes >= 5"))
    ev = read(spark, "silver", "fact_downtime").select(F.col("line").alias("eline"), F.col("start_ts").alias("es"),
                                                       (F.col("start_ts") + F.expr("make_interval(0,0,0,0,0,0, duration_min * 60)")).alias("ee"))
    hit = isl.join(ev, (isl.line == ev.eline) & (ev.es < isl.end_ts) & (ev.ee > isl.start_ts), "left_semi")
    return isl.join(hit.select("line", "grp"), ["line", "grp"], "left_anti").select("line", "start_ts", "minutes")


def gold(spark: SparkSession) -> dict:
    shift = read(spark, "silver", "fact_shift")
    write(oee(shift, ["site", "line", "week"]), "gold", "oee_weekly")
    write(oee(shift, ["site", "line"]), "gold", "oee_period")
    d = read(spark, "silver", "fact_defect").groupBy("lot_id", "defect_code").agg(F.sum("qty").alias("qty"))
    ppm = (shift.select("lot_id", "line", "week", "total_count").join(d, "lot_id")
           .groupBy("line", "week", "defect_code").agg(F.sum("qty").alias("qty"), F.sum("total_count").alias("units")))
    write(ppm, "gold", "defect_weekly")
    hist15 = (read(spark, "silver", "historian").groupBy("line", "tag", F.window("ts", "15 minutes").alias("w"))
              .agg(F.avg("value").alias("mean"), F.min("value").alias("min"), F.max("value").alias("max"))
              .select("line", "tag", F.col("w.start").alias("window_start"), "mean", "min", "max"))
    write(hist15, "gold", "historian_15min")
    ub = unbooked_stops(spark)
    write(ub, "gold", "unbooked_stops")
    return {"unbooked_stops": ub.count(), "unbooked_minutes": int(ub.agg(F.sum("minutes")).first()[0] or 0)}

# COMMAND ----------
def run() -> dict:
    spark = spark_session()
    out = {"bronze_rows": bronze(spark), "silver": silver(spark), "gold": gold(spark)}
    return out


if __name__ == "__main__":
    import json
    import time
    t0 = time.time()
    print(json.dumps(run(), indent=1, default=str))
    print(f"{time.time() - t0:.0f}s")

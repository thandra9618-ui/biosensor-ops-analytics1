# Databricks pipeline

`medallion.py` is a Databricks notebook (cells separated by `# COMMAND ----------`). It also runs locally in Spark local mode:

```bash
pip install pyspark==3.5.3        # needs Java 17+
python -m databricks.medallion    # about 30 s; writes data/lake/{bronze,silver,gold}
python -m pytest -q tests/test_spark.py
```

| Layer | Tables | What happens |
|---|---|---|
| Bronze | one per source extract (MES, historian, LIMS, ERP, QMS, Site B raw) | Landed as-is, with `_source_file` and `_ingested_at` |
| Silver | `fact_shift`, `fact_downtime`, `fact_defect`, `historian`, `quarantine_*` | Site B mapped to the network standard (stop codes, units, OEE time model). Data-quality expectations; failing rows go to quarantine with the rule that failed |
| Gold | `oee_weekly`, `oee_period`, `defect_weekly`, `historian_15min`, `unbooked_stops` | KPI tables for Power BI / Databricks SQL. OEE rolled up from summed times and counts |

`tests/test_spark.py` checks that gold OEE (all 130 line-weeks), Site B harmonised OEE and the 31 unbooked stops match the DuckDB SQL layer exactly. It also checks that the expectations quarantine bad rows.

On Databricks the same code writes Delta tables to Unity Catalog (`ops.bronze_*`, `ops.silver_*`, `ops.gold_*`). `databricks.yml` is an Asset Bundle that schedules it daily at 05:30. It has not been deployed from this repo.

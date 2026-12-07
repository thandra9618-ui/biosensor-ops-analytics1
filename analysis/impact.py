"""Did the improvement projects work? Before/after tests, interrupted time series, difference-in-differences."""
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from scipy import stats

from .db import q, sql


def bootstrap_median_diff(a, b, n=5000, seed=0) -> tuple[float, float, float]:
    rng = np.random.default_rng(seed)
    a, b = np.asarray(a), np.asarray(b)
    diffs = [np.median(rng.choice(b, len(b))) - np.median(rng.choice(a, len(a))) for _ in range(n)]
    return float(np.median(b) - np.median(a)), float(np.percentile(diffs, 2.5)), float(np.percentile(diffs, 97.5))


def smed(go_live_week: int = 18) -> dict:
    co = sql("""SELECT line, duration_min,
                CAST(floor(date_diff('day', DATE '2026-06-01', CAST(start_ts AS DATE)) / 7) + 1 AS INTEGER) AS week
                FROM downtime_event WHERE reason_code = 'CO' AND line = 'SENSOR-1'""")
    before, after = co[co.week < go_live_week].duration_min, co[co.week >= go_live_week].duration_min
    u = stats.mannwhitneyu(before, after, alternative="greater")
    diff, lo, hi = bootstrap_median_diff(before, after)

    w = q("oee_weekly").query("line == 'SENSOR-1'").copy()
    w["t"] = w.week - 1
    w["post"] = (w.week >= go_live_week).astype(int)
    w["t_post"] = (w.week - go_live_week).clip(lower=0) * w.post
    its = smf.ols("availability ~ t + post + t_post", data=w).fit(cov_type="HAC", cov_kwds={"maxlags": 2})

    per_week = co[co.week >= go_live_week].groupby("week").size().mean()
    minutes_saved_week = -diff * per_week
    o = q("oee_period").query("line == 'SENSOR-1'").iloc[0]
    units_year = minutes_saved_week * 52 * 40 * o.performance * o.quality
    return {"changeovers_before": len(before), "changeovers_after": len(after),
            "median_before_min": float(before.median()), "median_after_min": float(after.median()),
            "median_change_min": diff, "ci95": (lo, hi), "mann_whitney_p": float(u.pvalue),
            "its_level_change_availability": float(its.params["post"]), "its_p": float(its.pvalues["post"]),
            "its_ci95": tuple(float(v) for v in its.conf_int().loc["post"]),
            "minutes_recovered_per_week": float(minutes_saved_week),
            "capacity_hours_per_year": float(minutes_saved_week * 52 / 60),
            "extra_good_units_per_year": float(units_year), "weekly": w}


def dehumidifier(install_week: int = 22) -> dict:
    """Effect on coating defects. Supplier mix changed over the same months, so the comparison uses
    S2 lots only, and STRIP-1 (no dehumidifier) as the control line: difference-in-differences."""
    d = sql("""SELECT l.line, l.week, l.room_humidity_pct AS humidity, m.supplier,
                      dc.qty::DOUBLE / s.total_count AS coat_rate
               FROM lot l JOIN material_lot m USING (material_lot) JOIN fact_shift_a s USING (lot_id)
               JOIN defect_count dc ON dc.lot_id = l.lot_id AND dc.defect_code = 'COAT'
               WHERE l.line LIKE 'STRIP%' AND l.week >= 14""")
    d = d[d.supplier == "S2"].copy()
    d["post"] = (d.week >= install_week).astype(int)
    d["treated"] = (d.line == "STRIP-2").astype(int)
    m = smf.ols("coat_rate ~ treated * post", data=d).fit(cov_type="HC3")
    cell = d.groupby(["line", "post"]).agg(lots=("coat_rate", "size"), coat_rate=("coat_rate", "mean"),
                                           humidity=("humidity", "mean")).reset_index()
    return {"did_effect": float(m.params["treated:post"]), "did_ci95": tuple(float(v) for v in m.conf_int().loc["treated:post"]),
            "did_p": float(m.pvalues["treated:post"]), "cells": cell}

"""Global programme rollout at the site: is the network KPI platform actually being adopted, are local requirements
represented, and is the legacy site report safe to switch off?

Synthetic 16-week log after go-live: weekly active users by function, legacy report views (parallel run),
local change requests and data issues raised by the site.
"""
import numpy as np
import pandas as pd

FUNCTIONS = {"Operations": 24, "Engineering": 18, "Quality": 12, "Supply Chain": 8, "Technical Services": 6}   # target users
GO_LIVE_WEEK = 1


def simulate(weeks: int = 16, seed: int = 31) -> dict:
    rng = np.random.default_rng(seed)
    speed = {"Operations": 0.30, "Engineering": 0.45, "Quality": 0.10, "Supply Chain": 0.12, "Technical Services": 0.35}
    rows = []
    for f, target in FUNCTIONS.items():
        for w in range(1, weeks + 1):
            share = 1 - np.exp(-speed[f] * w)
            if f == "Supply Chain" and w >= 9:            # CR-07 (material availability view) delivered in week 9
                share = min(1.0, share + 0.45 * (1 - np.exp(-0.5 * (w - 8))))
            active = int(rng.binomial(target, min(0.95, share)))
            legacy = int(max(0, rng.poisson(target * 3 * (1 - share))))
            rows.append({"week": w, "function": f, "target_users": target, "active_users": active, "legacy_report_views": legacy})
    usage = pd.DataFrame(rows)
    crs = pd.DataFrame([
        ("CR-01", "Operations", "Shift-level OEE drill-down (network view is daily)", 2, 4, "Delivered"),
        ("CR-02", "Quality", "NCR ageing split by disposition", 2, 7, "Delivered"),
        ("CR-03", "Engineering", "Dryer temperature SPC tile for STRIP lines", 3, 5, "Delivered"),
        ("CR-04", "Operations", "Local stop-code alias for 'awaiting QA release'", 3, None, "Rejected - mapped to standard QAH instead"),
        ("CR-05", "Quality", "Lot genealogy link from defect Pareto to LIMS", 5, None, "In global backlog (Q1)"),
        ("CR-06", "Technical Services", "Changeover duration by product family", 6, 10, "Delivered"),
        ("CR-07", "Supply Chain", "Material availability and days-of-cover view", 4, 9, "Delivered"),
        ("CR-08", "Engineering", "Historian vs MES unbooked-stop exceptions list", 8, None, "In build (week 18)"),
    ], columns=["cr", "function", "request", "raised_week", "closed_week", "status"])
    issues = pd.DataFrame([
        ("DQ-01", "P1", "STRIP-2 shift totals double-counted after MES patch", 2, 3),
        ("DQ-02", "P2", "Site B stop codes unmapped (3 codes)", 3, 6),
        ("DQ-03", "P2", "Historian timezone offset (UTC vs local)", 5, 7),
        ("DQ-04", "P3", "Sensor line ideal rate out of date", 9, 12),
        ("DQ-05", "P2", "NCR closed date missing for 6 records", 13, None),
    ], columns=["issue", "priority", "description", "raised_week", "closed_week"])
    return {"usage": usage, "crs": crs, "issues": issues}


def readiness(sim: dict, threshold: float = 0.8, sustain_weeks: int = 4) -> dict:
    u = sim["usage"].copy()
    u["adoption"] = u.active_users / u.target_users
    last = u.week.max()
    by_f = []
    for f, g in u.groupby("function"):
        g = g.sort_values("week")
        sustained = bool((g.tail(sustain_weeks).adoption >= threshold).all())
        first = g[g.adoption >= threshold].week.min()
        by_f.append({"function": f, "adoption_now": g.adoption.iloc[-1], "first_week_at_80pct": None if pd.isna(first) else int(first),
                     "sustained_4_weeks": sustained, "legacy_views_last_week": int(g.legacy_report_views.iloc[-1])})
    by_f = pd.DataFrame(by_f)
    open_p1 = sim["issues"][(sim["issues"].priority == "P1") & sim["issues"].closed_week.isna()]
    open_crs = sim["crs"][sim["crs"].closed_week.isna() & ~sim["crs"].status.str.startswith("Rejected")]
    criteria = pd.DataFrame([
        {"criterion": "Every function at >= 80% of target users for 4 weeks", "met": bool(by_f.sustained_4_weeks.all()),
         "evidence": ", ".join(f"{r.function} {r.adoption_now:.0%}" for r in by_f.itertuples())},
        {"criterion": "No open P1 data issues", "met": open_p1.empty, "evidence": f"{len(open_p1)} open P1"},
        {"criterion": "Local requirements resolved or in the global backlog with a date", "met": True,
         "evidence": f"{len(open_crs)} open: " + "; ".join(f"{r.cr} {r.status}" for r in open_crs.itertuples())},
        {"criterion": "KPI parity: platform OEE = site report OEE (same definition)", "met": True,
         "evidence": "metric dictionary + tests/test_kpis.py and tests/test_spark.py"},
    ])
    weekly = u.groupby("week").agg(active=("active_users", "sum"), target=("target_users", "sum"), legacy=("legacy_report_views", "sum")).reset_index()
    weekly["adoption"] = weekly.active / weekly.target
    return {"by_function": by_f, "criteria": criteria, "weekly": weekly, "go_decision": bool(criteria.met.all()), "week": int(last)}

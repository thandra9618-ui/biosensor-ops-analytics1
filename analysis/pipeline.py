"""Runs every analysis once and returns one results dictionary used by the dashboard, report and tests."""
import numpy as np
import pandas as pd
import yaml

from . import impact, rootcause, spc
from .db import ROOT, q, sql

SPECS = yaml.safe_load(open(ROOT / "config" / "plant.yaml"))["specs"]
BASELINE_WEEKS = range(1, 9)


def spc_results() -> dict:
    lots = sql("SELECT l.*, m.supplier FROM lot l JOIN material_lot m USING (material_lot) ORDER BY line, date, shift")
    out = {}
    # I-MR on coating thickness, per strip line
    for line in ("STRIP-1", "STRIP-2"):
        d = lots[lots.line == line].reset_index(drop=True)
        chart, lim = spc.imr(d, "coating_thickness_um", d.week.isin(BASELINE_WEEKS))
        first = chart[chart.signal & (chart.week > 8)].head(1)
        out[f"imr_{line}"] = (chart, lim)
        out[f"imr_{line}_first_signal_week"] = int(first.week.iloc[0]) if len(first) else None
    # X-bar/S on dryer temperature: 5 historian readings per shift (every 96 minutes)
    raw = sql("""
        SELECT line, ts, value,
               strftime(ts - INTERVAL 6 HOUR, '%Y-%m-%d') || '-' ||
               CAST(floor(((hour(ts) + 18) % 24) / 8) AS INTEGER) AS subgroup,
               ((hour(ts) * 60 + minute(ts) - 360 + 1440) % 480) AS min_in_shift
        FROM historian WHERE tag = 'dryer_temp_c' AND line = 'STRIP-1'""")
    raw = raw[raw.min_in_shift.isin([48, 144, 240, 336, 432])]
    groups = sorted(raw.subgroup.unique())
    xb, lim = spc.xbar_s(raw, "value", "subgroup", groups[:8 * 21])
    xb["week"] = (pd.to_datetime(xb.subgroup.str[:10]) - pd.Timestamp("2026-06-01")).dt.days // 7 + 1
    out["xbar_dryer"] = (xb, lim)
    first = xb[xb.signal & (xb.week > 8)].head(1)
    out["dryer_first_signal_week"] = int(first.week.iloc[0]) if len(first) else None
    out["dryer_bias_max_pct"] = float(lots[(lots.line == "STRIP-1") & lots.week.between(9, 10)]
                                      .sensitivity_bias_pct.abs().max())
    # Laney p' on weekly coating defects
    dw = q("defect_weekly")
    laney = {}
    for line in ("STRIP-1", "STRIP-2"):
        d = dw[(dw.line == line) & (dw.defect_code == "COAT")].set_index("week")
        laney[line] = spc.laney_p(d.qty, d.produced, d.index.isin(BASELINE_WEEKS))
    out["laney"] = laney
    out["laney_first_signal_week"] = {k: int(v[v.signal].index.min()) if v.signal.any() else None for k, v in laney.items()}
    out["classic_p_baseline_false_alarms"] = {k: int(v.loc[list(BASELINE_WEEKS)].signal_classic.sum())
                                             for k, v in laney.items()}
    # capability table
    rows = []
    periods = {"weeks 1-13": (1, 13), "weeks 14-21": (14, 21), "weeks 22-26": (22, 26)}
    for line in ("STRIP-1", "STRIP-2"):
        for pname, (a, b) in periods.items():
            x = lots[(lots.line == line) & lots.week.between(a, b)].coating_thickness_um
            rows.append({"line": line, "attribute": "coating thickness (µm)", "period": pname,
                         **spc.capability(x, **{k: SPECS["coating_thickness_um"][k] for k in ("lsl", "usl")})})
        for sup in ("S1", "S2"):          # mixed-supplier periods are bimodal: judge each supplier on its own
            x = lots[(lots.line == line) & (lots.week >= 14) & (lots.supplier == sup)].coating_thickness_um
            rows.append({"line": line, "attribute": f"coating thickness (µm), {sup} ink only", "period": "weeks 14-26",
                         **spc.capability(x, **{k: SPECS["coating_thickness_um"][k] for k in ("lsl", "usl")})})
        x = lots[lots.line == line].sensitivity_bias_pct
        rows.append({"line": line, "attribute": "sensitivity bias (%)", "period": "weeks 1-26",
                     **spc.capability(x, SPECS["sensitivity_bias_pct"]["lsl"], SPECS["sensitivity_bias_pct"]["usl"])})
    x = lots[lots.line == "SENSOR-1"].sensor_sensitivity_na_mm
    rows.append({"line": "SENSOR-1", "attribute": "sensor sensitivity (nA/mM)", "period": "weeks 1-26",
                 **spc.capability(x, SPECS["sensor_sensitivity_na_mm"]["lsl"], SPECS["sensor_sensitivity_na_mm"]["usl"])})
    out["capability"] = pd.DataFrame(rows)
    return out


def run() -> dict:
    r = {"oee_weekly": q("oee_weekly"), "oee_period": q("oee_period"), "oee_rolling4": q("oee_rolling4"),
         "loss_waterfall": q("loss_waterfall"), "pareto": q("downtime_pareto"), "reliability": q("reliability"),
         "changeover": q("changeover"), "scrap_cost": q("scrap_cost"), "ncr": q("ncr_status"),
         "unlogged_stops": q("historian_vs_mes"),
         "historian_rows": int(sql("SELECT COUNT(*) AS n FROM historian").n[0])}
    r["spc"] = spc_results()
    lots = rootcause.lot_frame()
    glm, phi = rootcause.binomial_model(lots)
    r["rca"] = {"pareto_shift": rootcause.pareto_shift(), "stratify": rootcause.stratify(lots),
                "anova": rootcause.anova_thickness(lots), "glm": glm, "dispersion": phi,
                "viscosity": rootcause.viscosity_limit(lots), "drivers": rootcause.driver_ranking(lots),
                "excess": rootcause.excess_scrap(lots)}
    r["smed"] = impact.smed()
    r["dehumidifier"] = impact.dehumidifier()
    return r

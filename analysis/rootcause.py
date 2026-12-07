"""DMAIC-style investigation of the coating-defect increase on the test strip lines."""
import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf
from sklearn.ensemble import RandomForestRegressor
from sklearn.inspection import permutation_importance

from .db import sql


def lot_frame() -> pd.DataFrame:
    df = sql("""
        SELECT l.lot_id, l.line, l.week, l.shift, l.room_humidity_pct AS humidity, l.dryer_temp_c AS dryer,
               l.coating_thickness_um AS thickness, l.material_lot, m.supplier, m.coa_viscosity_cp AS viscosity,
               s.total_count, d.qty AS coat_defects, d.qty::DOUBLE / s.total_count AS coat_rate,
               s.scrap_count
        FROM lot l JOIN material_lot m USING (material_lot) JOIN fact_shift_a s USING (lot_id)
        JOIN defect_count d ON d.lot_id = l.lot_id AND d.defect_code = 'COAT'
        WHERE l.line LIKE 'STRIP%'""")
    df["humidity_band"] = pd.cut(df.humidity, [0, 47, 52, 100], labels=["<47%", "47-52%", ">52%"])
    df["period"] = np.where(df.week < 14, "before S2 (wk 1-13)", "after S2 (wk 14-26)")
    return df


def pareto_shift(line: str = "STRIP-2") -> pd.DataFrame:
    d = sql(f"""SELECT d.defect_code, l.week >= 14 AS after, SUM(d.qty) AS qty, SUM(s.total_count) AS produced
                FROM defect_count d JOIN lot l USING (lot_id) JOIN fact_shift_a s USING (lot_id)
                WHERE d.line = '{line}' GROUP BY ALL""")
    d["ppm"] = d.qty / d.produced * 1e6
    t = d.pivot(index="defect_code", columns="after", values="ppm").rename(columns={False: "before_ppm", True: "after_ppm"})
    t["change_ppm"] = t.after_ppm - t.before_ppm
    return t.sort_values("after_ppm", ascending=False).round(0)


def stratify(df: pd.DataFrame) -> pd.DataFrame:
    a = df[df.week >= 14]
    t = a.groupby(["line", "supplier", "humidity_band"], observed=True).agg(
        lots=("lot_id", "count"), coat_rate=("coat_rate", "mean"), thickness=("thickness", "mean"))
    return t.reset_index()


def anova_thickness(df: pd.DataFrame) -> pd.DataFrame:
    a = df[df.week >= 14]
    m = smf.ols("thickness ~ C(supplier) * C(humidity_band) + C(line)", data=a).fit()
    t = sm.stats.anova_lm(m, typ=2)
    t["eta_sq"] = t.sum_sq / t.sum_sq.sum()
    return t.round(4)


def binomial_model(df: pd.DataFrame) -> tuple[pd.DataFrame, float]:
    """Quasi-binomial GLM on lot defect proportions weighted by units produced. The dispersion is
    estimated from Pearson chi-square: lots vary far more than a pure binomial allows, and ignoring
    that would make every p-value look absurdly significant."""
    d = df.copy()
    d["s2"] = (d.supplier == "S2").astype(int)
    d["hum_c"] = d.humidity - 47
    d["dryer_c"] = d.dryer - 85
    d["strip2"] = (d.line == "STRIP-2").astype(int)
    X = sm.add_constant(d[["s2", "hum_c", "dryer_c", "strip2"]].assign(s2_x_hum=d.s2 * d.hum_c))
    m = sm.GLM(d.coat_rate, X, family=sm.families.Binomial(), var_weights=d.total_count).fit(scale="X2")
    ci = m.conf_int()
    t = pd.DataFrame({"odds_ratio": np.exp(m.params), "ci_low": np.exp(ci[0]), "ci_high": np.exp(ci[1]),
                      "p_value": m.pvalues})
    return t.round(4), float(m.scale)


def viscosity_limit(df: pd.DataFrame, humidity: float = 47.0, max_mean_thickness: float = 10.3) -> dict:
    """Thickness model on CoA viscosity and humidity; the highest viscosity that keeps mean thickness in check."""
    m = smf.ols("thickness ~ viscosity * humidity + dryer", data=df).fit()
    grid = np.arange(380, 471, 1.0)
    pred = m.predict(pd.DataFrame({"viscosity": grid, "humidity": humidity, "dryer": 85.0}))
    ok = grid[pred <= max_mean_thickness]
    slope = m.params["viscosity"] + m.params["viscosity:humidity"] * humidity
    return {"r2": m.rsquared, "thickness_um_per_10cp_at_humidity": 10 * slope,
            "max_viscosity_cp": float(ok.max()) if len(ok) else None,
            "s1_mean_cp": float(df[df.supplier == "S1"].viscosity.mean()),
            "s2_mean_cp": float(df[df.supplier == "S2"].viscosity.mean())}


def driver_ranking(df: pd.DataFrame, seed: int = 0) -> pd.DataFrame:
    X = pd.DataFrame({"ink viscosity (CoA)": df.viscosity, "room humidity": df.humidity, "dryer temp": df.dryer,
                      "line (STRIP-2)": (df.line == "STRIP-2").astype(int), "week": df.week,
                      "shift": df["shift"].map({"A": 0, "B": 1, "C": 2})})
    y = df.coat_rate
    tr = (df.lot_id.str[-1] != "C") | (df.week % 2 == 0)          # simple hold-out: odd-week night shifts
    rf = RandomForestRegressor(n_estimators=300, min_samples_leaf=5, random_state=seed).fit(X[tr], y[tr])
    imp = permutation_importance(rf, X[~tr], y[~tr], n_repeats=20, random_state=seed)
    out = pd.DataFrame({"driver": X.columns, "importance": imp.importances_mean, "std": imp.importances_std})
    out["holdout_r2"] = rf.score(X[~tr], y[~tr])
    return out.sort_values("importance", ascending=False).reset_index(drop=True)


def excess_scrap(df: pd.DataFrame, unit_cost: float = 0.04) -> dict:
    base = df[df.week < 14].groupby("line").coat_rate.mean()
    a = df[df.week >= 14].copy()
    a["excess"] = (a.coat_rate - a.line.map(base)).clip(lower=0) * a.total_count
    return {"excess_units": int(a.excess.sum()), "excess_cost_eur": float(a.excess.sum() * unit_cost),
            "excess_units_s2": int(a[a.supplier == "S2"].excess.sum())}

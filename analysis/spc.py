"""Statistical process control: I-MR, X-bar/S and Laney p' charts, Western Electric rules, capability."""
import numpy as np
import pandas as pd
from scipy import stats

D2_2, D4_2 = 1.128, 3.267            # constants for moving range of 2
C4 = {5: 0.9400}
B3, B4 = {5: 0.0}, {5: 2.089}


def western_electric(x: np.ndarray, center: float, sigma: float) -> list[str]:
    """Rules 1-4. Returns, per point, the rules it triggers ('' if none)."""
    z = (np.asarray(x) - center) / sigma
    out = [set() for _ in z]
    for i in range(len(z)):
        if abs(z[i]) > 3:
            out[i].add("1")
        for side in (1, -1):
            if i >= 2 and sum(side * z[i - 2:i + 1] > 2) >= 2 and side * z[i] > 2:
                out[i].add("2")
            if i >= 4 and sum(side * z[i - 4:i + 1] > 1) >= 4 and side * z[i] > 1:
                out[i].add("3")
            if i >= 7 and all(side * z[i - 7:i + 1] > 0):
                out[i].add("4")
    return [",".join(sorted(s)) for s in out]


def imr(df: pd.DataFrame, col: str, baseline: pd.Series) -> tuple[pd.DataFrame, dict]:
    """Individuals chart with limits from a phase I baseline (boolean mask)."""
    x = df[col].to_numpy(float)
    base = x[baseline.to_numpy()]
    center = base.mean()
    mr_bar = np.abs(np.diff(base)).mean()
    sigma = mr_bar / D2_2
    lim = {"center": center, "sigma": sigma, "ucl": center + 3 * sigma, "lcl": center - 3 * sigma,
           "mr_bar": mr_bar, "mr_ucl": D4_2 * mr_bar}
    out = df.copy()
    out["mr"] = np.r_[np.nan, np.abs(np.diff(x))]
    out["rules"] = western_electric(x, center, sigma)
    out["signal"] = out.rules != ""
    return out, lim


def xbar_s(subgroups: pd.DataFrame, value: str, group: str, baseline_groups) -> tuple[pd.DataFrame, dict]:
    g = subgroups.groupby(group, sort=True)[value].agg(["mean", "std", "count"]).reset_index()
    n = int(g["count"].mode()[0])
    base = g[g[group].isin(baseline_groups)]
    xbb, sbar = base["mean"].mean(), base["std"].mean()
    sigma_x = sbar / C4[n] / np.sqrt(n)
    lim = {"center": xbb, "ucl": xbb + 3 * sigma_x, "lcl": xbb - 3 * sigma_x,
           "s_center": sbar, "s_ucl": B4[n] * sbar, "s_lcl": B3[n] * sbar, "n": n}
    g["rules"] = western_electric(g["mean"].to_numpy(), xbb, sigma_x)
    g["signal"] = g.rules != ""
    return g, lim


def laney_p(defects: pd.Series, n: pd.Series, baseline: pd.Series) -> pd.DataFrame:
    """Laney p' chart. With hundreds of thousands of units per subgroup an ordinary p-chart has
    limits so tight that nearly every point signals; Laney adjusts for between-subgroup variation."""
    p = defects / n
    pb = defects[baseline].sum() / n[baseline].sum()
    sig = np.sqrt(pb * (1 - pb) / n)
    z = (p - pb) / sig
    sigma_z = np.abs(np.diff(z[baseline].to_numpy())).mean() / D2_2
    out = pd.DataFrame({"p": p, "center": pb, "ucl": pb + 3 * sig * sigma_z,
                        "lcl": np.maximum(0, pb - 3 * sig * sigma_z),
                        "ucl_classic": pb + 3 * sig, "sigma_z": sigma_z})
    out["signal"] = out.p > out.ucl
    out["signal_classic"] = out.p > out.ucl_classic
    return out


def capability(x: np.ndarray, lsl: float, usl: float) -> dict:
    x = np.asarray(x, float)
    x = x[~np.isnan(x)]
    mean, sd = x.mean(), x.std(ddof=1)
    sigma_w = np.abs(np.diff(x)).mean() / D2_2
    ad = stats.anderson(x, dist="norm", method="interpolate")
    ppm = (stats.norm.cdf((lsl - mean) / sd) + stats.norm.sf((usl - mean) / sd)) * 1e6
    return {"n": len(x), "mean": mean, "sd_overall": sd, "sd_within": sigma_w,
            "cp": (usl - lsl) / (6 * sigma_w), "cpk": min(usl - mean, mean - lsl) / (3 * sigma_w),
            "pp": (usl - lsl) / (6 * sd), "ppk": min(usl - mean, mean - lsl) / (3 * sd),
            "expected_ppm_out": ppm, "observed_out": int(((x < lsl) | (x > usl)).sum()),
            "anderson_darling": float(ad.statistic), "ad_p_value": float(ad.pvalue), "normal_at_5pct": bool(ad.pvalue > 0.05)}

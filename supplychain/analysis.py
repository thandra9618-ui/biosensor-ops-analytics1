"""Supply chain analytics for the Site A strip lines: purchase orders and receipts, supplier delivery and quality
scorecard, total cost per material (price plus the scrap it causes), inventory policy and days of cover.

Purchase orders are generated to match the material lots already in ERP incoming QC (`material_lot`): every lot
received is one PO line, so delivery, quality and line results all join on the same keys.
"""
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
START = pd.Timestamp("2026-06-01")
SUPPLIERS = {   # contract terms (fictional): price, promised lead time, actual lead-time behaviour
    "S1": {"name": "Liffey Bioreagents", "material": "enzyme ink", "price_eur_per_kg": 62.0, "promised_days": 14, "lt_mean": 14.5, "lt_sd": 2.5, "late_tail": 0.05},
    "S2": {"name": "Rhine Enzymatics", "material": "enzyme ink", "price_eur_per_kg": 55.0, "promised_days": 10, "lt_mean": 9.0, "lt_sd": 1.5, "late_tail": 0.02},
    "S3": {"name": "Ohio Wire & Film", "material": "sensor filament", "price_eur_per_kg": 140.0, "promised_days": 21, "lt_mean": 24.0, "lt_sd": 6.0, "late_tail": 0.15},
}
STRIPS_PER_KG_INK = 52_000
SENSORS_PER_KG_FILAMENT = 9_000
SERVICE_LEVEL = 0.98
REVIEW_DAYS = 7


def purchase_orders(seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    ml = pd.read_parquet(DATA / "material_lot.parquet")
    lot = pd.read_parquet(DATA / "lot.parquet")
    shifts = pd.read_parquet(DATA / "production_shift.parquet")
    use = lot.merge(shifts[["lot_id", "total_count"]], on="lot_id").groupby("material_lot").total_count.sum()
    rows = []
    for r in ml.itertuples():
        sp = SUPPLIERS[r.supplier]
        receipt = START + pd.Timedelta(days=(r.received_week - 1) * 7 + int(rng.integers(0, 5)))
        lt = max(3, rng.normal(sp["lt_mean"], sp["lt_sd"]) + (rng.exponential(8) if rng.random() < sp["late_tail"] else 0))
        order = receipt - pd.Timedelta(days=round(lt))
        per_kg = STRIPS_PER_KG_INK if r.material == "enzyme ink" else SENSORS_PER_KG_FILAMENT
        planned_kg = max(5.0, round(use.get(r.material_lot, 0) / per_kg * rng.uniform(1.0, 1.15), 1))
        short = rng.random() < (0.06 if r.supplier == "S3" else 0.02)
        rows.append({"po_line": f"PO-{4500 + len(rows)}", "material_lot": r.material_lot, "supplier": r.supplier, "material": r.material,
                     "order_date": order.normalize(), "promised_date": (order + pd.Timedelta(days=sp["promised_days"])).normalize(),
                     "receipt_date": receipt.normalize(), "qty_ordered_kg": planned_kg,
                     "qty_received_kg": round(planned_kg * (rng.uniform(0.85, 0.95) if short else 1.0), 1),
                     "price_eur_per_kg": sp["price_eur_per_kg"]})
    po = pd.DataFrame(rows)
    po["lead_time_days"] = (po.receipt_date - po.order_date).dt.days
    po["on_time"] = po.receipt_date <= po.promised_date + pd.Timedelta(days=1)
    po["in_full"] = po.qty_received_kg >= 0.98 * po.qty_ordered_kg
    po["otif"] = po.on_time & po.in_full
    return po


def coating_ppm_by_supplier() -> pd.DataFrame:
    lot = pd.read_parquet(DATA / "lot.parquet")
    ml = pd.read_parquet(DATA / "material_lot.parquet")
    sh = pd.read_parquet(DATA / "production_shift.parquet")[["lot_id", "total_count"]]
    dc = pd.read_parquet(DATA / "defect_count.parquet")
    coat = dc[dc.defect_code.str.startswith("COAT")].groupby("lot_id").qty.sum() if dc.defect_code.str.startswith("COAT").any() else None
    if coat is None:                                          # fall back to the coating-related codes in dim_defect
        dd = pd.read_parquet(DATA / "dim_defect.parquet")
        codes = dd[dd.apply(lambda r: "coat" in " ".join(map(str, r.values)).lower(), axis=1)].iloc[:, 0]
        coat = dc[dc.defect_code.isin(codes)].groupby("lot_id").qty.sum()
    x = lot[lot.line.str.startswith("STRIP")].merge(ml[["material_lot", "supplier"]], on="material_lot").merge(sh, on="lot_id")
    x["coating_defects"] = x.lot_id.map(coat).fillna(0)
    return x


def scorecard(po: pd.DataFrame) -> pd.DataFrame:
    ml = pd.read_parquet(DATA / "material_lot.parquet")
    lsl, usl = 350, 470
    x = coating_ppm_by_supplier()
    s1_ppm = 1e6 * x[x.supplier == "S1"].coating_defects.sum() / x[x.supplier == "S1"].total_count.sum()
    rows = []
    for s, g in po.groupby("supplier"):
        sp = SUPPLIERS[s]
        visc = ml[(ml.supplier == s)].coa_viscosity_cp.dropna()
        cpk = min(usl - visc.mean(), visc.mean() - lsl) / (3 * visc.std()) if len(visc) > 2 else np.nan
        row = {"supplier": s, "name": sp["name"], "material": sp["material"], "po_lines": len(g), "otif": g.otif.mean(),
               "on_time": g.on_time.mean(), "in_full": g.in_full.mean(), "lead_time_mean": g.lead_time_days.mean(),
               "lead_time_sd": g.lead_time_days.std(), "lead_time_p90": g.lead_time_days.quantile(0.9),
               "incoming_reject_rate": (ml[ml.supplier == s].incoming_inspection != "accepted").mean(),
               "coa_viscosity_cpk": cpk, "price_eur_per_kg": sp["price_eur_per_kg"]}
        xs = x[x.supplier == s]
        if len(xs):
            ppm = 1e6 * xs.coating_defects.sum() / xs.total_count.sum()
            excess_per_kg = max(0.0, ppm - s1_ppm) / 1e6 * STRIPS_PER_KG_INK      # extra scrapped strips per kg of ink vs S1
            row.update({"coating_ppm": ppm, "scrap_cost_per_kg_vs_s1": excess_per_kg * 0.04,
                        "total_cost_per_kg": sp["price_eur_per_kg"] + excess_per_kg * 0.04})
        rows.append(row)
    return pd.DataFrame(rows)


def daily_consumption() -> pd.DataFrame:
    sh = pd.read_parquet(DATA / "production_shift.parquet")
    sh = sh[sh.site == "A"].copy()
    sh["material"] = np.where(sh.line.str.startswith("STRIP"), "enzyme ink", "sensor filament")
    sh["kg"] = np.where(sh.material == "enzyme ink", sh.total_count / STRIPS_PER_KG_INK, sh.total_count / SENSORS_PER_KG_FILAMENT)
    return sh.groupby(["material", pd.to_datetime(sh.date).dt.normalize().rename("date")]).kg.sum().rename("kg").reset_index()


def inventory(po: pd.DataFrame, cons: pd.DataFrame, opening_days: float = 12) -> pd.DataFrame:
    out = []
    for m, c in cons.groupby("material"):
        c = c.set_index("date").kg
        days = pd.date_range(c.index.min(), c.index.max())
        c = c.reindex(days, fill_value=0)
        rec = po[po.material == m].groupby("receipt_date").qty_received_kg.sum().reindex(days, fill_value=0)
        stock = opening_days * c.iloc[:28].mean()
        for d in days:
            stock = stock + rec[d] - c[d]
            fwd = c.loc[d:d + pd.Timedelta(days=13)].mean()
            out.append({"material": m, "date": d, "receipts_kg": rec[d], "consumed_kg": c[d], "on_hand_kg": stock,
                        "days_of_cover": stock / fwd if fwd > 0 else np.nan})
    return pd.DataFrame(out)


def policy(po: pd.DataFrame, cons: pd.DataFrame) -> pd.DataFrame:
    """Safety stock and reorder point per supplier/material (periodic review, demand and lead-time variability)."""
    z = stats.norm.ppf(SERVICE_LEVEL)
    rows = []
    for (s, m), g in po.groupby(["supplier", "material"]):
        d = cons[cons.material == m].set_index("date").kg
        d = d[d.index >= g.receipt_date.min()] if s == "S2" else d
        mu_d, sd_d = d.mean(), d.std()
        lt, sd_lt = g.lead_time_days.mean(), g.lead_time_days.std()
        exposure = lt + REVIEW_DAYS
        ss = z * np.sqrt(exposure * sd_d ** 2 + (mu_d ** 2) * sd_lt ** 2)
        rows.append({"supplier": s, "material": m, "avg_daily_use_kg": mu_d, "lead_time_mean_days": lt, "lead_time_sd_days": sd_lt,
                     "safety_stock_kg": ss, "safety_stock_days": ss / mu_d, "reorder_point_kg": mu_d * exposure + ss,
                     "share_of_ss_from_lead_time_variability": (mu_d ** 2 * sd_lt ** 2) / (exposure * sd_d ** 2 + mu_d ** 2 * sd_lt ** 2)})
    return pd.DataFrame(rows)


def working_capital(inv: pd.DataFrame, pol: pd.DataFrame, po: pd.DataFrame) -> pd.DataFrame:
    """Average stock held vs what the policy needs (safety stock + half an average order)."""
    rows = []
    for m, g in inv.groupby("material"):
        p = pol[pol.material == m].sort_values("safety_stock_kg", ascending=False).iloc[0]   # worst-case supplier sets the buffer
        q = po[po.material == m].qty_received_kg.mean()
        price = po[po.material == m].price_eur_per_kg.mean()
        target = p.safety_stock_kg + q / 2
        avg = g.on_hand_kg.mean()
        rows.append({"material": m, "avg_on_hand_kg": avg, "avg_days_of_cover": g.days_of_cover.mean(), "policy_avg_kg": target,
                     "policy_days_of_cover": target / p.avg_daily_use_kg, "excess_kg": max(0.0, avg - target),
                     "cash_tied_up_eur": max(0.0, avg - target) * price})
    return pd.DataFrame(rows)


def run() -> dict:
    po = purchase_orders()
    cons = daily_consumption()
    inv = inventory(po, cons)
    low = inv[inv.days_of_cover < 5].groupby("material").agg(days_below_5=("date", "count"), first=("date", "min"))
    mat_downtime = pd.read_parquet(DATA / "downtime_event.parquet")
    mat_downtime = mat_downtime[(mat_downtime.reason_code == "MAT") & (mat_downtime.site == "A")]
    pol = policy(po, cons)
    return {"po": po, "scorecard": scorecard(po), "policy": pol, "inventory": inv, "low_cover": low.reset_index(),
            "working_capital": working_capital(inv, pol, po),
            "mat_downtime_min": float(mat_downtime.duration_min.sum()), "mat_downtime_events": len(mat_downtime),
            "ppm_by_supplier": coating_ppm_by_supplier()}


if __name__ == "__main__":
    r = run()
    pd.set_option("display.width", 220)
    print(r["scorecard"].round(3).T)
    print(r["policy"].round(2).T)
    print(r["low_cover"]); print(r["working_capital"].round(1))
    print(r["inventory"].groupby("material").days_of_cover.describe())
    print(r["mat_downtime_min"], r["mat_downtime_events"])

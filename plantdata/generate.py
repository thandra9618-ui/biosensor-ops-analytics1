"""Generates six months of synthetic plant data.

Site A tables follow one standard; Site B arrives in its own legacy format (different column
names, reason codes, units and OEE definition) so it has to be harmonised before comparison.

Tables written to data/ (parquet):
  dim_line, dim_reason, dim_defect, material_lot, lot, production_shift, downtime_event,
  defect_count, historian (minute level, long format), ncr, siteb_raw_shift, siteb_raw_downtime
"""
import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent
CFG = yaml.safe_load(open(ROOT / "config" / "plant.yaml"))
START = pd.Timestamp(CFG["period"]["start"])
DAYS = CFG["period"]["weeks"] * 7
MIN = DAYS * 1440
SHIFT_MIN, BREAK = CFG["shift_minutes"], CFG["break_minutes"]

REASONS = pd.DataFrame([
    # code, description, category, planned?
    ("BRK", "Scheduled break", "Planned stop", True),
    ("PM", "Planned preventive maintenance", "Planned stop", True),
    ("CO", "Product changeover", "Changeover", False),
    ("WEB", "Web break", "Equipment failure", False),
    ("JAM", "Coater / feeder jam", "Equipment failure", False),
    ("DRY", "Dryer temperature alarm", "Equipment failure", False),
    ("VIS", "Vision system fault", "Equipment failure", False),
    ("MAT", "Material shortage", "Material / supply", False),
    ("QAH", "Quality hold awaiting release", "Quality", False),
    ("OPR", "Operator unavailable", "Labour", False),
    ("OTH", "Other / unspecified", "Other", False),
], columns=["reason_code", "description", "category", "is_planned"])

DEFECTS = pd.DataFrame([
    ("COAT", "Coating thickness / void defect", "test_strip"),
    ("SLIT", "Slitting edge defect", "test_strip"),
    ("PRNT", "Print misregistration", "test_strip"),
    ("CONT", "Particulate contamination", "test_strip"),
    ("VREJ", "Vision reject", "sensor"),
    ("ADHS", "Adhesive defect", "sensor"),
    ("NEED", "Filament / needle misalignment", "sensor"),
], columns=["defect_code", "description", "line_type"])

# unplanned stop profile per line type: (reason, events per shift, median minutes, lognormal sigma)
STOPS = {
    "test_strip": [("WEB", 0.9, 14, 0.6), ("JAM", 0.6, 9, 0.5), ("DRY", 0.25, 20, 0.6),
                   ("MAT", 0.15, 35, 0.7), ("QAH", 0.08, 60, 0.5), ("OPR", 0.1, 25, 0.5), ("OTH", 0.2, 8, 0.6)],
    "sensor": [("VIS", 1.1, 12, 0.6), ("JAM", 0.5, 8, 0.5), ("MAT", 0.15, 30, 0.7),
               ("QAH", 0.06, 55, 0.5), ("OPR", 0.12, 20, 0.5), ("OTH", 0.2, 7, 0.6)],
}


def week_of(day: int) -> int:
    return day // 7 + 1


def ambient(rng, minutes: np.ndarray) -> np.ndarray:
    """Outdoor-driven humidity component: slow weather fronts plus a daily cycle."""
    days = minutes / 1440
    fronts = np.interp(days, np.arange(0, DAYS + 3, 3), rng.normal(0, 2.5, DAYS // 3 + 2))
    return fronts + 1.5 * np.sin(2 * np.pi * (days - 0.6))


def build(seed: int = CFG["seed"]) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    minutes = np.arange(MIN)
    ts = START + pd.to_timedelta(minutes, unit="min")
    t_week = minutes // (1440 * 7) + 1
    amb = ambient(rng, minutes)

    # ---------------- historian base signals ----------------
    hist = {}
    for line, zone_mean in [("STRIP-1", 45.0), ("STRIP-2", 51.5)]:
        hum = zone_mean + amb + rng.normal(0, 0.8, MIN)
        if line == "STRIP-2":
            hum = np.where(t_week >= 22, 43.5 + 0.5 * amb + rng.normal(0, 0.8, MIN), hum)  # dehumidifier
        dryer = 85.0 + rng.normal(0, 0.35, MIN)
        if line == "STRIP-1":                                       # sensor drift weeks 9-10, recalibrated week 11
            day = minutes / 1440
            drift = np.clip(day - 56, 0, None) * 0.11
            dryer = np.where((day >= 56) & (day < 70), dryer + drift, dryer)
        hist[line] = {"room_humidity_pct": hum, "dryer_temp_c": dryer,
                      "line_speed_mpm": np.full(MIN, 42.0) + rng.normal(0, 0.4, MIN),
                      "web_tension_n": 118 + rng.normal(0, 1.5, MIN)}
    hist["SENSOR-1"] = {"room_humidity_pct": 40 + 0.3 * amb + rng.normal(0, 0.6, MIN),
                        "line_speed_mpm": np.full(MIN, 12.0) + rng.normal(0, 0.15, MIN)}

    # ---------------- material lots (supplier CoA) ----------------
    mats = []
    for i in range(70):                                            # supplier S1, whole period
        mats.append({"material_lot": f"E1{i:02d}", "material": "enzyme ink", "supplier": "S1",
                     "received_week": 1 + i * 26 // 70, "coa_viscosity_cp": round(rng.normal(402, 12), 1)})
    for i in range(30):                                            # supplier S2 from week 14
        mats.append({"material_lot": f"E2{i:02d}", "material": "enzyme ink", "supplier": "S2",
                     "received_week": 14 + i * 12 // 30, "coa_viscosity_cp": round(rng.normal(452, 9), 1)})
    for i in range(40):
        mats.append({"material_lot": f"F{i:03d}", "material": "sensor filament", "supplier": "S3",
                     "received_week": 1 + i * 26 // 40, "coa_viscosity_cp": np.nan})
    material = pd.DataFrame(mats)
    material["incoming_inspection"] = "accepted"                   # every lot within CoA spec 350-470 cP
    s1 = material[material.supplier == "S1"]
    s2 = material[material.supplier == "S2"]
    fil = material[material.supplier == "S3"]

    # ---------------- shifts, downtime, production, lots ----------------
    lines = CFG["site_a"]["lines"]
    shift_rows, events, lots, defects = [], [], [], []
    unlogged = []
    for line, meta in lines.items():
        ltype = meta["type"]
        for day in range(DAYS):
            wk = week_of(day)
            for s_i, shift in enumerate("ABC"):
                s0 = day * 1440 + 360 + s_i * 480                   # shift start minute (06:00, 14:00, 22:00)
                if s0 + SHIFT_MIN > MIN:
                    continue
                lot_id = f"{line.replace('-', '')}-{(START + pd.Timedelta(days=day)):%y%m%d}{shift}"
                stops = [("BRK", BREAK)]
                if day % 7 == {"STRIP-1": 1, "STRIP-2": 3, "SENSOR-1": 5}[line] and shift == "A":
                    stops.append(("PM", 120))
                # changeovers
                n_co = rng.poisson(0.7 if ltype == "test_strip" else 1.0)
                med_co = 32 if ltype == "test_strip" else (45 if wk < 18 else 28)
                stops += [("CO", float(rng.lognormal(np.log(med_co), 0.25))) for _ in range(n_co)]
                for code, rate, med, sig in STOPS[ltype]:
                    stops += [(code, float(rng.lognormal(np.log(med), sig))) for _ in range(rng.poisson(rate))]
                # place stops sequentially at random non-overlapping offsets
                total = sum(d for _, d in stops)
                if total > SHIFT_MIN * 0.8:
                    stops = stops[:2]
                    total = sum(d for _, d in stops)
                order = rng.permutation(len(stops))
                gaps = rng.dirichlet(np.ones(len(stops) + 1)) * (SHIFT_MIN - total)
                cursor = s0 + gaps[0]
                for k, idx in enumerate(order):
                    code, dur = stops[idx]
                    dur = round(dur, 1)
                    a, b = int(cursor), int(min(cursor + dur, s0 + SHIFT_MIN))
                    hist[line]["line_speed_mpm"][a:b] = 0.0
                    events.append({"site": "A", "line": line, "shift_lot": lot_id, "reason_code": code,
                                   "start_ts": START + pd.Timedelta(minutes=float(cursor)), "duration_min": dur})
                    cursor += dur + gaps[k + 1]
                # unlogged micro-stoppages: line stopped but nobody booked it in MES (data reliability check)
                if rng.random() < 0.03:
                    a = int(s0 + rng.uniform(60, 400))
                    d = int(rng.uniform(6, 15))
                    if hist[line]["line_speed_mpm"][a:a + d].min() > 0:
                        hist[line]["line_speed_mpm"][a:a + d] = 0.0
                        unlogged.append({"line": line, "start_ts": START + pd.Timedelta(minutes=a), "minutes": d})

                planned_stop = sum(d for c, d in stops if c in ("BRK", "PM"))
                downtime = sum(d for c, d in stops if c not in ("BRK", "PM"))
                ppt = SHIFT_MIN - planned_stop
                run = ppt - downtime
                perf = float(np.clip(rng.normal(0.91 if ltype == "test_strip" else 0.88, 0.025), 0.75, 0.99))
                total_count = int(run * meta["ideal_rate_per_min"] * perf)

                # lot process conditions from the historian over the shift
                seg = slice(s0, s0 + SHIFT_MIN)
                hum = float(hist[line]["room_humidity_pct"][seg].mean())
                lot = {"site": "A", "lot_id": lot_id, "line": line, "date": (START + pd.Timedelta(days=day)).date(),
                       "week": wk, "shift": shift, "room_humidity_pct": round(hum, 2)}
                if ltype == "test_strip":
                    use_s2 = wk >= 14 and rng.random() < 0.45
                    m = (s2 if use_s2 else s1)
                    m = m[m.received_week <= wk]
                    mlot = m.iloc[int(rng.integers(max(0, len(m) - 6), len(m)))]
                    dryer = float(hist[line]["dryer_temp_c"][seg].mean())
                    visc = mlot.coa_viscosity_cp
                    thick = (10.0 + 0.012 * (visc - 405) + 0.07 * max(0.0, hum - 47) * (visc > 435)
                             - 0.04 * (dryer - 85) + rng.normal(0, 0.28))
                    bias = 0.9 * (dryer - 85) + rng.normal(0, 1.0)
                    coat = 0.004 + 0.07 * max(0.0, thick - 10.3)
                    rates = {"COAT": coat, "SLIT": rng.normal(0.006, 0.0012), "PRNT": rng.normal(0.003, 0.0008),
                             "CONT": rng.normal(0.002, 0.0006)}
                    lot.update({"material_lot": mlot.material_lot, "dryer_temp_c": round(dryer, 3),
                                "coating_thickness_um": round(thick, 3), "sensitivity_bias_pct": round(bias, 2),
                                "sensor_sensitivity_na_mm": np.nan})
                    rework = 0
                else:
                    mlot = fil.iloc[min(len(fil) - 1, (wk - 1) * len(fil) // 26 + int(rng.integers(0, 2)))]
                    rates = {"VREJ": rng.normal(0.014, 0.003), "ADHS": rng.normal(0.006, 0.0015),
                             "NEED": rng.normal(0.004, 0.001)}
                    lot.update({"material_lot": mlot.material_lot, "dryer_temp_c": np.nan,
                                "coating_thickness_um": np.nan, "sensitivity_bias_pct": np.nan,
                                "sensor_sensitivity_na_mm": round(rng.normal(2.0, 0.07), 3)})
                    rework = None
                rejects = {k: int(rng.binomial(total_count, float(np.clip(v, 0, 0.5)))) for k, v in rates.items()}
                rejected = sum(rejects.values())
                if rework is None:                                  # sensor rejects partly reworked and pass
                    rework = int(rng.binomial(rejects["VREJ"], 0.55))
                for k, v in rejects.items():
                    defects.append({"site": "A", "lot_id": lot_id, "line": line, "defect_code": k, "qty": v})
                lots.append(lot)
                shift_rows.append({
                    "site": "A", "line": line, "lot_id": lot_id, "date": lot["date"], "week": wk, "shift": shift,
                    "shift_start": START + pd.Timedelta(minutes=s0), "scheduled_min": SHIFT_MIN,
                    "planned_stop_min": round(planned_stop, 1), "downtime_min": round(downtime, 1),
                    "run_min": round(run, 1), "ideal_rate_per_min": meta["ideal_rate_per_min"],
                    "total_count": total_count, "first_pass_good": total_count - rejected,
                    "reworked_good": rework, "scrap_count": rejected - rework,
                })

    # ---------------- historian long table ----------------
    hframes = []
    for line, tags in hist.items():
        for tag, vals in tags.items():
            hframes.append(pd.DataFrame({"ts": ts, "line": line, "tag": tag, "value": vals.astype("float32")}))
    historian = pd.concat(hframes, ignore_index=True)
    historian["line"] = historian.line.astype("category")
    historian["tag"] = historian.tag.astype("category")

    lot_df = pd.DataFrame(lots)
    shift_df = pd.DataFrame(shift_rows)
    defect_df = pd.DataFrame(defects)

    # ---------------- NCRs and CAPAs (QMS) ----------------
    coat = defect_df[defect_df.defect_code == "COAT"].merge(shift_df[["lot_id", "total_count"]], on="lot_id")
    coat["rate"] = coat.qty / coat.total_count
    ncrs = []
    trig = coat[coat.rate > 0.03].merge(lot_df[["lot_id", "date", "week"]], on="lot_id")
    oos = lot_df[(lot_df.coating_thickness_um > 11.5) | (lot_df.sensitivity_bias_pct.abs() > 4)]
    for r in pd.concat([trig[["lot_id", "line", "date", "week"]], oos[["lot_id", "line", "date", "week"]]]) \
            .drop_duplicates("lot_id").itertuples():
        opened = pd.Timestamp(r.date) + pd.Timedelta(days=1)
        age = int(rng.gamma(4, 6))
        closed = opened + pd.Timedelta(days=age)
        ncrs.append({"ncr_id": f"NCR-{len(ncrs) + 1:04d}", "lot_id": r.lot_id, "line": r.line, "opened": opened.date(),
                     "closed": closed.date() if closed < START + pd.Timedelta(days=DAYS) else None,
                     "category": "Product nonconformance", "disposition": rng.choice(["scrap", "rework", "use-as-is"],
                                                                                      p=[0.6, 0.25, 0.15]),
                     "capa_id": None})
    ncr = pd.DataFrame(ncrs)
    if len(ncr):
        ncr["capa_id"] = np.where(pd.to_datetime(ncr.opened) >= START + pd.Timedelta(weeks=13), "CAPA-0112", None)

    # ---------------- Site B: legacy format ----------------
    siteb_shift, siteb_dt = [], []
    code_map_b = {"MECH-01": 0.9, "MECH-02": 0.5, "ELEC-03": 0.25, "MAT-04": 0.2, "QA-05": 0.07, "LAB-06": 0.1,
                  "MISC-99": 0.25}
    medians_b = {"MECH-01": 15, "MECH-02": 10, "ELEC-03": 22, "MAT-04": 40, "QA-05": 55, "LAB-06": 25, "MISC-99": 9}
    for line, meta in CFG["site_b"]["lines"].items():
        for day in range(DAYS):
            for shift_no in (1, 2, 3):
                dts = [("PLN-BRK", BREAK)]
                if day % 7 == 2 and shift_no == 1:
                    dts.append(("PLN-PM", 120))
                dts += [("CHG-OVR", float(rng.lognormal(np.log(30), 0.25))) for _ in range(rng.poisson(0.8))]
                for code, rate in code_map_b.items():
                    dts += [(code, float(rng.lognormal(np.log(medians_b[code]), 0.6))) for _ in range(rng.poisson(rate))]
                while sum(d for _, d in dts) > SHIFT_MIN * 0.8:
                    dts.pop()
                down_all = sum(d for _, d in dts)
                run = SHIFT_MIN - down_all
                perf = float(np.clip(rng.normal(0.90, 0.03), 0.7, 0.99))
                units = int(run * meta["ideal_rate_per_min"] * perf)
                rej = int(rng.binomial(units, 0.014))
                d = (START + pd.Timedelta(days=day)).date()
                siteb_shift.append({"PLANT": "B", "LINE_ID": line, "PROD_DATE": d.isoformat(), "SHIFT_NO": shift_no,
                                    "SHIFT_HRS": 8.0, "RUN_HRS": round(run / 60, 3),
                                    "BOXES_GOOD": (units - rej) // 50, "UNITS_REJECTED": rej,
                                    "RATED_SPEED_UPM": meta["ideal_rate_per_min"],
                                    "OEE_REPORTED": round(run / SHIFT_MIN * perf * (units - rej) / units, 4)})
                for code, dur in dts:
                    siteb_dt.append({"LINE_ID": line, "PROD_DATE": d.isoformat(), "SHIFT_NO": shift_no,
                                     "STOP_CODE": code, "STOP_HRS": round(dur / 60, 4)})

    return {
        "dim_line": pd.DataFrame([{"site": "A", "line": k, **v} for k, v in lines.items()] +
                                 [{"site": "B", "line": k, **v} for k, v in CFG["site_b"]["lines"].items()]),
        "dim_reason": REASONS, "dim_defect": DEFECTS, "material_lot": material, "lot": lot_df,
        "production_shift": shift_df, "downtime_event": pd.DataFrame(events), "defect_count": defect_df,
        "historian": historian, "ncr": ncr, "siteb_raw_shift": pd.DataFrame(siteb_shift),
        "siteb_raw_downtime": pd.DataFrame(siteb_dt), "_unlogged_stops": pd.DataFrame(unlogged),
    }


def write_tables(tables: dict, out: Path) -> None:
    out.mkdir(exist_ok=True)
    for name, df in tables.items():
        if name.startswith("_"):
            continue
        df = df.copy()
        for c in df.select_dtypes(include=["datetime64"]).columns:
            df[c] = df[c].astype("datetime64[us]")       # Spark 3.5 cannot read nanosecond parquet timestamps
        df.to_parquet(out / f"{name}.parquet", index=False)


def main() -> None:
    tables = build()
    write_tables(tables, ROOT / "data")
    print({k: len(v) for k, v in tables.items()})


if __name__ == "__main__":
    main()

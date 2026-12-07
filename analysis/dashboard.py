"""Self-contained HTML site performance dashboard."""
import html

import pandas as pd

from . import charts as C


def _t(df: pd.DataFrame, fmt: dict | None = None) -> str:
    fmt = fmt or {}
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in df.columns)
    rows = []
    for r in df.itertuples(index=False):
        cells = []
        for c, v in zip(df.columns, r):
            if c in fmt and pd.notna(v):
                cells.append(f'<td class="num">{fmt[c].format(v)}</td>')
            elif isinstance(v, float):
                cells.append(f'<td class="num">{"" if pd.isna(v) else f"{v:,.2f}"}</td>')
            else:
                cells.append(f"<td>{html.escape(str(v))}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return f'<div class="wrap"><table><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def _img(b64: str, alt: str) -> str:
    return f'<figure><img src="data:image/png;base64,{b64}" alt="{html.escape(alt)}"></figure>'


def build(r: dict, path) -> None:
    per = r["oee_period"]
    a = per[per.site == "A"]
    cards = "".join(
        f'<div class="card"><div class="k">{x.line}</div><div class="big">{x.oee:.1%}</div><div class="sub">OEE, 26 weeks</div>'
        f'<div class="row"><span>Availability</span><b>{x.availability:.1%}</b></div>'
        f'<div class="row"><span>Performance</span><b>{x.performance:.1%}</b></div>'
        f'<div class="row"><span>Quality (first pass)</span><b>{x.quality:.1%}</b></div></div>' for x in a.itertuples())
    sp, rca, sm, dh = r["spc"], r["rca"], r["smed"], r["dehumidifier"]
    v = rca["viscosity"]
    findings = [
        ("Coating defects on both strip lines rose from week 14, when ink supplier S2 was introduced.",
         f"Laney p' chart signals from week {sp['laney_first_signal_week']['STRIP-2']}. Coating defects on STRIP-2 went from "
         f"{rca['pareto_shift'].loc['COAT', 'before_ppm']:,.0f} to {rca['pareto_shift'].loc['COAT', 'after_ppm']:,.0f} ppm; "
         f"other defect types did not move."),
        ("Root cause: S2 ink sits at the top of the viscosity spec, and high room humidity makes it worse.",
         f"S2 lots average {v['s2_mean_cp']:.0f} cP against {v['s1_mean_cp']:.0f} cP for S1, all inside the 350-470 cP CoA spec. "
         f"Odds of a coating defect are {rca['glm'].loc['s2', 'odds_ratio']:.1f}x higher on S2 ink and rise a further "
         f"{(rca['glm'].loc['s2_x_hum', 'odds_ratio'] - 1):.0%} per extra point of humidity; humidity has no significant effect on S1 ink."),
        ("Recommendation: tighten the ink viscosity limit to about "
         f"{v['max_viscosity_cp']:.0f} cP and keep strip rooms below 47% humidity.",
         f"Excess coating scrap since week 14: {rca['excess']['excess_units'] / 1e6:.1f} million strips "
         f"(€{rca['excess']['excess_cost_eur']:,.0f} at standard cost), {rca['excess']['excess_units_s2'] / rca['excess']['excess_units']:.0%} of it on S2 lots."),
        ("The STRIP-2 dehumidifier worked.",
         f"On S2-ink lots, coating defects fell by {-dh['did_effect']:.1%} points more than on STRIP-1, which had no change "
         f"(difference-in-differences, 95% CI {-dh['did_ci95'][1]:.1%} to {-dh['did_ci95'][0]:.1%})."),
        ("The SENSOR-1 SMED project cut changeovers from "
         f"{sm['median_before_min']:.0f} to {sm['median_after_min']:.0f} minutes.",
         f"Median change {sm['median_change_min']:.1f} min (95% CI {sm['ci95'][0]:.1f} to {sm['ci95'][1]:.1f}); "
         f"availability up {sm['its_level_change_availability']:.1%} points (interrupted time series, p={sm['its_p']:.3f}); "
         f"about {sm['capacity_hours_per_year']:,.0f} production hours a year recovered."),
        ("SPC caught the STRIP-1 dryer sensor drift before any lot went out of specification.",
         f"X-bar chart signal in week {sp['dryer_first_signal_week']}; the worst sensitivity bias during the drift was "
         f"{sp['dryer_bias_max_pct']:.1f}% against a ±4% limit."),
        ("31 line stops were never booked in MES.",
         f"Found by matching the line-speed tag ({r['historian_rows'] / 1e6:.1f} million historian rows) against MES downtime events. "
         f"Raised with the data engineering team as a data reliability issue."),
    ]
    fhtml = "".join(f"<li><b>{html.escape(h)}</b><br><span>{html.escape(d)}</span></li>" for h, d in findings)
    cap = sp["capability"][["line", "attribute", "period", "n", "mean", "cpk", "ppk", "observed_out"]].copy()
    cap["status"] = cap.cpk.map(lambda c: "capable (≥1.33)" if c >= 1.33 else ("marginal (1.0-1.33)" if c >= 1 else "not capable (<1.0)"))
    glm = rca["glm"].reset_index().rename(columns={"index": "term"})
    glm["term"] = glm.term.map({"const": "baseline odds", "s2": "S2 ink", "hum_c": "humidity, per point above 47%",
                                "dryer_c": "dryer temp, per °C above 85", "strip2": "STRIP-2 line", "s2_x_hum": "S2 ink × humidity"})
    drivers = rca["drivers"][["driver", "importance", "std"]].rename(
        columns={"importance": "drop in hold-out R² when shuffled", "std": "std over 20 shuffles"})
    ncr = r["ncr"]
    pareto_a = r["pareto"][r["pareto"].site == "A"]
    top = pareto_a.groupby("line").head(1)[["line", "description", "minutes", "share"]]
    site_tbl = per[per.line.str.startswith("STRIP")][["site", "line", "availability", "performance", "quality", "oee",
                                                      "oee_as_reported_by_site"]]

    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Site A Operations Analytics</title>
<style>
:root{{--bg:#f7f7f8;--fg:#191919;--muted:#666;--card:#fff;--line:#e3e3e6;--accent:#257de0}}
@media (prefers-color-scheme:dark){{:root:where(:not([data-theme="light"])){{--bg:#121214;--fg:#efefef;--muted:#9c9c9c;--card:#1d1d20;--line:#2e2e33;--accent:#338ced}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}}
main{{max-width:1120px;margin:0 auto;padding:24px 16px 56px}}
h1{{font-size:24px;margin:0}} h2{{font-size:17px;margin:34px 0 10px}} .muted{{color:var(--muted)}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px;margin-top:16px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px}}
.k{{font-weight:700;color:var(--accent)}} .big{{font-size:28px;font-weight:700}} .sub{{color:var(--muted);font-size:13px;margin-bottom:6px}}
.row{{display:flex;justify-content:space-between;font-size:14px;border-top:1px solid var(--line);padding-top:4px}}
ol.find{{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px 18px 14px 38px;margin:0}}
ol.find li{{margin:6px 0}} ol.find span{{color:var(--muted);font-size:14px}}
.grid2{{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:12px}}
figure{{margin:0;background:#fff;border:1px solid var(--line);border-radius:8px;padding:8px}} figure img{{width:100%;display:block}}
.wrap{{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:8px;margin-top:10px}}
table{{border-collapse:collapse;width:100%;font-size:13px}} th,td{{padding:6px 10px;border-bottom:1px solid var(--line);text-align:left;white-space:nowrap}}
th{{color:var(--muted);font-weight:600}} td.num{{text-align:right;font-variant-numeric:tabular-nums}}
@media (max-width:520px){{.grid2{{grid-template-columns:1fr}}}}
</style></head><body><main>
<h1>Site A operations analytics · June to November 2026</h1>
<div class="muted">Synthetic biosensor plant (test strip and sensor lines). MES, historian, LIMS and QMS data; Site B harmonised to the network metric standard.</div>
<div class="cards">{cards}</div>

<h2>Key findings for site leadership</h2><ol class="find">{fhtml}</ol>

<h2>Performance</h2>
{_img(C.oee_trend(r["oee_weekly"]), "Weekly OEE by line")}
<div class="grid2" style="margin-top:12px">{_img(C.pareto(r["pareto"], "STRIP-2"), "Downtime Pareto STRIP-2")}{_img(C.pareto(r["pareto"], "SENSOR-1"), "Downtime Pareto SENSOR-1")}</div>
{_t(top, {"minutes": "{:,.0f}", "share": "{:.0%}"})}

<h2>Statistical process control</h2>
{_img(C.laney_chart(sp["laney"]), "Laney p chart")}
<div style="margin-top:12px">{_img(C.imr_chart(*sp["imr_STRIP-2"], "coating_thickness_um", "STRIP-2 coating thickness, I-MR chart (µm)", {"lsl": 8.5, "usl": 11.5}), "I-MR chart")}</div>
<div style="margin-top:12px">{_img(C.xbar_chart(*sp["xbar_dryer"], "STRIP-1 dryer temperature, X-bar chart"), "X-bar chart")}</div>
<h2>Process capability</h2>
{_t(cap, {"mean": "{:.3f}", "cpk": "{:.2f}", "ppk": "{:.2f}"})}

<h2>Root cause: coating defects</h2>
<div class="grid2">{_img(C.stratification(rca["stratify"]), "Stratification")}{_img(C.did_chart(dh["cells"]), "Dehumidifier effect")}</div>
{_t(glm, {"odds_ratio": "{:.4g}", "ci_low": "{:.4g}", "ci_high": "{:.4g}", "p_value": "{:.4f}"})}
<div class="muted" style="font-size:13px;margin-top:6px">Quasi-binomial GLM on lot defect counts; dispersion {rca['dispersion']:,.0f}. Random forest cross-check (hold-out R² {rca['drivers'].holdout_r2.iloc[0]:.2f}), permutation importance:</div>
{_t(drivers, {"drop in hold-out R² when shuffled": "{:.3f}", "std over 20 shuffles": "{:.3f}"})}

<h2>Improvement projects</h2>
<div class="grid2">{_img(C.smed_chart(r["changeover"]), "SMED")}{_img(C.site_compare(per), "Site comparison")}</div>

<h2>Network comparison (metric standardisation)</h2>
{_t(site_tbl, {"availability": "{:.1%}", "performance": "{:.1%}", "quality": "{:.1%}", "oee": "{:.1%}", "oee_as_reported_by_site": "{:.1%}"})}
<div class="muted" style="font-size:13px;margin-top:6px">Site B's own OEE uses the whole shift as the time base, so breaks and planned maintenance count as losses. On the network definition, its strip lines run at the same OEE as Site A.</div>

<h2>Quality system</h2>
{_t(ncr, {"avg_age_days": "{:.1f}"})}
</main></body></html>"""
    path.write_text(page)

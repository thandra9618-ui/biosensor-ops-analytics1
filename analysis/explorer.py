"""Self-service operations explorer: one HTML file, vanilla JavaScript + SVG, no libraries or server.

Users filter by site, line and week range and pick a metric. KPIs are recomputed in the browser from summed
components (run time, planned production time, ideal minutes, good and total units), the same roll-up rule as the
SQL layer, so a filtered OEE is never an average of averages.
"""
import json
from pathlib import Path

import pandas as pd

from analysis import db


def payload(supply: dict, adopt: dict) -> dict:
    wk = db.sql("""
        SELECT site, line, week, SUM(run_min) run, SUM(scheduled_min - planned_stop_min) ppt,
               SUM(total_count / ideal_rate_per_min) ideal, SUM(first_pass_good) good, SUM(total_count) total, SUM(scrap_count) scrap
        FROM fact_shift GROUP BY ALL ORDER BY site, line, week""")
    coat = db.sql("""
        SELECT l.line, l.week, SUM(d.qty) coat FROM defect_count d JOIN lot l USING (lot_id)
        WHERE d.defect_code = 'COAT' GROUP BY ALL""")
    wk = wk.merge(coat, on=["line", "week"], how="left").fillna({"coat": 0})
    dt = db.sql("""
        WITH ev AS (
            SELECT site, line, CAST(start_ts AS DATE) AS d, reason_code, duration_min FROM downtime_event
            UNION ALL
            SELECT 'B' AS site, line, date AS d, reason_code, duration_min FROM siteb_stop_std)
        SELECT ev.site, ev.line, CAST(floor(date_diff('day', DATE '2026-06-01', ev.d) / 7) + 1 AS INTEGER) AS week,
               r.category, SUM(ev.duration_min) AS minutes
        FROM ev JOIN dim_reason r USING (reason_code) WHERE NOT r.is_planned GROUP BY ALL""")
    inv = supply["inventory"].copy()
    inv["date"] = inv.date.dt.strftime("%Y-%m-%d")
    sc = supply["scorecard"][["supplier", "name", "material", "otif", "lead_time_mean", "lead_time_sd", "coa_viscosity_cpk", "price_eur_per_kg", "total_cost_per_kg"]]
    return {"weekly": wk.round(3).to_dict(orient="records"), "downtime": dt.round(1).to_dict(orient="records"),
            "inventory": inv[["material", "date", "days_of_cover"]].round(2).to_dict(orient="records"),
            "scorecard": json.loads(sc.round(3).to_json(orient="records")),
            "adoption": adopt["weekly"].round(3).to_dict(orient="records")}


PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Operations Explorer</title><style>
:root{--ink:#191919;--muted:#666;--line:#e3e3e3;--bg:#f7f7f6;--card:#fff;--grid:#ececec;--c1:#257de0;--c2:#f47230;--c3:#00b894;--c4:#8e5ad4;--c5:#d9a400}
@media (prefers-color-scheme:dark){:root{--ink:#eee;--muted:#aaa;--line:#333;--bg:#151515;--card:#1e1e1e;--grid:#2c2c2c}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
.wrap{max-width:1200px;margin:auto;padding:20px 16px 40px}h1{font-size:20px;margin:0}.sub{color:var(--muted);font-size:13px;margin:2px 0 14px}
.filters{display:flex;flex-wrap:wrap;gap:14px;align-items:end;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px}
.filters label{font-size:12px;color:var(--muted);display:block;margin-bottom:3px}.filters select,.filters input[type=number]{padding:5px 6px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--ink)}
.chk{display:flex;gap:10px;flex-wrap:wrap}.chk label{color:var(--ink);font-size:13px;display:flex;align-items:center;gap:4px;margin:0}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin:12px 0}.tile{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 12px}
.tile .l{font-size:11px;color:var(--muted)}.tile .v{font-size:20px;font-weight:600}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(360px,1fr));gap:12px}.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px;position:relative}
.card h2{font-size:13px;margin:0 0 6px}svg{width:100%;height:auto;display:block}.axis text{fill:var(--muted);font-size:10px}.axis line,.axis path{stroke:var(--line)}
.legend{display:flex;gap:12px;flex-wrap:wrap;font-size:12px;margin-top:4px}.legend span::before{content:"";display:inline-block;width:10px;height:3px;margin-right:4px;vertical-align:middle;background:var(--k)}
.tip{position:absolute;pointer-events:none;background:var(--ink);color:var(--card);font-size:12px;padding:4px 7px;border-radius:5px;display:none;white-space:nowrap}
table{border-collapse:collapse;width:100%;font-size:12px}th,td{text-align:left;padding:5px 7px;border-bottom:1px solid var(--line);white-space:nowrap}.tw{overflow-x:auto}
button{padding:6px 10px;border:1px solid var(--c1);background:var(--c1);color:#fff;border-radius:6px;cursor:pointer}
</style></head><body><div class="wrap">
<h1>Operations Explorer</h1><div class="sub">Fictional two-site biosensor network &middot; synthetic data &middot; filter, compare lines, download what you see</div>
<div class="filters">
 <div><label>Site</label><select id="site"><option value="all">All</option><option>A</option><option>B</option></select></div>
 <div><label>Lines</label><div class="chk" id="lines"></div></div>
 <div><label>Weeks</label><input id="w0" type="number" min="1" max="26" value="1"> to <input id="w1" type="number" min="1" max="26" value="26"></div>
 <div><label>Metric</label><select id="metric"><option value="oee">OEE</option><option value="availability">Availability</option><option value="performance">Performance</option><option value="quality">Quality (first pass)</option><option value="coat_ppm">Coating defects (ppm)</option></select></div>
 <div><button id="csv">Download CSV</button></div>
</div>
<div class="tiles" id="tiles"></div>
<div class="grid">
 <div class="card"><h2 id="t1">Weekly trend</h2><svg id="trend" viewBox="0 0 560 260"></svg><div class="legend" id="leg"></div><div class="tip" id="tip"></div></div>
 <div class="card"><h2>Unplanned downtime by category (filtered)</h2><svg id="pareto" viewBox="0 0 560 260"></svg></div>
 <div class="card"><h2>Enzyme ink and filament: days of cover</h2><svg id="cover" viewBox="0 0 560 220"></svg><div class="legend" id="leg2"></div></div>
 <div class="card"><h2>Supplier scorecard</h2><div class="tw" id="sc"></div></div>
</div>
</div>
<script>
const D = __DATA__;
const COLORS = ["var(--c1)","var(--c2)","var(--c3)","var(--c4)","var(--c5)"];
const ALL_LINES = [...new Set(D.weekly.map(r => r.line))];
const lineColor = l => COLORS[ALL_LINES.indexOf(l) % COLORS.length];   // colour follows the line, never its rank
const $ = id => document.getElementById(id);
$("lines").innerHTML = ALL_LINES.map(l => `<label><input type="checkbox" value="${l}" checked>${l}</label>`).join("");
const pct = v => (100 * v).toFixed(1) + "%";

function state() {
  const site = $("site").value, w0 = +$("w0").value, w1 = +$("w1").value;
  const lines = [...document.querySelectorAll("#lines input:checked")].map(i => i.value);
  return {site, w0: Math.min(w0, w1), w1: Math.max(w0, w1), lines, metric: $("metric").value};
}
function rows(s) { return D.weekly.filter(r => (s.site === "all" || r.site === s.site) && s.lines.includes(r.line) && r.week >= s.w0 && r.week <= s.w1); }
function rollup(rs) {   // sum components, then divide
  const t = rs.reduce((a, r) => { for (const k of ["run","ppt","ideal","good","total","scrap","coat"]) a[k] = (a[k] || 0) + r[k]; return a; }, {});
  const av = t.run / t.ppt, pe = t.ideal / t.run, qu = t.good / t.total;
  return {availability: av, performance: pe, quality: qu, oee: av * pe * qu, coat_ppm: 1e6 * t.coat / t.total, units: t.total, scrap: t.scrap};
}
function axes(svg, x0, x1, y0, y1, W, H, m, fmtY) {
  let g = `<g class="axis">`;
  for (let i = 0; i <= 4; i++) { const v = y0 + (y1 - y0) * i / 4, y = H - m.b - (H - m.t - m.b) * i / 4;
    g += `<line x1="${m.l}" x2="${W - m.r}" y1="${y}" y2="${y}" stroke="var(--grid)"/><text x="${m.l - 6}" y="${y + 3}" text-anchor="end">${fmtY(v)}</text>`; }
  const step = Math.max(1, Math.ceil((x1 - x0) / 10));
  for (let w = x0; w <= x1; w += step) { const x = m.l + (W - m.l - m.r) * (w - x0) / Math.max(1, x1 - x0); g += `<text x="${x}" y="${H - m.b + 14}" text-anchor="middle">${w}</text>`; }
  return g + `</g>`;
}
function trend(s) {
  const W = 560, H = 260, m = {l: 48, r: 12, t: 10, b: 26}, svg = $("trend");
  const series = s.lines.filter(l => s.site === "all" || D.weekly.some(r => r.line === l && r.site === s.site)).map(l => {
    const pts = []; for (let w = s.w0; w <= s.w1; w++) { const rs = rows(s).filter(r => r.line === l && r.week === w); if (rs.length) pts.push([w, rollup(rs)[s.metric]]); }
    return {l, pts}; }).filter(x => x.pts.length);
  const vals = series.flatMap(x => x.pts.map(p => p[1]));
  if (!vals.length) { svg.innerHTML = `<text x="280" y="130" text-anchor="middle" fill="var(--muted)">No data for this selection</text>`; $("leg").innerHTML = ""; return; }
  let y0 = Math.min(...vals), y1 = Math.max(...vals); const pad = (y1 - y0) * 0.1 || 0.01; y0 -= pad; y1 += pad;
  const fmt = s.metric === "coat_ppm" ? (v => Math.round(v).toLocaleString()) : (v => (100 * v).toFixed(0) + "%");
  const X = w => m.l + (W - m.l - m.r) * (w - s.w0) / Math.max(1, s.w1 - s.w0), Y = v => H - m.b - (H - m.t - m.b) * (v - y0) / (y1 - y0);
  let out = axes(svg, s.w0, s.w1, y0, y1, W, H, m, fmt);
  for (const x of series) out += `<path d="${x.pts.map((p, i) => (i ? "L" : "M") + X(p[0]) + "," + Y(p[1])).join("")}" fill="none" stroke="${lineColor(x.l)}" stroke-width="2"/>`;
  out += `<rect x="${m.l}" y="${m.t}" width="${W - m.l - m.r}" height="${H - m.t - m.b}" fill="transparent" id="hit"/>`;
  svg.innerHTML = out;
  $("leg").innerHTML = series.map(x => `<span style="--k:${lineColor(x.l)}">${x.l}</span>`).join("");
  $("t1").textContent = "Weekly " + $("metric").selectedOptions[0].text + " by line";
  const tip = $("tip");
  svg.querySelector("#hit").onmousemove = e => {
    const r = svg.getBoundingClientRect(), xv = (e.clientX - r.left) / r.width * W;
    const w = Math.round(s.w0 + (xv - m.l) / (W - m.l - m.r) * (s.w1 - s.w0));
    const lines = series.map(x => { const p = x.pts.find(p => p[0] === w); return p ? `${x.l}: ${fmt(p[1])}` : null; }).filter(Boolean);
    if (!lines.length) { tip.style.display = "none"; return; }
    tip.innerHTML = `Week ${w}<br>` + lines.join("<br>"); tip.style.display = "block";
    tip.style.left = (e.clientX - r.left + 24) + "px"; tip.style.top = (e.clientY - r.top + 10) + "px";
  };
  svg.querySelector("#hit").onmouseleave = () => tip.style.display = "none";
}
function pareto(s) {
  const W = 560, H = 260, m = {l: 130, r: 50, t: 6, b: 10}, svg = $("pareto");
  const agg = {}; D.downtime.filter(r => (s.site === "all" || r.site === s.site) && s.lines.includes(r.line) && r.week >= s.w0 && r.week <= s.w1)
    .forEach(r => agg[r.category] = (agg[r.category] || 0) + r.minutes);
  const items = Object.entries(agg).sort((a, b) => b[1] - a[1]), max = Math.max(1, ...items.map(i => i[1])), tot = items.reduce((a, i) => a + i[1], 0);
  const bh = (H - m.t - m.b) / Math.max(1, items.length);
  svg.innerHTML = items.map(([k, v], i) => { const y = m.t + i * bh, w = (W - m.l - m.r) * v / max;
    return `<text x="${m.l - 6}" y="${y + bh / 2 + 4}" text-anchor="end" fill="var(--ink)" font-size="11">${k}</text>
            <rect x="${m.l}" y="${y + 4}" width="${w}" height="${bh - 8}" rx="3" fill="var(--c1)"><title>${k}: ${Math.round(v).toLocaleString()} min</title></rect>
            <text x="${m.l + w + 4}" y="${y + bh / 2 + 4}" fill="var(--muted)" font-size="10">${(100 * v / tot).toFixed(0)}%</text>`; }).join("");
}
function cover() {
  const W = 560, H = 220, m = {l: 40, r: 12, t: 8, b: 22}, svg = $("cover"), mats = [...new Set(D.inventory.map(r => r.material))];
  const days = [...new Set(D.inventory.map(r => r.date))].sort(), ys = D.inventory.map(r => r.days_of_cover);
  const y1 = Math.max(...ys) * 1.05, X = i => m.l + (W - m.l - m.r) * i / (days.length - 1), Y = v => H - m.b - (H - m.t - m.b) * v / y1;
  let out = `<g class="axis">` + [0, 10, 20, 30].filter(v => v < y1).map(v => `<line x1="${m.l}" x2="${W - m.r}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--grid)"/><text x="${m.l - 6}" y="${Y(v) + 3}" text-anchor="end">${v}d</text>`).join("")
    + days.filter((d, i) => d.endsWith("-01")).map(d => `<text x="${X(days.indexOf(d))}" y="${H - 6}" text-anchor="middle">${new Date(d).toLocaleString("en", {month: "short"})}</text>`).join("") + `</g>`;
  mats.forEach((mt, k) => { const pts = D.inventory.filter(r => r.material === mt);
    out += `<path d="${pts.map((p, i) => (i ? "L" : "M") + X(days.indexOf(p.date)) + "," + Y(p.days_of_cover)).join("")}" fill="none" stroke="${COLORS[k]}" stroke-width="1.6"/>`; });
  svg.innerHTML = out; $("leg2").innerHTML = mats.map((mt, k) => `<span style="--k:${COLORS[k]}">${mt}</span>`).join("");
}
function scorecard() {
  const f = (v, t) => v === null || v === undefined ? "" : t === "p" ? pct(v) : t === "e" ? "€" + v.toFixed(0) : v.toFixed(t === "2" ? 2 : 1);
  $("sc").innerHTML = `<table><tr><th>Supplier</th><th>Material</th><th>OTIF</th><th>Lead time</th><th>Viscosity Cpk</th><th>Price /kg</th><th>Total cost /kg*</th></tr>` +
    D.scorecard.map(r => `<tr><td>${r.supplier} ${r.name}</td><td>${r.material}</td><td>${f(r.otif, "p")}</td><td>${f(r.lead_time_mean)} ± ${f(r.lead_time_sd)} d</td><td>${f(r.coa_viscosity_cpk, "2")}</td><td>${f(r.price_eur_per_kg, "e")}</td><td>${f(r.total_cost_per_kg, "e")}</td></tr>`).join("") +
    `</table><p style="font-size:11px;color:var(--muted)">*price plus scrap from extra coating defects vs S1, at €0.04 per strip</p>`;
}
function tiles(s) {
  const k = rollup(rows(s));
  const t = [["OEE", pct(k.oee)], ["Availability", pct(k.availability)], ["Performance", pct(k.performance)], ["Quality", pct(k.quality)],
             ["Coating defects", Math.round(k.coat_ppm).toLocaleString() + " ppm"], ["Units", (k.units / 1e6).toFixed(1) + "M"]];
  $("tiles").innerHTML = rows(s).length ? t.map(([l, v]) => `<div class="tile"><div class="l">${l}</div><div class="v">${v}</div></div>`).join("") : "";
}
function render() { const s = state(); tiles(s); trend(s); pareto(s); }
document.querySelectorAll("select,input").forEach(el => el.addEventListener("change", render));
$("csv").onclick = () => {
  const s = state(), rs = rows(s), cols = ["site","line","week","run","ppt","ideal","good","total","scrap","coat"];
  const csv = [cols.join(",")].concat(rs.map(r => cols.map(c => r[c]).join(","))).join("\n");
  const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([csv], {type: "text/csv"})); a.download = "ops_selection.csv"; a.click();
};
cover(); scorecard(); render();
</script></body></html>"""


def build(supply: dict, adopt: dict, path: Path) -> Path:
    path.write_text(PAGE.replace("__DATA__", json.dumps(payload(supply, adopt))), encoding="utf-8")
    return path

"""Report charts (matplotlib). Palette: validated categorical slots 1-3 for lines/series, reserved
status red only for out-of-control signals (always with a distinct marker and a legend entry)."""
import io
import base64

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

S1, S2, S3 = "#257de0", "#f47230", "#00b894"
CRIT, TEXT, MUTED, GRID = "#dc3c3d", "#191919", "#666666", "#e6e6e6"
LINE_COL = {"STRIP-1": S1, "STRIP-2": S2, "SENSOR-1": S3, "STRIP-B1": S1, "STRIP-B2": S2}

plt.rcParams.update({
    "font.size": 10, "axes.edgecolor": "#bdbdbd", "axes.labelcolor": MUTED, "xtick.color": MUTED,
    "ytick.color": MUTED, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
    "axes.spines.top": False, "axes.spines.right": False, "axes.titleweight": "bold", "axes.titlesize": 11,
    "axes.titlecolor": TEXT, "axes.titlelocation": "left", "legend.frameon": False, "lines.linewidth": 2,
    "figure.dpi": 110,
})


def to_b64(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", dpi=150)
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode()


def _pct(ax):
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))


def oee_trend(weekly, target=0.72):
    fig, ax = plt.subplots(figsize=(8.5, 3.4))
    for line, g in weekly[weekly.site == "A"].groupby("line"):
        ax.plot(g.week, g.oee, color=LINE_COL[line], label=line)
        ax.annotate(line, (g.week.iloc[-1], g.oee.iloc[-1]), xytext=(6, 0), textcoords="offset points",
                    va="center", color=TEXT, fontsize=9)
    ax.axhline(target, color=MUTED, ls="--", lw=1)
    ax.text(1, target + 0.004, f"target {target:.0%}", color=MUTED, fontsize=8)
    for wk, lab in [(14, "S2 ink introduced"), (18, "SMED live"), (22, "dehumidifier")]:
        ax.axvline(wk, color="#9e9e9e", lw=0.8, ls=":")
        ax.text(wk + 0.2, ax.get_ylim()[0] + 0.003, lab, rotation=90, fontsize=7.5, color=MUTED, va="bottom")
    _pct(ax); ax.set_xlabel("week"); ax.set_title("Weekly OEE, Site A")
    ax.legend(ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.2))
    ax.set_xlim(1, 28)
    return to_b64(fig)


def laney_chart(charts: dict):
    fig, axes = plt.subplots(1, len(charts), figsize=(9.5, 3.2), sharey=True)
    for ax, (line, c) in zip(axes, charts.items()):
        wk = c.index
        ax.plot(wk, c.p, color=LINE_COL[line], marker="o", ms=4, label="weekly coating defect rate")
        ax.step(wk, c.ucl, where="mid", color=MUTED, lw=1, ls="--", label="UCL (Laney p')")
        ax.axhline(c.center.iloc[0], color=MUTED, lw=1, label="baseline centre")
        sig = c[c.signal]
        ax.scatter(sig.index, sig.p, marker="D", s=46, color=CRIT, zorder=5, label="out of control")
        ax.set_title(line); ax.set_xlabel("week")
        ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=1))
    axes[0].legend(loc="upper left", fontsize=8)
    fig.suptitle("Coating defects: Laney p' chart (limits from weeks 1-8)", x=0.01, ha="left", fontweight="bold",
                 fontsize=11, color=TEXT)
    fig.tight_layout()
    return to_b64(fig)


def imr_chart(df, lim, col, title, spec=None, color=S2):
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(9.5, 4.6), sharex=True, gridspec_kw={"height_ratios": [2.2, 1]})
    x = np.arange(len(df))
    a1.plot(x, df[col], color=color, lw=1, marker="o", ms=2.5, label="lot value")
    for k, ls in [("center", "-"), ("ucl", "--"), ("lcl", "--")]:
        a1.axhline(lim[k], color=MUTED, lw=1, ls=ls)
    if spec:
        for k in ("lsl", "usl"):
            a1.axhline(spec[k], color=TEXT, lw=1.2, ls=":")
            a1.text(len(df) + 2, spec[k], k.upper(), fontsize=8, color=TEXT, va="center")
    s = df[df.signal]
    a1.scatter(np.flatnonzero(df.signal), s[col], marker="D", s=22, color=CRIT, zorder=5, label="Western Electric rule broken")
    a1.legend(loc="lower left", fontsize=8, ncol=2); a1.set_title(title)
    a2.plot(x, df.mr, color=color, lw=0.8)
    a2.axhline(lim["mr_ucl"], color=MUTED, lw=1, ls="--"); a2.axhline(lim["mr_bar"], color=MUTED, lw=1)
    a2.set_ylabel("moving range"); a2.set_xlabel("lot (in production order)")
    wk = df.week.to_numpy()
    for w in (14, 22):
        if (wk == w).any():
            i = np.argmax(wk == w)
            for a in (a1, a2):
                a.axvline(i, color="#9e9e9e", lw=0.8, ls=":")
            a1.text(i + 2, a1.get_ylim()[1], f"wk {w}", fontsize=7.5, color=MUTED, va="top")
    fig.tight_layout()
    return to_b64(fig)


def xbar_chart(g, lim, title):
    fig, ax = plt.subplots(figsize=(9.5, 3.2))
    x = np.arange(len(g))
    ax.plot(x, g["mean"], color=S1, lw=1, label="shift subgroup mean (n=5)")
    for k, ls in [("center", "-"), ("ucl", "--"), ("lcl", "--")]:
        ax.axhline(lim[k], color=MUTED, lw=1, ls=ls)
    s = g[g.signal]
    ax.scatter(np.flatnonzero(g.signal), s["mean"], marker="D", s=14, color=CRIT, zorder=5, label="out of control")
    ticks = np.arange(0, len(g), 21 * 2)
    ax.set_xticks(ticks, [f"wk {int(g.week.iloc[t])}" for t in ticks])
    ax.set_title(title); ax.set_ylabel("°C"); ax.legend(loc="upper left", fontsize=8)
    return to_b64(fig)


def pareto(p, line):
    d = p[(p.site == "A") & (p.line == line)].sort_values("minutes")
    fig, ax = plt.subplots(figsize=(6.2, 3.0))
    ax.barh(d.description, d.minutes / 60, color=LINE_COL[line], height=0.6)
    for y, (m, c) in enumerate(zip(d.minutes / 60, d.cumulative_share)):
        ax.text(m, y, f"  {m:,.0f} h · cum {c:.0%}", va="center", fontsize=8, color=TEXT)
    ax.set_xlabel("hours of unplanned downtime (26 weeks)"); ax.set_title(f"Downtime Pareto, {line}")
    ax.grid(axis="y", visible=False); ax.set_xlim(0, d.minutes.max() / 60 * 1.45)
    return to_b64(fig)


def stratification(t):
    a = t[t.line == "STRIP-2"]
    bands = ["<47%", "47-52%", ">52%"]
    fig, ax = plt.subplots(figsize=(6.2, 3.0))
    w = 0.36
    for k, (sup, col) in enumerate([("S1", S1), ("S2", S2)]):
        v = a[a.supplier == sup].set_index("humidity_band").reindex(bands)
        x = np.arange(3) + (k - 0.5) * (w + 0.02)
        ax.bar(x, v.coat_rate, width=w, color=col, label=f"ink supplier {sup}")
        for xi, r, n in zip(x, v.coat_rate, v.lots):
            ax.text(xi, r, f"{r:.1%}\nn={n}", ha="center", va="bottom", fontsize=7.5, color=TEXT)
    ax.set_xticks(np.arange(3), bands); ax.set_xlabel("room humidity during the lot")
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    ax.set_title("STRIP-2 coating defect rate, weeks 14-26"); ax.legend(loc="upper left")
    ax.set_ylim(0, a.coat_rate.max() * 1.35)
    return to_b64(fig)


def smed_chart(co, go_live=18):
    d = co[co.line == "SENSOR-1"]
    fig, ax = plt.subplots(figsize=(6.2, 3.0))
    ax.plot(d.week, d.median_min, color=S3, marker="o", ms=4, label="median")
    ax.fill_between(d.week, d.median_min, d.p90_min, color=S3, alpha=0.15, label="median to 90th percentile")
    ax.axvline(go_live - 0.5, color=MUTED, lw=1, ls=":")
    ax.text(go_live, d.p90_min.max(), "SMED live", fontsize=8, color=MUTED, va="top")
    ax.set_ylim(0); ax.set_xlabel("week"); ax.set_ylabel("minutes"); ax.legend(loc="lower left", fontsize=8)
    ax.set_title("SENSOR-1 changeover duration")
    return to_b64(fig)


def did_chart(cells):
    fig, ax = plt.subplots(figsize=(6.2, 3.0))
    for line, g in cells.groupby("line"):
        g = g.sort_values("post")
        lab = f"{line} ({'dehumidifier' if line == 'STRIP-2' else 'control, no change'})"
        ax.plot(["weeks 14-21", "weeks 22-26"], g.coat_rate, color=LINE_COL[line], marker="o", ms=7, label=lab)
        for x, r in enumerate(g.coat_rate):
            ax.text(x + (0.05 if x else -0.05), r, f"{r:.1%}", ha="left" if x else "right", va="center", fontsize=8)
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    ax.set_ylim(0); ax.set_xlim(-0.4, 1.4); ax.legend(loc="lower left", fontsize=8)
    ax.set_title("Coating defects on S2-ink lots, before vs after")
    return to_b64(fig)


def site_compare(period):
    d = period[period.line.str.startswith("STRIP")]
    fig, ax = plt.subplots(figsize=(6.2, 3.0))
    x = np.arange(len(d))
    ax.bar(x - 0.19, d.oee, width=0.36, color=S1, label="network standard definition")
    rep = d.oee_as_reported_by_site
    ax.bar(x[rep.notna()] + 0.19, rep.dropna(), width=0.36, color=S2, label="as reported by Site B")
    for xi, v in zip(x - 0.19, d.oee):
        ax.text(xi, v, f"{v:.1%}", ha="center", va="bottom", fontsize=8)
    for xi, v in zip(x[rep.notna()] + 0.19, rep.dropna()):
        ax.text(xi, v, f"{v:.1%}", ha="center", va="bottom", fontsize=8)
    ax.set_xticks(x, [f"{s} · {l}" for s, l in zip(d.site, d.line)], fontsize=8)
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    ax.set_ylim(0, 1.0); ax.legend(loc="upper left", fontsize=8, ncol=2); ax.set_title("Strip-line OEE across the network")
    return to_b64(fig)

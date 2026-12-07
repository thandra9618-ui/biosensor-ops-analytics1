"""Generate the data, run every analysis and write the outputs.

    python run_analysis.py
"""
import json
import sys

from analysis import adoption, dashboard, explorer, export, pipeline
from analysis.db import ROOT
from plantdata import generate
from supplychain import analysis as supply


def main() -> None:
    generate.main()
    r = pipeline.run()
    out = ROOT / "outputs"
    out.mkdir(exist_ok=True)
    dashboard.build(r, out / "site_dashboard.html")
    tables = export.export()
    sp, rca, sm, dh = r["spc"], r["rca"], r["smed"], r["dehumidifier"]
    summary = {
        "oee": r["oee_period"].set_index("line").oee.round(4).to_dict(),
        "coating_signal_week": sp["laney_first_signal_week"],
        "dryer_signal_week": sp["dryer_first_signal_week"],
        "s2_odds_ratio": round(float(rca["glm"].loc["s2", "odds_ratio"]), 2),
        "recommended_viscosity_max_cp": rca["viscosity"]["max_viscosity_cp"],
        "excess_scrap_eur": round(rca["excess"]["excess_cost_eur"]),
        "smed_median_before_after_min": [sm["median_before_min"], sm["median_after_min"]],
        "smed_capacity_hours_per_year": round(sm["capacity_hours_per_year"]),
        "dehumidifier_did_pts": round(dh["did_effect"] * 100, 2),
        "unlogged_stops": len(r["unlogged_stops"]),
    }
    sc = supply.run()
    ad = adoption.readiness(adoption.simulate())
    explorer.build(sc, ad, out / "ops_explorer.html")
    card = sc["scorecard"].set_index("supplier")
    wc = sc["working_capital"].set_index("material")
    pol = sc["policy"].set_index("supplier")
    summary.update({
        "supplier_otif": card.otif.round(3).to_dict(),
        "ink_total_cost_per_kg": card.total_cost_per_kg.dropna().round(1).to_dict(),
        "ink_price_per_kg": card.price_eur_per_kg.round(1).to_dict(),
        "safety_stock_days": pol.safety_stock_days.round(1).to_dict(),
        "excess_inventory_eur": round(float(wc.cash_tied_up_eur.sum())),
        "rollout_go_decision": ad["go_decision"],
        "rollout_adoption_by_function": ad["by_function"].set_index("function").adoption_now.round(2).to_dict(),
    })
    sc["scorecard"].round(4).to_csv(out / "supplier_scorecard.csv", index=False)
    sc["policy"].round(3).to_csv(out / "inventory_policy.csv", index=False)
    sc["po"].to_csv(out / "purchase_orders.csv", index=False)
    ad["criteria"].to_csv(out / "rollout_readiness.csv", index=False)
    if "--spark" in sys.argv:
        from databricks import medallion
        summary["spark_pipeline"] = medallion.run()["gold"]
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    sp["capability"].round(4).to_csv(out / "capability.csv", index=False)
    r["unlogged_stops"].to_csv(out / "unlogged_stops.csv", index=False)
    print(json.dumps(summary, indent=2, default=str))
    print(f"\nPower BI tables: {', '.join(tables)}")
    print(f"Outputs in {out}")


if __name__ == "__main__":
    main()

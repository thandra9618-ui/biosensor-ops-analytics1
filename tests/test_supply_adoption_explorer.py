import re
import shutil
import subprocess

import pytest

from analysis import adoption, db, explorer
from analysis.db import ROOT
from supplychain import analysis as S


@pytest.fixture(scope="module")
def sc():
    return S.run()


def test_every_material_lot_has_one_po_and_otif_is_consistent(sc):
    po = sc["po"]
    ml = db.sql("select * from material_lot")
    assert set(po.material_lot) == set(ml.material_lot) and po.material_lot.is_unique
    assert (po.otif == (po.on_time & po.in_full)).all() and (po.lead_time_days > 0).all()


def test_cheaper_ink_costs_more_once_scrap_is_counted(sc):
    c = sc["scorecard"].set_index("supplier")
    assert c.loc["S2", "price_eur_per_kg"] < c.loc["S1", "price_eur_per_kg"]
    assert c.loc["S2", "total_cost_per_kg"] > c.loc["S1", "total_cost_per_kg"]
    assert c.loc["S2", "coa_viscosity_cpk"] < 1.0 < c.loc["S1", "coa_viscosity_cpk"]


def test_s2_scrap_cost_agrees_with_root_cause_estimate(sc):
    """Two independent routes (supplier kg x scrap per kg vs line-level excess defects) should land close together."""
    from analysis import pipeline
    rca = pipeline.run()["rca"]["excess"]["excess_cost_eur"]
    c = sc["scorecard"].set_index("supplier")
    kg = sc["po"].query("supplier == 'S2'").qty_received_kg.sum()
    assert abs(kg * c.loc["S2", "scrap_cost_per_kg_vs_s1"] - rca) / rca < 0.15


def test_safety_stock_formula(sc):
    p = sc["policy"].set_index("supplier")
    assert p.loc["S1", "safety_stock_kg"] > p.loc["S2", "safety_stock_kg"], "more lead-time variability needs more buffer"
    assert (p.reorder_point_kg > p.safety_stock_kg).all()


def test_rollout_not_ready_while_quality_lags():
    r = adoption.readiness(adoption.simulate())
    q = r["by_function"].set_index("function").loc["Quality"]
    assert not q.sustained_4_weeks and not r["go_decision"]


@pytest.mark.skipif(not shutil.which("google-chrome"), reason="needs headless Chrome")
def test_explorer_tiles_match_sql(sc, tmp_path):
    p = explorer.build(sc, adoption.readiness(adoption.simulate()), tmp_path / "x.html")
    dom = subprocess.run(["google-chrome", "--headless", "--disable-gpu", "--no-sandbox", "--dump-dom", p.as_uri()],
                         capture_output=True, text=True, timeout=60).stdout
    tile = re.search(r'<div class="l">OEE</div><div class="v">([\d.]+)%</div>', dom)
    assert tile, "JS did not render the tiles"
    sql = db.sql("""SELECT SUM(run_min)/SUM(scheduled_min-planned_stop_min) * SUM(total_count/ideal_rate_per_min)/SUM(run_min)
                    * SUM(first_pass_good)::DOUBLE/SUM(total_count) AS oee FROM fact_shift""").oee[0]
    assert abs(float(tile.group(1)) - 100 * sql) < 0.051

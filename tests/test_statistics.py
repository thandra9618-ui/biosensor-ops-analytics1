"""REQ-STAT: statistical methods behave correctly on known inputs, and the investigation finds the real causes."""
import numpy as np
import pandas as pd

from analysis import impact, pipeline, rootcause, spc


def test_western_electric_rules():
    flat = np.zeros(20)
    x = flat.copy(); x[10] = 3.5
    assert spc.western_electric(x, 0, 1)[10] == "1"
    x = flat.copy(); x[5:13] = 0.5
    assert "4" in spc.western_electric(x, 0, 1)[12]
    x = flat.copy(); x[[3, 5]] = 2.4
    assert "2" in spc.western_electric(x, 0, 1)[5]
    assert all(r == "" for r in spc.western_electric(flat, 0, 1))


def test_capability_on_known_process():
    x = np.random.default_rng(1).normal(10, 0.25, 5000)
    c = spc.capability(x, 8.5, 11.5)                   # Cpk = 1.5 / 0.75 = 2.0
    assert abs(c["cpk"] - 2.0) < 0.08 and abs(c["ppk"] - 2.0) < 0.08


def test_laney_widens_limits_for_overdispersed_data():
    rng = np.random.default_rng(2)
    n = pd.Series(np.full(20, 500_000))
    p = rng.normal(0.005, 0.0006, 20)
    d = pd.Series(rng.binomial(n, p))
    c = spc.laney_p(d, n, pd.Series(np.ones(20, bool)))
    assert c.sigma_z.iloc[0] > 2 and (c.ucl > c.ucl_classic).all()


def test_spc_detects_drift_before_spec_breach():
    s = pipeline.spc_results()
    assert s["dryer_first_signal_week"] in (9, 10)
    assert s["dryer_bias_max_pct"] < 4.0
    assert s["laney_first_signal_week"]["STRIP-2"] == 14


def test_root_cause_is_supplier_viscosity_amplified_by_humidity():
    lots = rootcause.lot_frame()
    glm, phi = rootcause.binomial_model(lots)
    assert phi > 10                                     # overdispersion is real and accounted for
    assert glm.loc["s2", "ci_low"] > 3 and glm.loc["s2_x_hum", "ci_low"] > 1
    assert glm.loc["hum_c", "p_value"] > 0.05           # humidity alone (S1 ink) is not significant
    assert rootcause.driver_ranking(lots).driver.iloc[0] == "ink viscosity (CoA)"


def test_improvement_projects_effects():
    s = impact.smed()
    assert s["ci95"][1] < 0 and s["its_ci95"][0] > 0
    d = impact.dehumidifier()
    assert d["did_ci95"][1] < 0

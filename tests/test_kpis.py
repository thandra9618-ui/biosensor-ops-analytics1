"""REQ-KPI: KPI calculations follow the metric dictionary."""
import numpy as np

from analysis.db import q, sql


def test_oee_rollup_is_time_weighted_not_averaged():
    d = sql("SELECT * FROM fact_shift_a WHERE line = 'STRIP-2'")
    ppt = (d.scheduled_min - d.planned_stop_min).sum()
    a = d.run_min.sum() / ppt
    p = (d.total_count / d.ideal_rate_per_min).sum() / d.run_min.sum()
    qy = d.first_pass_good.sum() / d.total_count.sum()
    row = q("oee_period").query("line == 'STRIP-2'").iloc[0]
    assert np.isclose(row.oee, a * p * qy)
    shift_avg = ((d.run_min / (d.scheduled_min - d.planned_stop_min))
                 * (d.total_count / d.ideal_rate_per_min / d.run_min) * (d.first_pass_good / d.total_count)).mean()
    assert not np.isclose(row.oee, shift_avg, atol=1e-5)   # averaging shift OEE gives a different (wrong) answer


def test_loss_tree_adds_up_to_planned_time():
    w = q("loss_waterfall")
    total = w.availability_loss_min + w.performance_loss_min + w.quality_loss_min + w.fully_productive_min
    assert np.allclose(total, w.planned_production_min, rtol=1e-3)


def test_site_b_reported_oee_understates_standard():
    p = q("oee_period").query("site == 'B'")
    assert (p.oee_as_reported_by_site < p.oee - 0.03).all()


def test_pareto_cumulative_share_ends_at_one():
    p = q("downtime_pareto")
    assert np.allclose(p.groupby(["site", "line"]).cumulative_share.max(), 1.0)

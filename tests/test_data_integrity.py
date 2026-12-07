"""REQ-DI: data integrity checks on the MES/LIMS extracts (run before any KPI is published)."""
import numpy as np

from analysis.db import sql


def test_lot_ids_unique_and_one_lot_per_shift():
    d = sql("SELECT lot_id, COUNT(*) n FROM fact_shift GROUP BY lot_id HAVING COUNT(*) > 1")
    assert d.empty


def test_time_model_balances():
    d = sql("SELECT * FROM fact_shift_a")
    assert np.allclose(d.run_min, d.scheduled_min - d.planned_stop_min - d.downtime_min, atol=0.15)
    assert (d.run_min > 0).all()


def test_count_balance():
    d = sql("SELECT * FROM fact_shift_a")
    assert (d.first_pass_good + d.reworked_good + d.scrap_count == d.total_count).all()


def test_defects_add_up_to_rejects():
    d = sql("""SELECT s.lot_id, s.total_count - s.first_pass_good AS rejects, SUM(d.qty) AS defects
               FROM fact_shift_a s JOIN defect_count d USING (lot_id) GROUP BY ALL""")
    assert (d.rejects == d.defects).all()


def test_every_site_b_stop_code_maps_to_standard():
    d = sql("""SELECT DISTINCT STOP_CODE FROM read_parquet('data/siteb_raw_downtime.parquet')
               WHERE STOP_CODE NOT IN (SELECT site_code FROM siteb_code_map)""")
    assert d.empty
    raw = sql("SELECT SUM(STOP_HRS) * 60 AS m FROM read_parquet('data/siteb_raw_downtime.parquet')").m[0]
    std = sql("SELECT SUM(duration_min) AS m FROM siteb_stop_std").m[0]
    assert abs(raw - std) < 1e-6                       # no stop minutes lost in harmonisation


def test_historian_check_finds_exactly_the_unbooked_stops(data):
    from analysis.db import q
    found = q("historian_vs_mes")
    assert len(found) == len(data["_unlogged_stops"])

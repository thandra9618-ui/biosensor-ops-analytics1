# Validation and data integrity (GxP-style, proportionate)

Analytics that feed quality decisions at a regulated site should be traceable and repeatable. This is a light version of what a GAMP 5 risk-based approach would expect: requirements, a test for each, and data integrity controls.

## Requirements traceability

| ID | Requirement | Verified by |
|---|---|---|
| REQ-DI-01 | Each line-shift has exactly one lot record | `test_lot_ids_unique_and_one_lot_per_shift` |
| REQ-DI-02 | Shift time model balances: run = scheduled − planned stops − downtime | `test_time_model_balances` |
| REQ-DI-03 | Unit counts balance: first-pass good + reworked + scrap = total | `test_count_balance` |
| REQ-DI-04 | Defect quantities reconcile to rejected units for every lot | `test_defects_add_up_to_rejects` |
| REQ-DI-05 | Every Site B stop code maps to the standard taxonomy, with no minutes lost | `test_every_site_b_stop_code_maps_to_standard` |
| REQ-DI-06 | Stops visible in the historian but missing from MES are detected | `test_historian_check_finds_exactly_the_unbooked_stops` |
| REQ-KPI-01 | OEE is rolled up from summed times and counts, never averaged | `test_oee_rollup_is_time_weighted_not_averaged` |
| REQ-KPI-02 | The OEE loss tree adds up to planned production time | `test_loss_tree_adds_up_to_planned_time` |
| REQ-KPI-03 | Site-reported KPIs are recalculated on the network definition | `test_site_b_reported_oee_understates_standard` |
| REQ-KPI-04 | Pareto cumulative shares are complete | `test_pareto_cumulative_share_ends_at_one` |
| REQ-STAT-01 | Western Electric rules 1, 2 and 4 trigger correctly on constructed data | `test_western_electric_rules` |
| REQ-STAT-02 | Capability indices are correct on a process with known Cpk | `test_capability_on_known_process` |
| REQ-STAT-03 | Laney p' limits widen for overdispersed data | `test_laney_widens_limits_for_overdispersed_data` |
| REQ-STAT-04 | SPC detects the dryer drift before a specification breach | `test_spc_detects_drift_before_spec_breach` |
| REQ-STAT-05 | The root-cause model accounts for overdispersion and identifies the drivers | `test_root_cause_is_supplier_viscosity_amplified_by_humidity` |
| REQ-STAT-06 | Improvement effects are reported with confidence intervals that exclude zero only when real | `test_improvement_projects_effects` |

| REQ-SPK-01 | The Databricks (Spark) gold OEE equals the SQL KPI layer for every line-week | `test_gold_oee_matches_duckdb` |
| REQ-SPK-02 | Site B is harmonised identically in Spark and SQL | `test_site_b_harmonised_in_spark` |
| REQ-SPK-03 | Spark finds the same unbooked stops as SQL | `test_unbooked_stops_match` |
| REQ-SPK-04 | Rows failing a data-quality expectation are quarantined with the rule name | `test_expectations_quarantine_bad_rows` |
| REQ-SC-01 | Every received material lot has exactly one PO line; OTIF = on time and in full | `test_every_material_lot_has_one_po_and_otif_is_consistent` |
| REQ-SC-02 | Supplier comparison uses price plus scrap, and supplier capability | `test_cheaper_ink_costs_more_once_scrap_is_counted` |
| REQ-SC-03 | Supplier scrap cost agrees with the independent root-cause estimate (within 15%) | `test_s2_scrap_cost_agrees_with_root_cause_estimate` |
| REQ-SC-04 | Safety stock grows with lead-time variability; reorder point exceeds safety stock | `test_safety_stock_formula` |
| REQ-GR-01 | Legacy decommission is blocked while any function is below the adoption threshold | `test_rollout_not_ready_while_quality_lags` |
| REQ-UI-01 | The self-service explorer's OEE equals the SQL roll-up | `test_explorer_tiles_match_sql` |

Run: `python -m pytest -q` (26 tests).

## Data integrity (ALCOA+)

| Principle | How it is handled here |
|---|---|
| Attributable | Every record carries site, line, lot and source system; NCRs carry the CAPA they belong to |
| Legible | Open formats (parquet, CSV); one metric dictionary for definitions |
| Contemporaneous | Shift and event timestamps come from the source systems; no manual back-filling |
| Original | Raw extracts are kept untouched in `data/`; Site B is harmonised in views, not by overwriting the source |
| Accurate | The REQ-DI checks above run before KPIs are published |
| Complete | Historian vs MES reconciliation finds missing events |
| Consistent and enduring | Fixed random seed, versioned SQL and config, reproducible from one command |

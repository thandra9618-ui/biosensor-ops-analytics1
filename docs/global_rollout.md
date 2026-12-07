# Deploying a global analytics standard to a site

How the network metric standard was brought to Site B. The same steps apply when a global Engineering Data & Analytics product is deployed to a new site.

1. **Map local data to the standard.** Site B reports per shift in hours, with its own stop codes (`MECH-01`, `CHG-OVR`, ...) and good output in boxes of 50. Each code is mapped to a standard reason in `config/metric_dictionary.yaml`, and the harmonised view is built in SQL so the source stays untouched.
2. **Compare definitions, not just numbers.** Site B's own OEE uses the whole shift as its time base. On the standard definition its OEE is 74.5% and 74.3%, not 69%. Showing both numbers side by side avoids a site looking worse because of a definition.
3. **Log local requirements that the standard does not cover.** For Site B: box-level counting loses partial boxes (up to 49 units a shift), and downtime has no timestamps, so MTBF/MTTR and historian reconciliation are not yet possible there. Both go back to the global team as change requests.
4. **Check reconciliation before go-live.** No stop minutes may be lost in mapping (`REQ-DI-05`), and totals must agree with the site's own reports apart from the documented definition differences.
5. **Support adoption.** Publish the comparison with a short note on what changed and why, and hold a walkthrough with the site's operations and engineering leads.

## Adoption read-out: 16 weeks after go-live (`analysis/adoption.py`)

| Function | Target users | Adoption now | Sustained ≥ 80% for 4 weeks | Legacy report views (last week) |
|---|---:|---:|---|---:|
| Engineering | 18 | 100% | yes | 0 |
| Operations | 24 | 100% | yes | 0 |
| Technical Services | 6 | 100% | yes | 0 |
| Supply Chain | 8 | 88% | yes (after CR-07, material availability view, in week 9) | 0 |
| **Quality** | 12 | **67%** | **no** | 8 |

**Decommission readiness for the legacy site report: not yet.**
- Met:
  - no open P1 data issues;
  - KPI parity proven by tests;
  - local requirements either delivered or in the global backlog with a date.
- Not met: Quality adoption.

The legacy report is still used for **lot genealogy** (defect Pareto → LIMS lot), which is CR-05 in the global backlog for Q1.

**Action:** keep the parallel run for Quality. Escalate CR-05 to the global product owner with the evidence (8 legacy views a week, all genealogy lookups). Re-assess when CR-05 ships.

The Supply Chain curve shows the same pattern: adoption stalled until the local requirement (CR-07) was delivered, then caught up within three weeks.

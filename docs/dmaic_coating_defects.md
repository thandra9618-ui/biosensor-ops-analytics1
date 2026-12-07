# DMAIC case: coating defects on the test strip lines

| Phase | What was done | Evidence |
|---|---|---|
| **Define** | Problem: coating defects on STRIP-1 and STRIP-2 up roughly fourfold since week 14. Scope: both strip lines, weeks 1-26. CTQ: coating thickness 8.5-11.5 µm, coating defects below 6,000 ppm. | `defect_weekly` query |
| **Measure** | Laney p' chart on weekly coating defect rate (limits from weeks 1-8); I-MR chart on lot coating thickness; capability by line, period and supplier. An ordinary p-chart was rejected: with about 8.5 million strips a line each week, its limits are so tight that it flags 2-3 of the 8 normal baseline weeks as out of control. | `analysis/spc.py`, capability table |
| **Analyse** | Defect Pareto before vs after (only COAT moved). Stratification by supplier and humidity band. Two-way ANOVA on thickness. Quasi-binomial GLM on lot defect counts with dispersion estimated (≈2,600). Random forest with permutation importance as an independent cross-check. Thickness model on CoA viscosity to find a safe viscosity limit. | `analysis/rootcause.py` |
| **Improve** | Dehumidifier in zone Z2 (week 22), evaluated by difference-in-differences against STRIP-1 on S2-ink lots only. Proposed: viscosity limit 425 cP, humidity rule for S2 lots, SCAR to supplier S2. | `analysis/impact.py` |
| **Control** | Laney p' chart and I-MR chart on thickness stay live per line. Capability reported per supplier. Viscosity limit added to incoming inspection. CAPA-0112 holds the coating NCRs. | dashboard, `ncr_status` |

## Why these methods

- **Laney p' instead of p-chart.** Lot-to-lot variation is far larger than binomial sampling variation at these volumes, so ordinary p-chart limits are too tight.
- **Quasi-binomial, not binomial.** Same reason: without the dispersion estimate the confidence intervals are about 50 times too narrow, and every term looks significant.
- **Per-supplier capability.** A mixture of two process means is not normal, so one Cpk for the mixed period misleads.
- **Difference-in-differences for the dehumidifier.** The supplier mix changed during the same weeks, so a plain before/after would credit the dehumidifier with supplier effects. Using S2 lots only, with STRIP-1 as a control, separates the two.
- **Two independent methods for the drivers.** The GLM tests a stated hypothesis; the random forest makes no assumptions about shape. Both rank viscosity first and humidity second.

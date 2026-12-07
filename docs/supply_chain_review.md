# Supply chain review: enzyme ink and sensor filament (Site A)

Purchase orders were joined to ERP incoming QC, LIMS lot results and line defects through the material lot. One question runs throughout: what does each supplier really cost the site?

## Supplier scorecard

| Supplier | Material | OTIF | Lead time (mean ± sd) | CoA viscosity Cpk | Price / kg | Price + scrap / kg |
|---|---|---:|---:|---:|---:|---:|
| S1 Liffey Bioreagents | enzyme ink | 63% | 15.5 ± 6.4 days | 1.58 | €62 | **€62** |
| S2 Rhine Enzymatics | enzyme ink | 97% | 9.2 ± 1.4 days | 0.68 | €55 | **€115** |
| S3 Ohio Wire & Film | sensor filament | 40% | 24.0 ± 6.3 days | n/a | €140 | n/a |

- **S2 is 11% cheaper per kg and much better at delivery, but costs 86% more once scrap is counted.** Its lots sit near the top of the 350-470 cP viscosity spec (Cpk 0.68). Strips coated with S2 ink average about 34,500 ppm coating defects against about 5,600 for S1. That is about 1,500 extra scrapped strips per kg of ink.
- **Cross-check:** 2,134 kg of S2 ink × €60 extra scrap per kg = about €129k. The root-cause analysis estimated €132k excess scrap from the line data (`findings_report.md`). The two independent routes agree within 3%.
- **S1's OTIF is 63%** mainly because its contract promises 14 days and it delivers in about 15.5 with a late tail. The fix is to renegotiate the promise date to match capability, or hold more buffer.
- **S3 delivers late 60% of the time** with highly variable lead times. Filament has no second source.

## Inventory policy (98% cycle service level, weekly review)

| Supplier | Avg daily use | Safety stock | Reorder point | Buffer driven by lead-time variability |
|---|---:|---:|---:|---:|
| S1 | 47 kg | 622 kg (13 days) | 1,683 kg | ~100% |
| S2 | 47 kg | 142 kg (3 days) | 907 kg | 96% |
| S3 | 4.3 kg | 56 kg (13 days) | 189 kg | 99% |

- **Lead-time variability, not demand, sets the buffer.** Production is steady, so a reliable supplier would let the site hold far less stock.
- **Days of cover crept from about 15 to about 28 over the six months**, because each order was 0-15% above use. Holding stock at the policy level would release about **€33k** of working capital (ink and filament combined). Check shelf life first: enzyme ink is a refrigerated reagent with an expiry date.

## Recommendations
1. **Keep S2 for delivery reliability only if its viscosity is controlled.** Ask for CoA viscosity at or below about 425 cP, the limit from the root-cause model. Re-qualify after 10 lots, and compare suppliers on price plus scrap, not price.
2. **Agree a realistic lead time with S1** (16 days), or move it to a vendor-managed buffer.
3. **Start qualifying a second filament source** (S3 is single-source and late 60% of the time).
4. **Order to the reorder-point policy** instead of round-up quantities, and review days of cover weekly in the Operations Explorer.

Data: `outputs/supplier_scorecard.csv`, `inventory_policy.csv`, `purchase_orders.csv`. Code: `supplychain/analysis.py`. Purchase orders, prices and lead times are synthetic and the suppliers fictional.

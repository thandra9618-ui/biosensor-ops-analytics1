# Site A operations review: June to November 2026

**For:** site leadership team, Engineering, Quality, Operations and Supply Chain
**Data:** MES shift and downtime records, 2.6 million historian readings, LIMS lot results, QMS NCRs (synthetic)

## Summary

OEE over the six months was 74.7% on STRIP-1, 75.6% on STRIP-2 and 71.0% on SENSOR-1, against a 72% target. Two improvement projects delivered measurable gains. One supplier change caused a quality problem that is still costing scrap and needs a decision.

| Line | OEE wk 1-13 | OEE wk 14-21 | OEE wk 22-26 | Main loss |
|---|---|---|---|---|
| STRIP-1 | 74.8% | 74.5% | 74.9% | Changeovers (36% of downtime), web breaks |
| STRIP-2 | 76.6% | 73.5% | 76.4% | Coating defects from week 14; changeovers |
| SENSOR-1 | 69.6% | 71.5% | 74.0% | Changeovers (55% of downtime), vision faults |

## 1. Coating defects: decision needed on ink supplier S2

- **What happened.** From week 14, coating defects on both strip lines rose. On STRIP-2 they went from about 5,400 to 20,600 ppm, while every other defect type stayed flat. The Laney p' chart signalled in the first week.
- **Why.** Week 14 is when the second enzyme-ink supplier, S2, was introduced. S2 lots average 452 cP viscosity against 403 cP for S1. Every lot passed incoming inspection, because the CoA limit is 350-470 cP. Thicker ink gives a thicker coating, and above about 10.3 µm, coating defects climb.
- **Humidity makes it worse, but only for S2.** At room humidity under 47%, S2 lots on STRIP-2 run at 1.8% coating defects. Above 52% they run at 5.7%. Humidity has no significant effect on S1 ink. A quasi-binomial model gives S2 ink 5.5 times the odds of a coating defect (95% CI 5.0 to 6.1), plus a further 9% per point of humidity. Supplier explains 52% of the variation in coating thickness, and the supplier × humidity interaction a further 5%.
- **Cost so far.** About 3.3 million extra strips scrapped since week 14 (about €132,000 at standard cost), 92% of them on S2 lots. Coating-thickness Cpk on S2 lots is 0.81 on STRIP-1 and 0.83 on STRIP-2, against 1.46 and 1.74 on S1 lots.

**Recommendations**
1. Tighten the ink viscosity limit from 470 to about 425 cP. At 47% humidity, the model keeps mean thickness at or below 10.3 µm up to 426 cP. Most current S2 lots would fail this limit, so raise a supplier corrective action request with S2.
2. Until S2 lots meet the new limit, run them only when room humidity is below 47%.
3. Report capability per supplier. A mixed-supplier period is bimodal, so its single Cpk figure hides the problem.

## 2. The STRIP-2 dehumidifier worked

The dehumidifier installed in week 22 brought zone Z2 humidity from about 53% to 44%. The supplier mix changed over the same weeks, so a simple before/after comparison would mix up the two effects. Comparing S2-ink lots only, with STRIP-1 as a control line that had no change, coating defects on STRIP-2 fell 2.7 points more than on STRIP-1 (difference-in-differences, 95% CI 1.6 to 3.8 points). STRIP-2 OEE recovered to 76.4%.

## 3. The SENSOR-1 SMED project worked

The median changeover fell from 44 to 28 minutes (bootstrap 95% CI for the change: −18.7 to −13.9 minutes, Mann-Whitney p < 0.001). An interrupted time-series model shows a step increase of 3.3 points in weekly availability at go-live (95% CI 1.3 to 5.3, p = 0.001), after allowing for the existing trend. That recovers about 6 hours of production a week, roughly 310 hours a year. Changeovers are still SENSOR-1's largest loss, so a second SMED round is worth considering.

## 4. SPC caught the STRIP-1 dryer drift early

The dryer temperature sensor on STRIP-1 drifted upwards from week 9. The X-bar chart signalled in week 9, two weeks before recalibration in week 11. The worst sensitivity bias in that period was 2.8%, inside the ±4% limit, so no lot went out of specification.

## 5. Data reliability: 31 stops missing from MES

Comparing the line-speed tag in the historian with MES downtime events found 31 stops of 5 minutes or more (326 minutes in total) that nobody booked. They were spread across all three lines. This understates downtime in MES and slightly overstates performance loss. It has been raised with the data engineering team, together with a proposal to auto-create MES stop events from the speed tag.

## 6. Network comparison

Site B reports 69% OEE on its strip lines. Recalculated on the network definition, the figure is 74.5% and 74.3%, the same as Site A. Site B's own figure counts breaks and planned maintenance as losses. Its quality is higher (98.6% against 97.6-97.7%), which is worth a best-practice exchange on coating and slitting.

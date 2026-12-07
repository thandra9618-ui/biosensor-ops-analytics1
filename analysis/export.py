"""Power BI star schema export (CSV) and DAX measures that follow the metric dictionary."""
import pandas as pd

from .db import ROOT, sql

DAX = r"""// Measures for the Power BI model built from powerbi/*.csv
// Relationships: fact_shift[line] -> dim_line[line]; fact_shift[date] -> dim_date[date];
//                fact_downtime[reason_code] -> dim_reason[reason_code]; fact_defect[lot_id] -> fact_shift[lot_id]
// Rule from the metric dictionary: sum the times and counts first, then divide. Never average percentages.

Planned Production Min = SUMX ( fact_shift, fact_shift[scheduled_min] - fact_shift[planned_stop_min] )
Run Min               = SUM ( fact_shift[run_min] )
Ideal Min             = SUMX ( fact_shift, DIVIDE ( fact_shift[total_count], fact_shift[ideal_rate_per_min] ) )
Total Count           = SUM ( fact_shift[total_count] )
First Pass Good       = SUM ( fact_shift[first_pass_good] )

Availability = DIVIDE ( [Run Min], [Planned Production Min] )
Performance  = DIVIDE ( [Ideal Min], [Run Min] )
Quality      = DIVIDE ( [First Pass Good], [Total Count] )
OEE          = [Availability] * [Performance] * [Quality]
OEE vs Target = [OEE] - 0.72

Final Yield  = DIVIDE ( [First Pass Good] + SUM ( fact_shift[reworked_good] ), [Total Count] )
Scrap Rate   = DIVIDE ( SUM ( fact_shift[scrap_count] ), [Total Count] )
Scrap Cost EUR = SUMX ( fact_shift, fact_shift[scrap_count] * RELATED ( dim_line[unit_cost_eur] ) )

Failure Stops = CALCULATE ( COUNTROWS ( fact_downtime ), dim_reason[category] = "Equipment failure" )
Failure Min   = CALCULATE ( SUM ( fact_downtime[duration_min] ), dim_reason[category] = "Equipment failure" )
MTBF Min      = DIVIDE ( [Run Min], [Failure Stops] )
MTTR Min      = DIVIDE ( [Failure Min], [Failure Stops] )

OEE 4wk Rolling =
VAR LastDate = MAX ( dim_date[date] )
RETURN CALCULATE ( [OEE], DATESINPERIOD ( dim_date[date], LastDate, -28, DAY ) )

Coating Defect PPM =
DIVIDE ( CALCULATE ( SUM ( fact_defect[qty] ), fact_defect[defect_code] = "COAT" ), [Total Count] ) * 1000000
"""


def export() -> list[str]:
    out = ROOT / "powerbi"
    out.mkdir(exist_ok=True)
    tables = {
        "dim_line": sql("SELECT * FROM dim_line"),
        "dim_reason": sql("SELECT * FROM dim_reason"),
        "dim_defect": sql("SELECT * FROM dim_defect"),
        "dim_date": sql("""SELECT d::DATE AS date, CAST(floor(date_diff('day', DATE '2026-06-01', d::DATE) / 7) + 1 AS INTEGER) AS week,
                           strftime(d, '%Y-%m') AS month, dayname(d) AS weekday
                           FROM range(DATE '2026-06-01', DATE '2026-11-30', INTERVAL 1 DAY) t(d)"""),
        "fact_shift": sql("SELECT * EXCLUDE (oee_reported_by_site) FROM fact_shift"),
        "fact_downtime": sql("""SELECT 'A' AS site, line, CAST(start_ts AS DATE) AS date, reason_code, duration_min FROM downtime_event
                                UNION ALL SELECT 'B', line, date, reason_code, duration_min FROM siteb_stop_std"""),
        "fact_defect": sql("SELECT * FROM defect_count"),
        "fact_lot": sql("SELECT l.*, m.supplier, m.coa_viscosity_cp FROM lot l JOIN material_lot m USING (material_lot)"),
        "fact_ncr": sql("SELECT * FROM ncr"),
    }
    for name, df in tables.items():
        df.to_csv(out / f"{name}.csv", index=False)
    (out / "measures.dax").write_text(DAX)
    return list(tables)

-- Star schema views over the raw parquet tables. ${DATA} is replaced with the data folder at run time.
CREATE OR REPLACE VIEW dim_line AS SELECT * FROM read_parquet('${DATA}/dim_line.parquet');
CREATE OR REPLACE VIEW dim_reason AS SELECT * FROM read_parquet('${DATA}/dim_reason.parquet');
CREATE OR REPLACE VIEW dim_defect AS SELECT * FROM read_parquet('${DATA}/dim_defect.parquet');
CREATE OR REPLACE VIEW material_lot AS SELECT * FROM read_parquet('${DATA}/material_lot.parquet');
CREATE OR REPLACE VIEW lot AS SELECT * FROM read_parquet('${DATA}/lot.parquet');
CREATE OR REPLACE VIEW downtime_event AS SELECT * FROM read_parquet('${DATA}/downtime_event.parquet');
CREATE OR REPLACE VIEW defect_count AS SELECT * FROM read_parquet('${DATA}/defect_count.parquet');
CREATE OR REPLACE VIEW historian AS SELECT * FROM read_parquet('${DATA}/historian.parquet');
CREATE OR REPLACE VIEW ncr AS SELECT * FROM read_parquet('${DATA}/ncr.parquet');

-- Site A shift facts, already in the network standard
CREATE OR REPLACE VIEW fact_shift_a AS
SELECT site, line, lot_id, date, week, shift, scheduled_min, planned_stop_min, downtime_min, run_min,
       ideal_rate_per_min, total_count, first_pass_good, reworked_good, scrap_count
FROM read_parquet('${DATA}/production_shift.parquet');

-- Site B harmonised to the network standard (see config/metric_dictionary.yaml)
CREATE OR REPLACE VIEW siteb_stop_std AS
SELECT d.LINE_ID AS line, CAST(d.PROD_DATE AS DATE) AS date, d.SHIFT_NO,
       m.std_code AS reason_code, d.STOP_HRS * 60 AS duration_min
FROM read_parquet('${DATA}/siteb_raw_downtime.parquet') d
JOIN siteb_code_map m ON m.site_code = d.STOP_CODE;

CREATE OR REPLACE VIEW fact_shift_b AS
WITH stops AS (
    SELECT line, date, SHIFT_NO,
           SUM(CASE WHEN reason_code IN ('BRK', 'PM') THEN duration_min ELSE 0 END) AS planned_stop_min,
           SUM(CASE WHEN reason_code NOT IN ('BRK', 'PM') THEN duration_min ELSE 0 END) AS downtime_min
    FROM siteb_stop_std GROUP BY ALL
)
SELECT 'B' AS site, s.LINE_ID AS line,
       s.LINE_ID || '-' || strftime(CAST(s.PROD_DATE AS DATE), '%y%m%d') || chr(CAST(64 + s.SHIFT_NO AS INTEGER)) AS lot_id,
       CAST(s.PROD_DATE AS DATE) AS date,
       CAST(floor(date_diff('day', DATE '2026-06-01', CAST(s.PROD_DATE AS DATE)) / 7) + 1 AS INTEGER) AS week,
       chr(CAST(64 + s.SHIFT_NO AS INTEGER)) AS shift,
       s.SHIFT_HRS * 60 AS scheduled_min, st.planned_stop_min, st.downtime_min,
       s.RUN_HRS * 60 AS run_min, s.RATED_SPEED_UPM AS ideal_rate_per_min,
       s.BOXES_GOOD * 50 + s.UNITS_REJECTED AS total_count,      -- partial boxes are lost in the source
       s.BOXES_GOOD * 50 AS first_pass_good, 0 AS reworked_good, s.UNITS_REJECTED AS scrap_count,
       s.OEE_REPORTED AS oee_reported_by_site
FROM read_parquet('${DATA}/siteb_raw_shift.parquet') s
JOIN stops st ON st.line = s.LINE_ID AND st.date = CAST(s.PROD_DATE AS DATE) AND st.SHIFT_NO = s.SHIFT_NO;

CREATE OR REPLACE VIEW fact_shift AS
SELECT *, NULL::DOUBLE AS oee_reported_by_site FROM fact_shift_a
UNION ALL BY NAME
SELECT * FROM fact_shift_b;

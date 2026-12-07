-- name: oee_weekly
-- OEE rolled up correctly: sum times and counts, then recompute ratios.
SELECT site, line, week,
       SUM(run_min) / SUM(scheduled_min - planned_stop_min)                     AS availability,
       SUM(total_count / ideal_rate_per_min) / SUM(run_min)                    AS performance,
       SUM(first_pass_good)::DOUBLE / SUM(total_count)                         AS quality,
       (SUM(run_min) / SUM(scheduled_min - planned_stop_min))
         * (SUM(total_count / ideal_rate_per_min) / SUM(run_min))
         * (SUM(first_pass_good)::DOUBLE / SUM(total_count))                   AS oee,
       SUM(total_count) AS total_count, SUM(scrap_count) AS scrap_count
FROM fact_shift GROUP BY ALL ORDER BY site, line, week;

-- name: oee_period
SELECT site, line,
       SUM(run_min) / SUM(scheduled_min - planned_stop_min) AS availability,
       SUM(total_count / ideal_rate_per_min) / SUM(run_min) AS performance,
       SUM(first_pass_good)::DOUBLE / SUM(total_count) AS quality,
       (SUM(run_min) / SUM(scheduled_min - planned_stop_min)) * (SUM(total_count / ideal_rate_per_min) / SUM(run_min))
         * (SUM(first_pass_good)::DOUBLE / SUM(total_count)) AS oee,
       (SUM(first_pass_good) + SUM(reworked_good))::DOUBLE / SUM(total_count) AS final_yield,
       SUM(scrap_count)::DOUBLE / SUM(total_count) AS scrap_rate,
       AVG(oee_reported_by_site) AS oee_as_reported_by_site
FROM fact_shift GROUP BY ALL ORDER BY site, line;

-- name: oee_rolling4
-- 4-week rolling OEE per line (window function over weekly sums)
WITH w AS (
    SELECT site, line, week, SUM(run_min) AS run, SUM(scheduled_min - planned_stop_min) AS ppt,
           SUM(total_count / ideal_rate_per_min) AS ideal_min, SUM(first_pass_good) AS good, SUM(total_count) AS total
    FROM fact_shift GROUP BY ALL
)
SELECT site, line, week,
       (SUM(ideal_min) OVER win / SUM(ppt) OVER win) * (SUM(good) OVER win::DOUBLE / SUM(total) OVER win) AS oee_4wk
FROM w
WINDOW win AS (PARTITION BY site, line ORDER BY week ROWS BETWEEN 3 PRECEDING AND CURRENT ROW)
ORDER BY site, line, week;

-- name: loss_waterfall
-- Where planned production time goes, per line (minutes), the classic OEE loss tree
SELECT site, line,
       SUM(scheduled_min - planned_stop_min) AS planned_production_min,
       SUM(downtime_min) AS availability_loss_min,
       SUM(run_min - total_count / ideal_rate_per_min) AS performance_loss_min,
       SUM(scrap_count / ideal_rate_per_min + (total_count - first_pass_good - scrap_count) / ideal_rate_per_min)
           AS quality_loss_min,
       SUM(first_pass_good / ideal_rate_per_min) AS fully_productive_min
FROM fact_shift GROUP BY ALL ORDER BY site, line;

-- name: downtime_pareto
-- Unplanned downtime by standard reason across both sites, with cumulative share
WITH stops AS (
    SELECT 'A' AS site, line, reason_code, duration_min FROM downtime_event
    UNION ALL
    SELECT 'B', line, reason_code, duration_min FROM siteb_stop_std
), agg AS (
    SELECT s.site, s.line, s.reason_code, r.description, r.category,
           COUNT(*) AS events, SUM(duration_min) AS minutes
    FROM stops s JOIN dim_reason r USING (reason_code)
    WHERE NOT r.is_planned GROUP BY ALL
)
SELECT *, minutes / SUM(minutes) OVER (PARTITION BY site, line) AS share,
       SUM(minutes) OVER (PARTITION BY site, line ORDER BY minutes DESC
                          ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
         / SUM(minutes) OVER (PARTITION BY site, line) AS cumulative_share
FROM agg ORDER BY site, line, minutes DESC;

-- name: reliability
-- MTBF and MTTR from equipment-failure stops, by line and month
WITH f AS (
    SELECT line, date_trunc('month', start_ts) AS month, COUNT(*) AS failures, SUM(duration_min) AS repair_min
    FROM downtime_event JOIN dim_reason USING (reason_code)
    WHERE category = 'Equipment failure' GROUP BY ALL
), r AS (
    SELECT line, date_trunc('month', CAST(date AS TIMESTAMP)) AS month, SUM(run_min) AS run_min
    FROM fact_shift_a GROUP BY ALL
)
SELECT f.line, f.month, f.failures, r.run_min / f.failures AS mtbf_min, f.repair_min / f.failures AS mttr_min
FROM f JOIN r USING (line, month) ORDER BY f.line, f.month;

-- name: changeover
SELECT line, CAST(floor(date_diff('day', DATE '2026-06-01', CAST(start_ts AS DATE)) / 7) + 1 AS INTEGER) AS week,
       COUNT(*) AS changeovers, median(duration_min) AS median_min, quantile_cont(duration_min, 0.9) AS p90_min
FROM downtime_event WHERE reason_code = 'CO' GROUP BY ALL ORDER BY line, week;

-- name: defect_weekly
SELECT d.line, l.week, d.defect_code, SUM(d.qty) AS qty, SUM(s.total_count) AS produced,
       SUM(d.qty)::DOUBLE / SUM(s.total_count) AS rate
FROM defect_count d JOIN lot l USING (lot_id) JOIN fact_shift_a s USING (lot_id)
GROUP BY ALL ORDER BY d.line, l.week, d.defect_code;

-- name: scrap_cost
SELECT s.site, s.line, s.week, SUM(s.scrap_count * dl.unit_cost_eur) AS scrap_cost_eur
FROM fact_shift s JOIN dim_line dl ON dl.line = s.line GROUP BY ALL ORDER BY s.site, s.line, s.week;

-- name: ncr_status
SELECT line, COUNT(*) AS ncrs, COUNT(*) FILTER (WHERE closed IS NULL) AS open_ncrs,
       AVG(date_diff('day', opened, COALESCE(closed, DATE '2026-11-30'))) AS avg_age_days,
       COUNT(*) FILTER (WHERE closed IS NULL AND date_diff('day', opened, DATE '2026-11-30') > 30) AS open_over_30d,
       string_agg(DISTINCT capa_id, ', ') AS capas
FROM ncr GROUP BY ALL ORDER BY line;

-- name: historian_vs_mes
-- Industry 4.0 data reliability check: stops seen by the line-speed tag (>= 5 minutes at 0 m/min)
-- that have no matching MES downtime event. Gaps-and-islands over 2.6M historian rows.
WITH speed AS (
    SELECT line, ts, value = 0 AS stopped,
           ROW_NUMBER() OVER (PARTITION BY line ORDER BY ts)
         - ROW_NUMBER() OVER (PARTITION BY line, value = 0 ORDER BY ts) AS grp
    FROM historian WHERE tag = 'line_speed_mpm'
), islands AS (
    SELECT line, MIN(ts) AS start_ts, MAX(ts) + INTERVAL 1 MINUTE AS end_ts, COUNT(*) AS minutes
    FROM speed WHERE stopped GROUP BY line, grp HAVING COUNT(*) >= 5
)
SELECT i.line, i.start_ts, i.minutes
FROM islands i
WHERE NOT EXISTS (
    SELECT 1 FROM downtime_event e
    WHERE e.line = i.line
      AND e.start_ts < i.end_ts
      AND e.start_ts + to_milliseconds(CAST(e.duration_min * 60000 AS BIGINT)) > i.start_ts
)
ORDER BY i.line, i.start_ts;

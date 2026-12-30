-- Trips of each day and their average over the last 7 days, the current one included.
-- 6 PRECEDING plus the current row makes 7 rows.
-- The first 6 days have fewer than 7 days behind them: their average is not complete.
-- It reads the materialized view daily_totals, defined in schema.sql.

SELECT
    day,
    trips,
    round(avg(trips) OVER (ORDER BY day ROWS BETWEEN 6 PRECEDING AND CURRENT ROW), 2) AS avg_7_days
FROM daily_totals
ORDER BY day;

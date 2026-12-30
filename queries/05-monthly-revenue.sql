-- Revenue of each month and its change in percent from the previous month.
-- It reads the materialized view monthly_revenue, defined in schema.sql.
-- The first month has no previous one: its change is NULL, not 0.

WITH with_previous AS (
    SELECT month, revenue, lag(revenue) OVER (ORDER BY month) AS previous_revenue
    FROM monthly_revenue
)
SELECT
    to_char(month, 'YYYY-MM') AS month,
    revenue,
    previous_revenue,
    round((revenue - previous_revenue) / previous_revenue * 100, 1) AS change_pct
FROM with_previous
ORDER BY month;

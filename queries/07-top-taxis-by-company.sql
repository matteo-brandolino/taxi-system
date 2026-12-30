-- The 3 taxis with the highest revenue in each company.
-- A taxi that changed company has one row for each of them.
-- Trips without a known taxi are removed before the ranking, so they do not take a position.
-- A company with fewer than 3 taxis has fewer than 3 rows.

WITH taxi_revenue AS (
    SELECT company_id, taxi_id, sum(trip_total) AS revenue
    FROM trips
    WHERE taxi_id IS NOT NULL
    GROUP BY company_id, taxi_id
),
ranked AS (
    SELECT
        company_id, taxi_id, revenue,
        row_number() OVER (PARTITION BY company_id ORDER BY revenue DESC) AS position
    FROM taxi_revenue
)
SELECT c.name AS company, r.position, r.taxi_id, r.revenue
FROM ranked r
JOIN companies c ON c.id = r.company_id
WHERE r.position <= 3
ORDER BY company, r.position;

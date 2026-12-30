-- The 10 most frequent routes, from one area to another, in 2024 and 2025.
-- Trips with a missing area are removed: their route is unknown.
-- share_pct is calculated on all the known routes, not only on these 10.

WITH routes AS (
    SELECT pickup_area_id, dropoff_area_id, count(*) AS trips, avg(trip_total) AS average_total
    FROM trips
    WHERE pickup_area_id IS NOT NULL
      AND dropoff_area_id IS NOT NULL
    GROUP BY pickup_area_id, dropoff_area_id
)
SELECT
    pa.name AS pickup_area,
    da.name AS dropoff_area,
    r.trips,
    round(r.trips / sum(r.trips) OVER () * 100, 1) AS share_pct,
    round(r.average_total, 2) AS average_total
FROM routes r
JOIN areas pa ON pa.id = r.pickup_area_id
JOIN areas da ON da.id = r.dropoff_area_id
ORDER BY r.trips DESC
LIMIT 10;

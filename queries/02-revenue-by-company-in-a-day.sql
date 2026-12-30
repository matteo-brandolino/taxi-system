-- Trips and revenue of each company on June 12, 2025.
-- LEFT JOIN keeps the trips without a company.
-- Trips without a total are counted, and sum() skips them.

SELECT c.name, count(*) AS trips, sum(t.trip_total) AS revenue
FROM trips t
LEFT JOIN companies c ON c.id = t.company_id
WHERE t.trip_start_timestamp >= '2025-06-12'
  AND t.trip_start_timestamp <  '2025-06-13'
GROUP BY c.id
ORDER BY revenue DESC NULLS LAST;

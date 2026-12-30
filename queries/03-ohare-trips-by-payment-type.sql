-- Trips from O'Hare (area 76) on June 12, 2025, by payment type.
-- Trips without a total are counted, and avg() skips them.

SELECT p.name, count(*) AS trips, round(avg(t.trip_total), 2) AS average_total
FROM trips t
LEFT JOIN payment_types p ON p.id = t.payment_type_id
WHERE t.trip_start_timestamp >= '2025-06-12'
  AND t.trip_start_timestamp <  '2025-06-13'
  AND t.pickup_area_id = 76
GROUP BY p.id
ORDER BY trips DESC;

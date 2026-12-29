-- Trips with a total over $1,000, from the most expensive.
-- areas is joined twice: once for the pickup, once for the dropoff.
-- LEFT JOIN matters: 401 of these 1,376 trips have at least one area missing.

SELECT
    t.trip_start_timestamp,
    c.name  AS company,
    pa.name AS pickup_area,
    da.name AS dropoff_area,
    t.trip_seconds,
    t.trip_miles,
    t.trip_total
FROM trips t
LEFT JOIN companies c ON c.id = t.company_id
LEFT JOIN areas pa ON pa.id = t.pickup_area_id
LEFT JOIN areas da ON da.id = t.dropoff_area_id
WHERE t.trip_total > 1000
ORDER BY t.trip_total DESC, t.id DESC;

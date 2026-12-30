-- Taxis without trips in December 2025, the last month loaded, and the date of their last trip.
-- It starts from taxis, not from trips: a taxi without any trip would appear too.
-- MATERIALIZED makes the subquery run once per taxi. The index on (taxi_id, trip_start_timestamp, id) makes it fast.

WITH last_trips AS MATERIALIZED (
    SELECT
        t.id AS taxi_id,
        (SELECT max(trip_start_timestamp) FROM trips WHERE taxi_id = t.id) AS last_trip
    FROM taxis t
)
SELECT
    taxi_id,
    last_trip::date AS last_trip,
    DATE '2025-12-31' - last_trip::date AS idle_days
FROM last_trips
WHERE last_trip < '2025-12-01'
   OR last_trip IS NULL
ORDER BY last_trip DESC NULLS LAST, taxi_id;

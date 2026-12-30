-- Average wait of a taxi between two trips, on June 12, 2025.
-- Start times are rounded to 15 minutes: id makes the order the same at every run.
-- The last WHERE removes the first trip of each taxi, which has no previous one,
-- and the trips that start before the end of the previous one: their wait is unknown, not 0.

WITH trips_with_previous AS (
    SELECT
        taxi_id, trip_start_timestamp,
        lag(trip_end_timestamp) OVER (PARTITION BY taxi_id ORDER BY trip_start_timestamp, id) AS previous_end
    FROM trips
    WHERE trip_start_timestamp >= '2025-06-12'
      AND trip_start_timestamp <  '2025-06-13'
)
SELECT
    count(*) AS waits,
    avg(trip_start_timestamp - previous_end) AS average_wait
FROM trips_with_previous
WHERE trip_start_timestamp >= previous_end;

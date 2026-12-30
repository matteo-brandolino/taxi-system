-- The last 20 trips of one taxi.
-- Taxi 1179 is the one with the most trips.
-- Start times are rounded to 15 minutes: id makes the order the same at every run.

SELECT trip_id, trip_start_timestamp, trip_seconds, trip_total, pickup_area_id, dropoff_area_id
FROM trips
WHERE taxi_id = 1179
ORDER BY trip_start_timestamp DESC, id DESC
LIMIT 20;

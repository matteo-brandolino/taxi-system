-- Transform: fills the final tables from trips_raw. Load areas first (see reference/areas.csv).
-- Safe to run again: rows that already exist are skipped.
-- Check the INSERT counts: 0 new trips means the data was already loaded.

INSERT INTO companies (name)
SELECT DISTINCT company
FROM trips_raw
WHERE company IS NOT NULL
ON CONFLICT (name) DO NOTHING;

INSERT INTO payment_types (name)
SELECT DISTINCT payment_type
FROM trips_raw
WHERE payment_type IS NOT NULL
ON CONFLICT (name) DO NOTHING;

-- 'NA' is a missing value written as text
INSERT INTO taxis (chicago_id)
SELECT DISTINCT taxi_id
FROM trips_raw
WHERE taxi_id <> 'NA'
ON CONFLICT (chicago_id) DO NOTHING;

-- LEFT JOIN keeps the trips without a match, such as the one with taxi 'NA'
INSERT INTO trips (
    trip_id, taxi_id, company_id, payment_type_id,
    pickup_area_id, dropoff_area_id,
    trip_start_timestamp, trip_end_timestamp,
    trip_seconds, trip_miles,
    fare, tips, tolls, extras, trip_total
)
SELECT
    r.trip_id, t.id, c.id, p.id,
    r.pickup_community_area, r.dropoff_community_area,
    r.trip_start_timestamp,
    -- an end before the start is wrong: store it as unknown
    CASE WHEN r.trip_end_timestamp >= r.trip_start_timestamp
         THEN r.trip_end_timestamp
    END,
    r.trip_seconds, r.trip_miles,
    r.fare, r.tips, r.tolls, r.extras, r.trip_total
FROM trips_raw r
LEFT JOIN taxis t ON t.chicago_id = r.taxi_id
LEFT JOIN companies c ON c.name = r.company
LEFT JOIN payment_types p ON p.name = r.payment_type
ON CONFLICT (trip_id) DO NOTHING;

-- Last, because it reads the new trips. In the same transaction: if it fails, the trips go back too.
REFRESH MATERIALIZED VIEW monthly_revenue;

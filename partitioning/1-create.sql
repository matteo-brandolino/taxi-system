-- A copy of trips divided by month, next to the original table.
-- A key must contain the partition column: each partition only checks itself.

CREATE TABLE trips_partitioned (
    id                   BIGINT GENERATED ALWAYS AS IDENTITY,
    trip_id              TEXT,
    taxi_id              INT,
    company_id           INT,
    payment_type_id      INT,
    pickup_area_id       INT,
    dropoff_area_id      INT,
    trip_start_timestamp TIMESTAMP NOT NULL,
    trip_end_timestamp   TIMESTAMP,
    trip_seconds         INT CHECK (trip_seconds >= 0),
    trip_miles           FLOAT CHECK (trip_miles >= 0),
    fare                 DECIMAL(10, 2) CHECK (fare >= 0),
    tips                 DECIMAL(10, 2) CHECK (tips >= 0),
    tolls                DECIMAL(10, 2) CHECK (tolls >= 0),
    extras               DECIMAL(10, 2) CHECK (extras >= 0),
    trip_total           DECIMAL(10, 2) CHECK (trip_total >= 0),
    CHECK (trip_end_timestamp >= trip_start_timestamp)
) PARTITION BY RANGE (trip_start_timestamp);

-- One partition per month: the start is included, the end is not. For example:
--   CREATE TABLE trips_2025_06 PARTITION OF trips_partitioned
--       FOR VALUES FROM ('2025-06-01') TO ('2025-07-01');
-- This query writes the 24 commands, and \gexec runs them.
SELECT format(
    'CREATE TABLE trips_%s PARTITION OF trips_partitioned FOR VALUES FROM (%L) TO (%L)',
    to_char(month, 'YYYY_MM'), month::date, (month + INTERVAL '1 month')::date
)
FROM generate_series(TIMESTAMP '2024-01-01', '2025-12-01', '1 month') AS month
\gexec

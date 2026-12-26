CREATE TABLE trips_raw (
    trip_id TEXT,
    taxi_id TEXT,
    trip_start_timestamp TIMESTAMP,
    trip_end_timestamp TIMESTAMP,
    trip_seconds INT,
    trip_miles FLOAT,
    pickup_community_area INT,
    dropoff_community_area INT,
    fare DECIMAL(10, 2),
    tips DECIMAL(10, 2),
    tolls DECIMAL(10, 2),
    extras DECIMAL(10, 2),
    trip_total DECIMAL(10, 2),
    payment_type VARCHAR(50),
    company VARCHAR(100)
);
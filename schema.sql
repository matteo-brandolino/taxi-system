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

-- Final schema. Referenced tables come first, trips comes last.

CREATE TABLE areas (
    id   INT PRIMARY KEY,  -- official Chicago community area number
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE companies (
    id   INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE payment_types (
    id   INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE taxis (
    id         INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    chicago_id TEXT NOT NULL UNIQUE  -- 128-character anonymized id
);

CREATE TABLE trips (
    id                   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    trip_id              TEXT UNIQUE,  -- Chicago id, NULL for trips created by our API
    taxi_id              INT REFERENCES taxis (id),
    company_id           INT REFERENCES companies (id),  -- here, not in taxis: a taxi can change company
    payment_type_id      INT REFERENCES payment_types (id),
    pickup_area_id       INT REFERENCES areas (id),
    dropoff_area_id      INT REFERENCES areas (id),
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
);

-- Indexes. Measurements in docs/stage-1-slow-queries.md

-- The last trips of a taxi: the trips are already in order, so there is no sort
CREATE INDEX trips_taxi_id_start_idx ON trips (taxi_id, trip_start_timestamp, id);

-- The trips of a day or of any other period
CREATE INDEX trips_start_idx ON trips (trip_start_timestamp);

-- The very expensive trips, 1 in 10,000: a partial index contains only them
CREATE INDEX trips_expensive_idx ON trips (trip_total) WHERE trip_total > 1000;

-- Materialized views. They do not update by themselves: elt/3-transform.sql refreshes them at every load

-- Trips and revenue of each day: 731 rows instead of 13.3 million trips to add up every time
CREATE MATERIALIZED VIEW daily_totals AS
SELECT date_trunc('day', trip_start_timestamp) AS day, count(*) AS trips, sum(trip_total) AS revenue
FROM trips
GROUP BY day;

-- Added after the copy: faster than checking and updating them at every row.
-- Each command creates one index in every partition.

ALTER TABLE trips_partitioned ADD PRIMARY KEY (id, trip_start_timestamp);
ALTER TABLE trips_partitioned ADD UNIQUE (trip_id, trip_start_timestamp);

ALTER TABLE trips_partitioned
    ADD FOREIGN KEY (taxi_id) REFERENCES taxis (id),
    ADD FOREIGN KEY (company_id) REFERENCES companies (id),
    ADD FOREIGN KEY (payment_type_id) REFERENCES payment_types (id),
    ADD FOREIGN KEY (pickup_area_id) REFERENCES areas (id),
    ADD FOREIGN KEY (dropoff_area_id) REFERENCES areas (id);

-- The same indexes as trips
CREATE INDEX trips_partitioned_taxi_id_start_idx ON trips_partitioned (taxi_id, trip_start_timestamp, id);
CREATE INDEX trips_partitioned_start_idx ON trips_partitioned (trip_start_timestamp);
CREATE INDEX trips_partitioned_expensive_idx ON trips_partitioned (trip_total) WHERE trip_total > 1000;

VACUUM ANALYZE trips_partitioned;

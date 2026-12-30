-- Copies the trips: PostgreSQL puts each one in the partition of its month.
-- OVERRIDING SYSTEM VALUE keeps the original ids.

INSERT INTO trips_partitioned OVERRIDING SYSTEM VALUE
SELECT * FROM trips;

-- The next generated id must come after the copied ones
SELECT setval(pg_get_serial_sequence('trips_partitioned', 'id'), (SELECT max(id) FROM trips));

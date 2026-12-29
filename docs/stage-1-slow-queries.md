# Stage 1: slow queries

Branch: `stage-1/slow-queries` (in progress)

This branch writes 10 analysis queries on the 13,306,188 trips of the [full load](stage-1-load-trips.md), then makes the 5 slowest ones faster. Every change is measured before and after.

| File | Purpose |
|---|---|
| `queries/` | One file per query |
| `schema.sql` | Now also contains the indexes worth keeping |

## Results

| Query | Before | After | Change |
|---|---|---|---|
| [1. Last 20 trips of a taxi](#query-1-last-20-trips-of-a-taxi) | 833 ms | 0.36 ms | Index on `(taxi_id, trip_start_timestamp, id)` |

## How it was measured

- `VACUUM ANALYZE trips;` once before starting, so the statistics are up to date.
- `EXPLAIN (ANALYZE, BUFFERS)`, 3 runs in a row. The time is the median `Execution Time`, measured inside the server.
- One change at a time.

To run a query, from the root of the repository:

```bash
docker compose exec -T postgres psql -U taxi -d taxi < queries/01-last-trips-of-a-taxi.sql
```

## Query 1: last 20 trips of a taxi

File: `queries/01-last-trips-of-a-taxi.sql`

It uses taxi 1179, the one with the most trips: 20,252. The id is generated during the load, so it can be different in another database. This finds it:

```sql
SELECT taxi_id, count(*) AS trips
FROM trips
GROUP BY taxi_id
ORDER BY trips DESC
LIMIT 5;
```

**The order needs a tiebreaker.** Start times are rounded to 15 minutes, and two trips of this taxi start on December 29, 2025 at 07:45. With `ORDER BY trip_start_timestamp DESC` alone, their order is not guaranteed. Adding `id DESC` makes the result the same at every run.

### Before and after

| | No index | `(taxi_id)` | `(taxi_id, trip_start_timestamp, id)` |
|---|---|---|---|
| Scan | `Parallel Seq Scan` | `Bitmap Heap Scan` | `Index Scan Backward` |
| Trips of the taxi read | 20,252 | 20,252 | 20 |
| Trips of other taxis read | 13,285,935 | 0 | 0 |
| Pages read | 264,321 | 18,125 | 24 |
| Sort | yes | yes | no |
| Time | 833 ms | 256 ms | 0.36 ms |
| Index size | - | 89 MB | 515 MB |
| Time to create the index | - | 9 s | 14 s |

### What the plans show

- **Without an index, the problem is reading, not sorting.** PostgreSQL reads the whole table, and only 0.15% of the rows are useful. The scan ends at 748 ms out of 833.
- **With `loops=3`, `rows` is an average per process.** 6,750.67 × 3 = 20,252 trips.
- **Running the query again does not make it faster.** For a large sequential scan PostgreSQL uses only a small part of its cache.
- **The index on `taxi_id` finds the trips, but not the latest ones.** It still reads all 20,252 of them, and they are spread over 18,105 pages, because the trips were loaded by month and not by taxi.
- **The index on three columns stores the trips of a taxi already in order.** PostgreSQL goes to the last one, reads 20 and stops.

### Choices

- **The column with `=` first, then the ones of `ORDER BY`.** With the time first, the trips of one taxi would be mixed with all the others.
- **No `DESC` in the index.** PostgreSQL can read an index backward.
- **The index on `taxi_id` was deleted.** The new one starts with the same column, so it can also find all the trips of a taxi.
- **Price: 515 MB.** An index on `taxi_id` alone stores repeated values once per group of rows. With `id` every entry is different, so nothing can be grouped.

## Questions and answers

Try to answer out loud before reading.

**1. Does creating an index in production block the database?**
`CREATE INDEX` blocks the writes on that table until it ends, not the reads, and not the other tables. `CREATE INDEX CONCURRENTLY` lets the writes continue. Its price: it is slower, it cannot run inside a transaction, and if it fails it leaves an `INVALID` index to delete. `DROP INDEX` is quick but blocks the reads too, so it also has a `CONCURRENTLY` version.

**2. Are 515 MB too many for one index?**
It depends on how often the query runs. For a monthly report, 833 ms are fine and the index is not worth it. For a screen that opens all the time, such as "my last trips", it is. Disk space is the smaller cost: every `INSERT` must also update the index, and the pages in use take space in the cache. The indexes on `trips` now take 1,931 MB, almost as much as the table (2,065 MB).

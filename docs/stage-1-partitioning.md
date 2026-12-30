# Stage 1: partitions by month

Branch: `stage-1/partitioning`

This branch divides a copy of `trips` by month and measures the same queries on both tables. **Result: `trips` stays as it is.** On this data the partitions save a few milliseconds on two queries and make most of the others slower.

| File | Purpose |
|---|---|
| `partitioning/1-create.sql` | Creates `trips_partitioned` and its 24 partitions |
| `partitioning/2-copy.sql` | Copies the trips |
| `partitioning/3-keys-and-indexes.sql` | Adds the keys and the same indexes as `trips` |

`schema.sql` does not change. The three files are kept to repeat the experiment.

## What a partitioned table is

One table for those who use it, many tables on disk:

```text
trips_partitioned          (only the structure, no rows)
 ├── trips_2024_01
 ├── ...
 └── trips_2025_12
```

- **PostgreSQL chooses the partition of each row** by looking at `trip_start_timestamp`.
- **A query on June 12, 2025 opens only `trips_2025_06`.** This is called partition pruning.
- **The start of a partition is included, the end is not.** June goes from `2025-06-01` to `2025-07-01`. With `TO ('2025-06-30')` the whole last day would have no partition.
- **A row without a partition is refused:** `no partition of relation found for row`. A load of January 2026 would fail until its partition is created. A `DEFAULT` partition would accept it, but nobody would notice that a month is missing.

### Partitions, indexes and materialized views

| | What it does | Good for |
|---|---|---|
| Index | Says where the rows are | A few rows among many |
| Materialized view | Stores a result | A summary of many rows |
| Partitions | Divide the rows into blocks | Many rows of the same period, and deleting a whole period |

Partitions do not replace `daily_totals`: the revenue of all the months still needs all the partitions.

## Existing data

A normal table cannot be turned into a partitioned one. A new table is created, already divided, and the trips are copied into it. At the end, if it is worth it, the two tables exchange their names.

| Step | Time |
|---|---|
| Copy 13,306,188 trips | 52 s |
| Primary key | 30 s |
| `UNIQUE (trip_id, trip_start_timestamp)` | 34 s |
| Foreign keys | 16 s |
| The other three indexes | 20 s |
| `VACUUM ANALYZE` | 34 s |

The keys come after the copy, so they are not checked and updated at every row. The copy has the same trips and revenue as `trips`, in total and for each day. The size is the same too: 2,066 MB, plus 1,989 MB of indexes.

## The keys

```text
ERROR:  unique constraint on partitioned table must include all partitioning columns
```

Each partition has its own index and only checks itself, so `UNIQUE (trip_id)` is not possible. The keys become `(id, trip_start_timestamp)` and `(trip_id, trip_start_timestamp)`:

- **Loading the same file twice** still creates no duplicates.
- **If Chicago corrects the start time of a trip**, both versions are accepted, and the revenue counts them twice. Today `UNIQUE (trip_id)` prevents it.

| Solution | Problem |
|---|---|
| Look for duplicates after each load | It finds them, it does not prevent them |
| Empty the partition of the month and load it again | It would also delete the trips created by our API |
| A separate table with only the `trip_id`s | One more index of over 1 GB |

## Measurements

Median of 5 runs after a first one not counted, 3 runs for query 5. Same results on both tables.

| Query | `trips` | Partitioned |
|---|---|---|
| 1. Last 20 trips of a taxi | 0.12 ms | 0.19 ms |
| 2. Revenue by company in a day | 35 ms | 27 ms |
| 3. O'Hare trips in a day | 15 ms | 11 ms |
| 4. Trips over $1,000 | 49 ms | 271 ms |
| 5. Monthly revenue, without the view | 3,709 ms | 4,467 ms |
| 8. Wait between trips in a day | 59 ms | 60 ms |
| 10. Idle taxis | 44 ms | 71 ms |
| One trip by `trip_id` | 0.04 ms | 0.40 ms |

Deleting January 2024, 425,203 trips, both on the partitioned table:

| | Time |
|---|---|
| `DELETE ... WHERE trip_start_timestamp < '2024-02-01'` | 590 ms |
| `DROP TABLE trips_2024_01` | 47 ms |

### What they show

- **With a date, the gain is small.** The index on the time already found the day quickly.
- **Without a date, PostgreSQL looks in all the partitions.** A trip by `trip_id` needs 73 pages instead of 5, because there are 24 indexes instead of one.
- **Query 1 is an exception among them.** It goes through the months from the last one and stops when it has 20 trips, so it reads only December 2025. Even so, planning goes from 0.15 to 2.45 ms, more than the query itself.
- **Query 4 is slowed down by the JIT compiler**, which prepares 360 functions for the 24 partitions. With `SET jit = off` it takes about 46 ms, as on `trips`.
- **Query 5 is about 20% slower**, with and without JIT. The cause was not investigated.
- **`DROP` removes the files of a month, `DELETE` marks the rows one by one.** The dead rows then have to be cleaned by `VACUUM`.

## Choice

**`trips` is not partitioned.**

- No important gain in time: the two queries that improve were already fast.
- `trip_id` would no longer be unique by itself.
- There are no old months to delete, which is the main advantage of partitions.

It would be worth it with a much larger table, or if only the last 24 months were kept, dropping the oldest one at every load.

`trips_start_idx` stays too: without partitions, queries 2, 3 and 8 need it.

## Questions

Try to answer out loud, without looking at the notes. The answers are hidden below.

1. When is it worth partitioning a table?
2. Why must the primary key contain the partition column?
3. Which queries get slower, and why?
4. Do partitions replace indexes?
5. How would you partition a table in production, while new rows arrive?

<details>
<summary>Answers</summary>

**1. When is it worth partitioning a table?**

When the queries almost always filter on the partition column and read a large part of a period, or when old periods must be deleted. Not only because a table has millions of rows: with the right indexes, 13 million are not many.

**2. Why must the primary key contain the partition column?**

Each partition has its own index. To guarantee that an `id` is unique in the whole table, PostgreSQL would have to look in all of them at every `INSERT`, and it does not do it.

**3. Which queries get slower, and why?**

Those without a filter on the partition column: they look in every partition, and planning takes longer too.

**4. Do partitions replace indexes?**

No. The partition reduces the search to a month, the index finds the rows inside it.

**5. How would you partition a table in production, while new rows arrive?**

The simple copy is not enough: the rows that arrive in the meantime would be missing. They must be written to both tables, or copied again before exchanging the names. This is why it is better to decide early.

</details>

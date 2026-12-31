# Stage 1: slow queries

Branch: `stage-1/slow-queries`

This branch writes 10 analysis queries on the 13,306,188 trips of the [full load](stage-1-load-trips.md), then makes 6 of them faster. Queries 7 and 9 are among the slowest, but they stay as they are: they are occasional reports. Every change is measured before and after.

| File | Purpose |
|---|---|
| `queries/` | One file per query |
| `schema.sql` | Now also contains the indexes worth keeping and a materialized view |
| `elt/3-transform.sql` | Now also refreshes the materialized view |

## Results

| Query | Before | After | Change |
|---|---|---|---|
| [1. Last 20 trips of a taxi](#query-1-last-20-trips-of-a-taxi) | 833 ms | 0.36 ms | Index on `(taxi_id, trip_start_timestamp, id)` |
| [2. Revenue by company in a day](#query-2-revenue-by-company-in-a-day) | 1,121 ms | 61 ms | Index on `(trip_start_timestamp)` |
| [3. Trips from O'Hare by payment type](#query-3-trips-from-ohare-by-payment-type) | 30 ms | - | None: the index of query 2 is enough |
| [4. Trips over $1,000](#query-4-trips-over-1000) | 1,628 ms | 41 ms | Partial index on `(trip_total)` |
| [5. Monthly revenue and its change](#query-5-monthly-revenue-and-its-change) | 3,540 ms | 0.65 ms | Materialized view `daily_totals` |
| [6. Trips per day and moving average](#query-6-trips-per-day-and-moving-average) | 2,464 ms | 1.02 ms | The same materialized view |
| [7. Top 3 taxis of each company](#query-7-top-3-taxis-of-each-company) | 3,962 ms | - | None: an occasional report |
| [8. Wait between two trips](#query-8-wait-between-two-trips) | 59 ms | - | None: the index of query 2 is enough |
| [9. Most frequent routes](#query-9-most-frequent-routes) | 3,471 ms | - | None: an occasional report |
| [10. Idle taxis](#query-10-idle-taxis) | 2,401 ms | 45 ms | Query rewritten to use the index of query 1 |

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

## Query 2: revenue by company in a day

File: `queries/02-revenue-by-company-in-a-day.sql`

Trips and revenue of each company on June 12, 2025: 26,516 trips out of 13.3 million.

### Writing the query

- **A range, not `trip_start_timestamp::date`.** The index contains full timestamps. With a conversion on the column, a normal index on it cannot be used.
- **No filter on missing totals.** 50 trips of that day have no total. `sum()` already skips them, while `WHERE trip_total IS NOT NULL` would also remove them from the count.
- **`AND` comes before `OR`.** The first version ended with `... AND trip_total IS NOT NULL OR trip_total < 0`, which also asks for the negative trips of every other day. The result was right only because the `CHECK` allows no negative amounts.

### Before and after

| | No useful index | Index of query 1 | `(trip_start_timestamp)` |
|---|---|---|---|
| Scan | `Parallel Seq Scan` | `Bitmap Heap Scan` | `Index Scan` |
| Index searches | - | 3,658 | 1 |
| Pages read | about 264,000 | 15,524 | 713 |
| Time | 1,121 ms | 83 ms | 61 ms |
| Index size | - | 515 MB, already there | 90 MB |

The three times of the last column were far apart: 54, 61 and 88 ms. Measured again later, one after the other, the index of query 1 took 64 ms (median of 5) and the new one 35 ms (median of 10). The pages do not depend on the moment, so they are the safer comparison.

The first column was measured inside a transaction, with `DROP INDEX` and then `ROLLBACK`. This locks the table, reads included, until the transaction ends: fine on a local database, not in production.

### What the plans show

- **PostgreSQL 18 can use an index without its first column.** It jumps from one taxi to the next and looks for June 12 in each of them: 3,658 searches. This is called a skip scan, and it works because there are only 3,676 taxis.
- **The gain is smaller than in query 1.** The 26,516 trips must be read and added up in any case.
- **The trips of a day are close together.** They are in 527 pages, about 50 per page. The trips of one taxi are about one per page.

### A much smaller index: BRIN

A BRIN index stores only the minimum and maximum value of each block of 128 pages. It works when close rows have close values, as here. Tested in a transaction, then cancelled:

| | B-tree | BRIN |
|---|---|---|
| Size | 90 MB | 88 kB |
| Pages of `trips` read | 527 | 1,024 |
| Time | 35 ms | 59 ms |

**Choice: the B-tree, for now.** It is faster, and the BRIN is not even used while the index of query 1 exists: the planner prefers the skip scan. The [partitions by month](stage-1-partitioning.md) did not change this choice.

## Query 3: trips from O'Hare by payment type

File: `queries/03-ohare-trips-by-payment-type.sql`

Trips that started from O'Hare (area 76) on June 12, 2025: 5,063, of which 22 without a total.

It takes about 30 ms (two runs: 32 and 27) with the indexes that already exist. In the plan, the two conditions are in different places:

- **`Index Cond`: the day.** The index of query 2 finds the 26,516 trips of June 12.
- **`Filter`: the area.** It is not in the index, so PostgreSQL reads all those trips and discards 21,453 of them.

### Would an index on the area help?

An index on `(pickup_area_id, trip_start_timestamp)` finds only the right trips. Tested in a transaction, then cancelled. Median of 10 runs, in the same session:

| | `(trip_start_timestamp)` | `(pickup_area_id, trip_start_timestamp)` |
|---|---|---|
| Trips read and discarded | 21,453 | 0 |
| Pages read | 657 | 546 |
| Time | 15 ms | 8 ms |
| Index size | 90 MB, already there | 140 MB more |

**Choice: no new index.** It would save 7 ms and cost 140 MB, plus one more index to update at every `INSERT`.

**No trips are discarded, but the pages are almost the same.** The trips of a day are close together, and those from O'Hare are spread among them: 525 pages out of 527 contain at least one.

## Query 4: trips over $1,000

File: `queries/04-very-expensive-trips.sql`

1,376 trips out of 13.3 million, 1 in 10,000, with the names of the company and of the two areas.

- **`areas` is joined twice**, with two aliases: one for the pickup and one for the dropoff.
- **`LEFT JOIN` matters here.** 401 of these trips have at least one area missing: a normal `JOIN` would drop 29% of them without any error.

### Before and after

| | No index | Full index on `(trip_total, id)` | Partial index on `(trip_total)` |
|---|---|---|---|
| Pages read | 264,270 | 1,458 | 1,448 |
| Time | 1,628 ms | 41 ms | 41 ms |
| Index size | - | 400 MB | 48 kB |

Median of 5 runs for the first two columns, 7 for the last. The full index was tested in a transaction, then cancelled.

### Choices

- **A partial index.** `CREATE INDEX ... WHERE trip_total > 1000` contains only the trips we look for. It is as fast as the full one, and most `INSERT`s do not touch it.
- **Its limit:** it works only if the filter of the query is inside its own. With `trip_total > 2000` PostgreSQL uses it, with `> 500` it goes back to reading the whole table.
- **No `id` in the index.** PostgreSQL sorted the 1,376 rows again even when it was there.

### What the plans show

- **The estimate is wrong by 46 times:** 63,378 trips expected, 1,376 found. `ANALYZE` divides the totals into 100 ranges with about the same number of trips, and the last one goes from $116.50 to $8,002.50. The planner imagines them spread evenly, but almost all are near the bottom.
- **Finding the trips takes about 1 ms out of 41.** The wrong estimate makes the plan look expensive, so PostgreSQL starts more processes and the JIT compiler. Without JIT the query takes 34 ms.
- **A slow node is not always slow because of its rows.** Reading the 46 companies seems to take 24 ms: most likely it is the time to compile, counted in the first node that runs.

The 5 most expensive trips all cost $9,999.75 and belong to the same company. It looks like a limit of the meter or an error, but the data does not prove it.

## Query 5: monthly revenue and its change

File: `queries/05-monthly-revenue.sql`

The revenue of each month of 2024 and 2025, and its change in percent from the month before.

### Writing the query

It was built in steps, running it after each one: the revenue of each month, the same query in a CTE, the previous month, the percentage.

- **`date_trunc('month', ...)` moves a time to the start of its month.** The result is still a `TIMESTAMP`: `2024-09-01 00:00:00` means September 2024.
- **`GROUP BY` does not guarantee an order.** The first version had no `ORDER BY`, and the months were in order only because that plan sorted them to group them.
- **A CTE (`WITH name AS (...)`)** gives a name to a result, which can then be read like a table.
- **The percentage needs a second CTE.** An alias such as `previous_revenue` cannot be used in the same `SELECT` that creates it.
- **`round` must contain the whole calculation.** The first version, `round(revenue - previous_revenue) / previous_revenue * 100`, rounded the dollars and not the percentage: 1.69642130081536215700 instead of 1.7.
- **The first month is `NULL`, not 0.** 0 would mean "no change", which is false.
- **Calculate first, format at the end.** `to_char` turns the month into text, so it is only in the last `SELECT`. `ORDER BY month` then sorts that text: right with `YYYY-MM`, wrong with month names, where October comes before September.

Two checks: the 24 months add up to $368,559,995.65, the total measured after the load, and February 2024 is +1.7%.

### How `lag` works

```sql
lag(revenue) OVER (ORDER BY month)
```

`OVER (ORDER BY month)` puts the rows in a line, and `lag(revenue)` takes the value from the row before:

| month | revenue | previous_revenue |
|---|---|---|
| 2024-01 | 11,642,390.95 | `NULL` |
| 2024-02 | 11,839,894.80 | 11,642,390.95 |
| 2024-03 | 14,392,074.32 | 11,839,894.80 |

- **It is a window function:** it looks at other rows without merging them. `GROUP BY` goes from 13.3 million trips to 24 months, `OVER` leaves the 24 months as they are and adds a column.
- **The two `ORDER BY` do different things.** The one inside `OVER` decides which row is the previous one, the one at the end decides the order of the result.
- **`lag(revenue, 12)`** goes back 12 rows: the same month of the year before. Here it is `NULL` for all of 2024.
- **`lead(revenue)`** takes the value from the next row.
- **`PARTITION BY company_id`** inside `OVER` would make a separate line for each company.
- **It takes the previous row, not the previous month.** If a month were missing, the next one would be compared with the wrong month, without any error. Here all 24 are present.

### What the data shows

- The largest drop is November 2025, -21.7%. November 2024 was -12.2%.
- March has the largest growth in both years: +21.6% and +30.3%.

### Before and after

| | No change | Index on `(trip_start_timestamp) INCLUDE (trip_total)` | Materialized view `monthly_revenue` |
|---|---|---|---|
| Scan | `Parallel Seq Scan` | `Parallel Index Only Scan` | `Seq Scan` on the view |
| Rows read | 13,306,188 | 13,306,188 | 24 |
| Pages read | about 264,000 | about 51,000 | 1 |
| Time | 3,540 ms | 3,238 ms | 0.19 ms |
| Extra space | - | 400 MB | 24 kB |

Median of 3 runs for the first column, 5 for the others. The index was tested in a transaction, then cancelled.

### What the plans show

- **The index on the time is not used.** There is no `WHERE`, so all the trips are needed, and the index does not contain the amounts. Query 2 filters on the same column and uses it: what matters is how many rows are needed, not which column appears in the query.
- **CTE and `lag` cost almost nothing.** They work on 24 rows. The time goes into reading and adding up the trips.
- **A covering index avoids the table, but not the work.** It reads 5 times fewer pages and saves only 9% of the time: the trips to add up are still 13.3 million.
- **PostgreSQL does not choose the covering index by itself.** With `random_page_cost = 4`, the default, it looks slightly more expensive than the whole table. The time above was measured with 1.1, a value more suitable for an SSD.

### Choices

- **Later replaced by a daily view.** Query 6 needs the trips of each day, so one view, `daily_totals`, now serves both: see [query 6](#query-6-trips-per-day-and-moving-average). This query adds up its days and takes 0.65 ms.
- **A materialized view.** The first version, `monthly_revenue`, stored the result of the first CTE, so the trips are added up once and not at every read. It is worth it because the data is read more often than it changes: one load a month.
- **Its price: it does not update by itself.** Without a `REFRESH`, a new month would be missing without any error. `elt/3-transform.sql` now does it at the end of every load, and it takes about 3 seconds.
- **The `REFRESH` is inside the transaction of the load.** Trips and revenue change together, or nothing changes.

## Query 6: trips per day and moving average

File: `queries/06-trips-moving-average.sql`

The trips of each day, and their average over the last 7 days. Single days go from 5,220 to 27,347 trips. Any 7 days in a row contain each day of the week once, so its effect disappears and the trend is visible.

### Writing the query

- **`count(*)`, not `count(trip_id)`.** `count(trip_id)` skips the `NULL`s. Today the result is the same, but the trips created by our API will have no `trip_id`.
- **The average goes in the last `SELECT`, not in the CTE that creates `trips`.** The first version had it there and failed with `function avg(trips) does not exist`. The message is strange because `trips` is also the name of the table: without a column `trips`, PostgreSQL tries to average whole rows.
- **`6 PRECEDING`, not `7`.** The current row is counted too: `7 PRECEDING` makes 8 rows, and one day of the week is counted twice. There is no error, only a wrong average.
- **A check must be able to fail.** On January 7, 2024 both versions give 11,517.29, because only 6 days come before it. The difference starts on January 8: 11,784.63 with `7`, 12,109.43 with `6`.
- **The first 6 averages are not complete.** On January 1 it is the average of one day. PostgreSQL uses the rows it finds, without warning.

### How the frame works

```sql
avg(trips) OVER (ORDER BY day ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)
```

The frame is the group of rows used for each result. It moves forward one row at a time, which is why the average is called moving. It counts rows, not days: a missing day would stretch it to 8 days. Here all 731 are present.

### Before and after

| | Reading `trips` | `daily_totals` |
|---|---|---|
| Scan | `Parallel Index Only Scan` | `Seq Scan` on the view |
| Rows read | 13,306,188 | 731 |
| Pages read | 11,637 | 8 |
| Time | 2,464 ms | 1.02 ms |

Median of 3 runs for the first column, 5 for the second.

### What the plan shows

The plan before the view, from the innermost node to the outermost. Each time includes the nodes below:

| Node | What it does | Rows out | Ends at |
|---|---|---|---|
| `Parallel Index Only Scan` | 3 processes read the times from the index | 13,306,188 | 1,347 ms |
| `Partial HashAggregate` | Each one counts its own trips per day | about 727 each | 2,334 ms |
| `Sort` | Each one sorts its days | about 727 each | 2,334 ms |
| `Finalize GroupAggregate` | Joins the 3 partial counts | 731 | 2,366 ms |
| `WindowAgg` | Calculates the moving average | 731 | 2,382 ms |

- **Where the 13 million are:** `rows=4435396.00 loops=3` is an average per process, so 4,435,396 × 3 = 13,306,188. The other `rows`, next to `cost`, is only the estimate.
- **The moving average is not the problem.** Reading and counting take almost all the time, the rest less than 50 ms.
- **Here the index on the time is enough.** Counting needs no amounts, so PostgreSQL never opens the table. Query 5 also needs `trip_total`, which is not in the index.

### Choices

- **One daily view instead of two.** `daily_totals` has the trips and the revenue of each day. The months can be calculated from the days, not the other way round. There is one `REFRESH` to remember, and the trips are read once.
- **The price is small.** Query 5 goes from 0.19 to 0.65 ms, because it adds up 731 days instead of reading 24 months. The view takes 80 kB, and the `REFRESH` about 3 seconds, as before.
- **It stores sums and counts, not averages.** Sums can be added up again by month. The average of the daily averages would be wrong, because days with few trips would weigh as much as the others.

## Query 7: top 3 taxis of each company

File: `queries/07-top-taxis-by-company.sql`

The 3 taxis with the highest revenue in each of the 46 companies: 111 rows, because some companies have fewer than 3 taxis.

### Writing the query

It has three steps: the revenue of each taxi in each company, the ranking, the first 3 with the company name.

- **`ORDER BY ... LIMIT 3` is not enough.** It gives 3 taxis in total, not 3 per company.
- **`GROUP BY company_id, taxi_id`, both.** 1,031 taxis out of 3,676 worked for more than one company, up to 6. Each one has a row per company: taxi 1179 has $183,608.26 with company 21 and $338,971.39 with company 34.
- **`WHERE position <= 3` needs another CTE.** PostgreSQL runs `WHERE` before the window functions, so `position` does not exist yet:

```text
FROM -> WHERE -> GROUP BY -> window functions (OVER) -> ORDER BY -> LIMIT
```

- **The trips without a taxi are removed first, not at the end.** They are 11, in 3 companies. In company 26 they took position 1, and its only real taxi was at 2. A filter after the ranking would leave a company that starts from position 2.

### How `row_number` works

```sql
row_number() OVER (PARTITION BY company_id ORDER BY revenue DESC)
```

`PARTITION BY` splits the rows into groups, `ORDER BY` sorts each group, `row_number()` numbers them from 1. Companies 1 and 2 only, with and without `PARTITION BY`:

| company_id | taxi_id | revenue | without | with |
|---|---|---|---|---|
| 1 | 1685 | 302,233.97 | 1 | 1 |
| 1 | 1563 | 284,119.11 | 2 | 2 |
| 1 | 25446 | 280,333.33 | 3 | 3 |
| 2 | 922 | 40,139.73 | 285 | 1 |
| 2 | 427 | 36,244.06 | 288 | 2 |

With equal values, the three ranking functions are different:

| name | points | `row_number` | `rank` | `dense_rank` |
|---|---|---|---|---|
| Ada | 90 | 1 | 1 | 1 |
| Bob | 80 | 2 | 2 | 2 |
| Cid | 80 | 3 | 2 | 2 |
| Dan | 70 | 4 | 4 | 3 |

`row_number` gives always different numbers, and between Bob and Cid the choice is random. Here there are no ties in the first positions, so all three give the same result.

### What the plan shows

- **The ranking costs almost nothing.** It works on about 5,200 rows. The time goes into reading and adding up 13.3 million trips, as in query 5.
- **`Run Condition: (row_number() OVER w1 <= 3)`.** PostgreSQL understands the filter and stops numbering a company after the third taxi.

### Choices

- **No view and no index.** It takes 3,962 ms (median of 3 runs), which is fine for a report read now and then. Another view would make every load longer.

## Query 8: wait between two trips

File: `queries/08-wait-between-trips.sql`

How long a taxi waits, on average, between the end of a trip and the start of the next one, on June 12, 2025: 48 minutes and 30 seconds, over 23,253 waits.

### Writing the query

It has two steps: next to each trip, the end of the previous trip of the same taxi; then the difference and its average.

- **`PARTITION BY taxi_id` gives each taxi its own line.** Without it, the first trip of a taxi takes the end of the last trip of another one, without any error:

| taxi_id | Start | Previous end, without `PARTITION BY` | With it |
|---|---|---|---|
| 1179 | 15:30 | 15:30 | 15:30 |
| 1180 | 00:15 | 16:15 | `NULL` |
| 1180 | 00:45 | 00:30 | 00:30 |

- **`PARTITION BY` decides who is compared with whom, `ORDER BY` decides the order.**
- **`id` in the `ORDER BY`.** 1,264 trips start at the same time as the previous one of the same taxi, because times are rounded to 15 minutes.
- **Two timestamps can be subtracted.** The result is an `INTERVAL`, and `avg` works on it too.

### The negative waits

743 waits are negative: the trip starts before the end of the previous one. 596 of them are between trips with the same start time, and 456 are of exactly 15 minutes, so rounding explains a large part. Others look like errors: one is -3 days. Three ways to treat them:

| | Waits | Average |
|---|---|---|
| Keep them | 23,996 | 46 min 3 s |
| Count them as 0 | 23,996 | 47 min 0 s |
| Discard them | 23,253 | 48 min 30 s |

**Choice: discard them.** 0 means "it left again immediately", but the real wait is unknown. For the small ones 0 would also be reasonable, for -3 days it would not. The three results are close, so the choice does not change the conclusion.

`WHERE trip_start_timestamp >= previous_end` also removes the first trip of each taxi: a comparison with `NULL` is never true.

**A trap of counting them as 0:** `greatest(wait, interval '0')` ignores `NULL`, so the first trip of each taxi would also become a wait of 0, and the average would fall to 42 min 32 s.

### Limits of the result

- **The average is not the typical wait.** The median is 15 minutes: a few very long breaks, up to 21 hours and 45 minutes, raise the average. The data does not say if the taxi was waiting or the driver was resting.
- **Only one day.** The wait before the first trip of the day is not counted.

### What the plan shows

- **59 ms, median of 5 runs, without a new index.** The index of query 2 finds the 26,516 trips of the day in 643 pages.
- **`Sort` by taxi, time and id** prepares the lines for `lag`. It is fast because the day is filtered first.

## Query 9: most frequent routes

File: `queries/09-most-frequent-routes.sql`

The 10 most frequent routes from one area to another, with their share of all the known routes and their average total.

- **First the groups, then the names.** The CTE goes from 12 million trips to one row per route. The names of the areas are joined after, on a few rows.
- **`areas` is joined twice**, once for the pickup and once for the dropoff, as in query 4.
- **The trips with a missing area are removed.** They are 1,318,863, 9.9%: their route is unknown.
- **`sum(r.trips) OVER ()` is the total of all the rows.** With empty parentheses the window is the whole result, so each row can be divided by the total without a second query. `LIMIT` runs after the window functions, so the total includes all the routes, not only these 10.

What the data shows: the first route is inside the Near North Side, 8.1% of the trips. The routes from O'Hare to the center are fewer, but cost about 60 dollars instead of 10-12.

It takes 3,471 ms (median of 3 runs) and stays as it is: almost all the trips are needed, so an index does not help, and it is an occasional report.

## Query 10: idle taxis

File: `queries/10-idle-taxis.sql`

The taxis without trips in December 2025, the last month loaded, with the date of their last trip: 966 out of 3,676, 26%. For 412 of them the last trip was in 2024.

- **It starts from `taxis`, not from `trips`.** What is missing cannot be found in the table where it is missing: a taxi without any trip would never appear in `trips`.
- **`max(trip_start_timestamp)` for each taxi** is a correlated subquery: it uses `t.id` from the outer query, so it runs again for each taxi.
- **`DATE - DATE` gives a number of days.**

### Three ways to write it

| | `GROUP BY` on all the trips | One search per taxi | The same, with `MATERIALIZED` |
|---|---|---|---|
| Scan | `Parallel Seq Scan` | `Index Only Scan Backward` | `Index Only Scan Backward` |
| Searches in the index | - | about 8,300 | 3,676 |
| Time | 2,401 ms | 87 ms | 45 ms |

Median of 3 runs for the first column, 5 for the others. The result is the same.

- **The index of query 1 stores the trips of each taxi in order of time.** The last one is at the end of its group, so PostgreSQL reads one entry per taxi instead of 13.3 million trips.
- **Many small searches can be faster than one big read.** Here the groups are few and large: 3,676 taxis, thousands of trips each.
- **`MATERIALIZED` stops PostgreSQL from copying the CTE.** By default it is merged into the outer query, and the subquery was repeated everywhere `last_trip` appears. With `MATERIALIZED` the result is calculated once and kept in memory. It has nothing to do with a materialized view, which stays on disk.
- **No new index was needed.** Sometimes the improvement is in how the query is written.

## Which indexes to keep

| Index | Size | Used by |
|---|---|---|
| `trips_trip_id_key` | 1,132 MB | The load: it prevents duplicates |
| `trips_taxi_id_start_idx` | 515 MB | Queries 1 and 10 |
| `trips_pkey` | 285 MB | No query yet: it is the primary key |
| `trips_start_idx` | 90 MB | Queries 2, 3 and 8 |
| `trips_expensive_idx` | 48 kB | Query 4 |

**All of them stay.** `trips_start_idx` was checked again with the [partitions by month](stage-1-partitioning.md), and it is still needed. `idx_scan` alone is not enough to decide: it was 0 for `trips_expensive_idx`, only because query 4 had not run since the counters started.

## Questions

Try to answer out loud, without looking at the notes. The answers are hidden below.

1. Does creating an index in production block the database?
2. Are 515 MB too many for one index?
3. Would the index on the time help to add up the revenue of all of 2025?
4. The index of query 1 also helps query 2. Why keep the one on the time?
5. Can an index with `idx_scan` at 0 always be deleted?
6. What is the difference between a view and a materialized view?
7. Why is the `REFRESH` inside the transaction of the load?
8. When is an index the right choice, and when a materialized view?

<details>
<summary>Answers</summary>

**1. Does creating an index in production block the database?**

`CREATE INDEX` blocks the writes on that table until it ends, not the reads, and not the other tables. `CREATE INDEX CONCURRENTLY` lets the writes continue. Its price: it is slower, it cannot run inside a transaction, and if it fails it leaves an `INVALID` index to delete. `DROP INDEX` is quick but blocks the reads too, so it also has a `CONCURRENTLY` version.

**2. Are 515 MB too many for one index?**

It depends on how often the query runs. For a monthly report, 833 ms are fine and the index is not worth it. For a screen that opens all the time, such as "my last trips", it is. Disk space is the smaller cost: every `INSERT` must also update the index, and the pages in use take space in the cache. The indexes on `trips` now take 2,022 MB, almost as much as the table (2,065 MB).

**3. Would the index on the time help to add up the revenue of all of 2025?**

No. That is 6,825,838 trips, 51% of the table, and the index does not contain the amounts, so the trips must be read from the table anyway. PostgreSQL chooses the `Parallel Seq Scan`: 1,694 ms, against 1,926 ms when it is forced to use the index, even though the index halves the pages (141,195 instead of 264,233). A sequential scan is a problem only when it reads everything to keep a few rows.

**4. The index of query 1 also helps query 2. Why keep the one on the time?**

It reads 713 pages instead of 15,524, and takes about half the time. It costs 90 MB and one more index to update at every `INSERT`. It is useful, not essential, so the final decision comes after the 10 queries, looking at `idx_scan` in `pg_stat_user_indexes`. The index of query 1 is essential: without it, that query goes back to hundreds of milliseconds.

**5. Can an index with `idx_scan` at 0 always be deleted?**

No. The one on `trip_id` prevents duplicates, even if no query uses it to search.

**6. What is the difference between a view and a materialized view?**

A view stores only the query, and runs it again at every read: always up to date, but not faster. A materialized view stores the result: fast, but it stays the same until the next `REFRESH`.

**7. Why is the `REFRESH` inside the transaction of the load?**

If it fails, the new trips are cancelled too, and everything goes back to how it was. Outside, the trips would already be saved, and the monthly revenue would stay old.

**8. When is an index the right choice, and when a materialized view?**

An index is for finding a few rows among many, such as the last trips of a taxi. A materialized view is for summarizing many rows into a small result, when the data changes rarely. For the trips in progress right now it would be wrong: the data changes all the time, so it would always be old or always refreshing. There, a partial index on the trips still open fits better.

</details>

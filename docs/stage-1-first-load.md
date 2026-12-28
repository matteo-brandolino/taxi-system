# Stage 1: first load

Branch: `stage-1/first-load`

This branch loads one real month, January 2025, into a raw table. The goal is to see what the data looks like before designing the final schema.

| File | Purpose |
|---|---|
| `download_trips.py` | Downloads one month of trips into `data/`, as 4 CSV files |
| `schema.sql` | Creates `trips_raw`: the 15 CSV columns, in the same order, with no constraints |

## Commands

Run them from the root of the repository, in this order. They use the user and database from `.env.example` (`taxi`): change them if your `.env` is different.

### 1. Download the month

```bash
uv run download_trips.py 2025-01
```

### 2. Start the database

```bash
docker compose up -d --wait
```

### 3. Create the table

```bash
docker compose exec -T postgres psql -U taxi -d taxi < schema.sql
```

Expected: `CREATE TABLE`

### 4. Try with 1,000 trips

```bash
head -n 1001 data/2025-01-a.csv | docker compose exec -T postgres \
  psql -U taxi -d taxi -c "\copy trips_raw from stdin csv header"
```

Expected: `COPY 1000`. The file is cut at 1,001 lines because the first one is the header.

### 5. Empty the table

```bash
docker compose exec -T postgres psql -U taxi -d taxi -c "TRUNCATE trips_raw;"
```

Expected: `TRUNCATE TABLE`. Without this step, the first 1,000 trips would be loaded twice.

### 6. Load the whole month

```bash
for f in data/2025-01-*.csv; do
  cat "$f" | docker compose exec -T postgres \
    psql -U taxi -d taxi -c "\copy trips_raw from stdin csv header"
done
```

Expected:

```text
COPY 98375
COPY 114204
COPY 111590
COPY 100758
```

### 7. Check the result

```bash
docker compose exec -T postgres psql -U taxi -d taxi \
  -c "SELECT count(*), count(DISTINCT trip_id) FROM trips_raw;"
```

Both numbers must be **424,927**: every trip is there, and none is loaded twice.

## What the data looks like

| Column | Trips without a value |
|---|---|
| `dropoff_community_area` | 42,341 (10%) |
| `pickup_community_area` | 14,572 (3.4%) |
| `fare`, `tips`, `tolls`, `extras`, `trip_total` | 814 each |
| `trip_seconds` | 75 |
| `trip_miles` | 9 |
| `trip_end_timestamp` | 5 |

The other five columns have no missing values in this month.

## What we learned

### Types

- **Values decide the type, not the column name.** `trip_id` and `taxi_id` sound like numbers, but they contain letters, so they are `TEXT`. Area codes are whole numbers, and as `TEXT` 10 would sort before 8, so they are `INT`.
- **Money needs an exact type.** Amounts are `DECIMAL`. Miles are already an approximate measure, so `FLOAT` is fine.

### Raw table

- **A raw table accepts the data as it is.** With `NOT NULL`, one missing value is enough to make `\copy` reject the whole file. The rules belong in the final schema, once we know the data.
- **Nothing prevents loading a file twice.** Without a `PRIMARY KEY` or `UNIQUE` constraint, PostgreSQL accepts duplicates without any error.

### Loading

- **`\copy` matches columns by position, not by name.** Extra columns such as `id` or `created_at` would shift every value, unless the command lists the columns.
- **Each file needs its own `\copy`.** `header` skips only the first line of the input. If the files were joined, the second header would be read as a trip and fail on the timestamp column.
- **The container cannot see the files on the host.** `<` and `|` send their content to `psql` through standard input, and `-T` turns off the interactive terminal.

### Reading the data

- **`count(*)` counts rows, `count(column)` skips `NULL`.** The difference is the number of missing values.
- **The first rows are not a fair sample.** 15% of the first 1,000 trips have no dropoff area, against 10% of the whole month.

## First queries

Three queries on the raw table, which has no indexes. These numbers are the "before" for the next steps.

### 1. Trips and average total by payment type

```sql
SELECT count(*), payment_type, AVG(trip_total) AS average
FROM trips_raw
GROUP BY payment_type
ORDER BY count DESC;
```

| Payment type | Trips | Average total ($) |
|---|---|---|
| Credit Card | 140,437 | 36.77 |
| Cash | 119,613 | 19.97 |
| Mobile | 77,498 | 19.28 |
| Prcard | 64,859 | 24.57 |
| Unknown | 20,921 | 24.95 |
| No Charge | 1,327 | 15.57 |
| Dispute | 272 | 23.93 |

`count(*)` includes trips without a total, while `AVG` skips them. Of the 814 trips without a total, 766 were paid in cash.

### 2. Trips per day

```sql
SELECT count(*), trip_start_timestamp::date AS date
FROM trips_raw
GROUP BY trip_start_timestamp::date
ORDER BY date ASC;
```

31 rows, one per day. Weekends have about 9,000-10,000 trips, most weekdays 14,000-18,000. Two weekdays are lower, and both are holidays: January 1 and January 20 (Martin Luther King Day).

### 3. One trip by `trip_id`

```sql
SELECT *
FROM trips_raw
WHERE trip_id = 'fe38dee0da4bc46177fcb83838c07b06c9442db5';
```

### Execution plans

Measured with `EXPLAIN ANALYZE`. The time is the median of 5 runs in a row, with the table already in memory.

| Query | Scan | Rows needed | Pages read | Time |
|---|---|---|---|---|
| By payment type | `Parallel Seq Scan` | all | 15,752 | 111 ms |
| Per day | `Parallel Seq Scan` | all | 15,752 | 89 ms |
| One trip | `Parallel Seq Scan` | 1 | 15,752 | 37 ms |

15,752 pages of 8 kB are about 123 MB: the whole table, every time.

### What the plans show

- **A sequential scan is not always a problem.** The first two queries need every trip, so an index on `trip_id` would not help them.
- **The third query reads everything to find one row.** It discards 424,926 trips. This is the case where an index helps.
- **PostgreSQL does not stop at the first match.** No constraint says that `trip_id` is unique, so there could be other matches.
- **Estimates can be wrong.** For the second query the planner expected 2,797 groups and found 31: it has statistics on the timestamp, not on its date.
- **One measurement is not enough.** The first runs took 231, 209 and 100 ms, about 2-3 times the medians.

# TaxiHub

A taxi booking system built step by step on real data: the [Chicago taxi trips](https://data.cityofchicago.org/d/ajtu-isnz).

## Stage 1: PostgreSQL with Docker

Branch: `stage-1/docker-postgres`

This branch sets up the local database that every later step builds on. It has no tables yet: the schema and the data loading come in the next branches.

| File | Purpose |
|---|---|
| `docker-compose.yml` | Runs PostgreSQL 18.7 with a persistent volume and a health check |
| `.env.example` | Template for the local settings |
| `.env` | Your real settings, ignored by git |

### Run it

```bash
cp .env.example .env    # then set your own password
docker compose up -d --wait
docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

If port 5432 is already in use, change `POSTGRES_PORT` in `.env`.

### Check that data survives

1. Create a table and insert a row.
2. Run `docker compose down`, then `docker compose up -d --wait`.
3. The row must still be there.

`docker compose down -v` also deletes the volume, and all the data with it.

### Choices

- **Pinned version (`18.7`, not `latest`)**: everyone runs the same database, and measurements stay comparable. A new major version cannot open the old data files directly.
- **Volume on `/var/lib/postgresql`**: this is the path for the image from version 18 on. Up to version 17 it was `/var/lib/postgresql/data`.
- **Port bound to `127.0.0.1`**: the database is not reachable from the network.
- **Required variables**: Compose stops with an error if a setting is missing from `.env`.

### Good to know

- **Shared memory**: Docker gives a container 64 MB of `/dev/shm` by default. With millions of trips, parallel queries may fail with `could not resize shared memory segment`. If that happens, add `shm_size: 256mb` to the `postgres` service and recreate the container.
- **Credentials**: user, password and database name are read only on the first start, when the volume is empty. Changing them in `.env` later does not change the existing database.

## Stage 1: first load

Branch: `stage-1/first-load`

This branch loads one real month, January 2025, into a raw table. The goal is to see what the data looks like before designing the final schema.

| File | Purpose |
|---|---|
| `download_trips.sh` | Downloads one month of trips into `data/`, as 4 CSV files |
| `schema.sql` | Creates `trips_raw`: the 15 CSV columns, in the same order, with no constraints |

### Load the data

The commands use the user and database from `.env.example` (`taxi`). Change them if your `.env` is different.

```bash
# 1. Download the month and start the database
bash download_trips.sh 2025-01
docker compose up -d --wait

# 2. Create the table
docker compose exec -T postgres psql -U taxi -d taxi < schema.sql

# 3. Try with 1,000 trips first (1,001 lines, because of the header)
head -n 1001 data/2025-01-a.csv | docker compose exec -T postgres \
  psql -U taxi -d taxi -c "\copy trips_raw from stdin csv header"

# 4. Empty the table, then load the whole month
docker compose exec -T postgres psql -U taxi -d taxi -c "TRUNCATE trips_raw;"

for f in data/2025-01-*.csv; do
  cat "$f" | docker compose exec -T postgres \
    psql -U taxi -d taxi -c "\copy trips_raw from stdin csv header"
done
```

### Check the result

```sql
SELECT count(*), count(DISTINCT trip_id) FROM trips_raw;
```

Both numbers must be **424,927**: every trip is there, and none is loaded twice.

### What the data looks like

| Column | Trips without a value |
|---|---|
| `dropoff_community_area` | 42,341 (10%) |
| `pickup_community_area` | 14,572 (3.4%) |
| `fare`, `tips`, `tolls`, `extras`, `trip_total` | 814 each |
| `trip_seconds` | 75 |
| `trip_miles` | 9 |
| `trip_end_timestamp` | 5 |

The other five columns have no missing values in this month.

### What we learned

- **Values decide the type, not the column name.** `trip_id` and `taxi_id` sound like numbers, but they contain letters, so they are `TEXT`. Area codes are whole numbers, and as `TEXT` 10 would sort before 8, so they are `INT`.
- **Money needs an exact type.** Amounts are `DECIMAL`. Miles are already an approximate measure, so `FLOAT` is fine.
- **A raw table accepts the data as it is.** With `NOT NULL`, one missing value is enough to make `\copy` reject the whole file. The rules belong in the final schema, once we know the data.
- **`\copy` matches columns by position, not by name.** Extra columns such as `id` or `created_at` would shift every value, unless the command lists the columns.
- **Nothing prevents loading a file twice.** Without a `PRIMARY KEY` or `UNIQUE` constraint, PostgreSQL accepts duplicates without any error. This is why the table is emptied before a full load.
- **Each file needs its own `\copy`.** `header` skips only the first line of the input. If the files were joined, the second header would be read as a trip and fail on the timestamp column.
- **`count(*)` counts rows, `count(column)` skips `NULL`.** The difference is the number of missing values.
- **The first rows are not a fair sample.** 15% of the first 1,000 trips have no dropoff area, against 10% of the whole month.
- **The container cannot see the files on the host.** `<` and `|` send their content to `psql` through standard input, and `-T` turns off the interactive terminal.

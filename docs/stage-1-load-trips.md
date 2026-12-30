# Stage 1: load trips with Python

Branch: `stage-1/load-trips`

This branch replaces the manual `\copy` of the [first load](stage-1-first-load.md) with a Python script. It loads 2024 and 2025, 13,306,188 trips, and compares `INSERT` row by row with `COPY`.

One command downloads and loads a month. On a sample, `COPY` is about 75 times faster than the best `INSERT` version.

| File | Purpose |
|---|---|
| `elt/1-extract.py` | **E**xtract: downloads one month into `data/`, as a CSV file |
| `elt/2-load.py` | **L**oad: copies the file into `trips_raw`, unchanged |
| `elt/3-transform.sql` | **T**ransform: turns `trips_raw` into the final tables |
| `elt/run.py` | Runs the three steps in order, for one month |
| `reference/areas.csv` | The 77 area names, loaded once with the [final schema](stage-1-schema.md#2-load-the-area-names) |
| `pyproject.toml`, `uv.lock` | Python version and dependencies, with the exact versions locked |
| `.env.example` | Now also contains `POSTGRES_HOST` |

## Commands

Run them from the root of the repository. They need [uv](https://docs.astral.sh/uv/), and assume that the tables and the areas of the [final schema](stage-1-schema.md) already exist.

### 1. Update your settings

If your `.env` was created before this branch, add this line:

```text
POSTGRES_HOST=localhost
```

### 2. Start the database

```bash
docker compose up -d --wait
```

### 3. Load a month

```bash
uv run --env-file .env elt/run.py 2025-01
```

Expected on an empty `trips` table: `424927 trips in the file, 424927 new`. If the month is already loaded: `0 new`.

It downloads the file only if it is missing. On the first run, `uv` also creates the virtual environment and installs the dependencies.

`--env-file .env` goes before the file name: anything after `elt/run.py` is passed to the script as an argument.

To load all the other months, stopping at the first error:

```bash
for month in 2025-{02..12} 2024-{01..12}; do
  uv run --env-file .env elt/run.py "$month" || break
done
```

If it stops, the months already loaded stay in the database, and the same command can be run again.

### 4. Only download a month

Useful to look at the data before loading it. It does not need the database:

```bash
uv run elt/1-extract.py 2025-01
```

## How a month is loaded

```text
Chicago  --1-extract-->  CSV file  --2-load-->  trips_raw  --3-transform-->  trips
```

This order is called ELT: extract, load, transform. The data enters the database as it is, and SQL transforms it there. In ETL the transformation comes before the load, outside the database.

`elt/run.py` coordinates the steps:

1. **Extract:** download the file of the month, if it is not in `data/` yet.
2. **Load:** empty `trips_raw`, then `COPY` the file into it.
3. **Transform:** run `elt/3-transform.sql`, which turns names into ids, corrects wrong end times and skips duplicates. At the end it refreshes `daily_totals`, added in [slow queries](stage-1-slow-queries.md#query-6-trips-per-day-and-moving-average).
4. Commit, and print how many trips are new.

- **Why `trips_raw` is still needed.** The CSV contains names, `trips` contains ids, and `COPY` cannot transform the data. A table used as an intermediate stop is called a staging table.
- **`trips_raw` holds one month at a time.** Otherwise `elt/3-transform.sql` would read all the previous months again at every load. The original data stays in the CSV files.
- **Load and transform share one transaction.** If either fails, everything goes back to how it was, `trips_raw` included.
- **`HEADER MATCH`.** `COPY` matches columns by position, so it first checks that the names in the file are the ones of the table.
- **Extract stays outside the transaction.** The database does not wait for the network, and a month can be loaded again without downloading it again.

### Checks

| Check | Result |
|---|---|
| January into an empty database | 424,927 new trips, $11,173,668.31 |
| February into an empty database | 449,874 new trips, $11,790,275.48 |
| January a second time | 0 new trips |
| A month that is not in `data/` | Calls the extract step first |
| A trip with a negative fare | The load fails, and no table changes |
| January downloaded with the Python script | Same rows as the files from the first load |
| A download that reaches the limit of the site | Stops, and does not create the CSV file |

### Why one file per month

The first version split each month into 4 parts, downloaded at the same time, because it was expected to be faster. The measurements did not confirm it:

| Period | Download | Trips | Time | Trips per second |
|---|---|---|---|---|
| March 3-6, 2025 | single | 81,406 | 21.5 s | 3,784 |
| March 10-13, 2025 | 4 parts | 77,642 | 35.8 s | 2,171 |
| March 17-20, 2025 | 4 parts | 91,220 | 26.9 s | 3,395 |
| March 24-27, 2025 | single | 70,417 | 14.1 s | 4,983 |
| April 2025 | 4 parts | 577,814 | 125.3 s | 4,610 |
| May 2025 | single | 651,900 | 71.5 s | 9,115 |

The speed of the site changes a lot: January and February, in 4 parts, had taken 42 and 50 seconds. These few runs do not prove that a single download is always faster, but nothing shows that splitting helps, and one file is simpler to follow: no parts, no parallel downloads, no check that all the parts are there.

**Price:** if the network fails, the whole month is downloaded again, not a quarter of it.

## The full load

24 months, from January 2024 to December 2025:

| Check | Result |
|---|---|
| Trips | 13,306,188 |
| Each month compared with its CSV file | Same number of trips, for all 24 months |
| Sum of `trip_total` | $368,559,995.65 |
| Negative amounts | 0 |
| Trips without a total | 29,471 (0.2%) |
| Trips without an end | 271 |
| Trips without a taxi | 11 |
| Companies, payment types, taxis | 46, 8, 3,676 |
| Size of `trips` | 2,065 MB, plus 1,417 MB of indexes |

The open question of the [final schema](stage-1-schema.md#open-questions) about negative amounts is closed: no month was rejected by a `CHECK`.

### The load slows down as the table grows

Loading 23 months, without the downloads, took 24 minutes. The months are in the order they were loaded:

| Month | Trips already in the table | Time | Trips per second |
|---|---|---|---|
| 2025-02 | 424,927 | 29.9 s | 15,046 |
| 2025-06 | 2,667,185 | 47.7 s | 13,549 |
| 2025-12 | 6,273,239 | 60.4 s | 9,149 |
| 2024-06 | 9,381,502 | 81.0 s | 7,509 |
| 2024-12 | 12,802,157 | 84.8 s | 5,944 |

The likely cause is the index on `trip_id`:

- **Loading January again, with 0 new trips, went from 10-13 seconds to 43.5.** Nothing is inserted, so the extra time is mostly spent checking whether each trip already exists.
- **The index no longer fits in memory.** It takes 1,132 MB, and PostgreSQL keeps 128 MB of pages in its own cache (`shared_buffers`).
- **`trip_id` is random.** Consecutive trips fall in distant points of the index, so each check may need a different page. The index on `id` grows in order, and always writes at the end.
- **The two `count(*)` in `run.py` are not the cause.** On the full table each one takes 1-1.5 seconds.

This is a deduction, not a proof: the proof would be the same load without the index.

### Surprises in the data

- **Very high totals.** 1,376 trips cost more than $1,000, up to $9,999.75. Some may be typing errors. The constraints accept them, but averages and maximums must be read with care.
- **A gap in the ids.** Payment types go from 1 to 7, then `Prepaid` has id 115. PostgreSQL takes the next number before it finds out that the name already exists. `ON CONFLICT DO NOTHING` discards the row, but the number is used. Generated ids are unique, not consecutive.

## `INSERT` and `COPY` compared

The first 4,000 trips of January 2025, loaded into an empty table with the same columns as `trips_raw`, without indexes or constraints. Median of 3 runs:

| Version | Time | Per trip | Commits | Waits for a reply |
|---|---|---|---|---|
| A: `INSERT`, one commit per row | 14.09 s | 3.5 ms | 4,000 | after every row |
| B: `INSERT`, one commit at the end | 3.05 s | 0.8 ms | 1 | after every row |
| C: `COPY` | 0.04 s | 0.01 ms | 1 | only at the end |

At the same speed, 13 million trips would take about 13 hours with A, 2 hours and 45 minutes with B, and a few minutes with C. These are rough estimates, above all the last one, which starts from a very short time.

### What the numbers show

- **From A to B: 11 seconds less.** At every commit PostgreSQL waits until the change is safely on disk, in the WAL (write-ahead log). A waits 4,000 times, B once.
- **From B to C: 3 seconds less.** Both commit once. `COPY` sends the rows in a stream, without waiting for a reply after each one, and PostgreSQL runs one command instead of 4,000.
- **Almost all the time of B is overhead.** The same rows go in with `COPY` in 0.04 seconds.

### How it was measured

The script was deleted after the experiment. It is still in the history of the repository, in [PR 4](https://github.com/matteo-brandolino/taxi-system/pull/4).

- The file is read before the clock starts, so the times do not include reading the CSV.
- The table is emptied before each run, outside the measured time. The final commit is inside it.
- After each run the script counts the rows, and stops if some are missing.
- After the last `COPY`, the number of rows, the missing dropoff areas (476) and the sum of `trip_total` ($116,959.27) match the CSV.
- An earlier test with 10,000 trips gave the same time per trip for A and B, so the smaller sample is enough.

### The limit of `COPY`

`COPY` has no `ON CONFLICT`: one row that breaks a constraint makes the whole load fail. This is why the trips go first into `trips_raw`, which has no constraints, and then `elt/3-transform.sql` cleans them and skips the duplicates.

## Choices

- **`psycopg`, not an ORM.** An ORM turns rows into Python objects, which helps when an application works on a few of them at a time. Here millions of rows go from a file to a table, and an object for each one would only cost time and memory. With plain SQL, the comparison also measures the database and not the ORM.
- **Settings from the environment.** The password is never in the code, and Docker Compose and the script read the same `.env`. If a variable is missing, `os.environ["..."]` stops the script with a `KeyError` that names it.
- **`uv.lock` is committed.** Everyone installs the same versions, for the same reason the PostgreSQL image is pinned.

## Questions

Try to answer out loud, without looking at the notes. The answers are hidden below.

1. Why is one commit per row so slow?
2. With a single commit, why is `COPY` still much faster than `INSERT`?
3. Why not `COPY` directly into `trips`?
4. What is the difference between ELT and ETL?
5. The load fails halfway. What is in `trips_raw`?
6. Why is the download outside the transaction?
7. Why is the file downloaded as `.partial` and renamed at the end?
8. Why is the end of the month excluded, with `<` and not `<=`?
9. Why does the load slow down as the table grows?
10. Why does `Prepaid` have id 115 if there are only 8 payment types?

<details>
<summary>Answers</summary>

**1. Why is one commit per row so slow?**

At every commit PostgreSQL waits until the change is safely on disk. With 4,000 rows it waits 4,000 times instead of once.

**2. With a single commit, why is `COPY` still much faster than `INSERT`?**

Python sends each `INSERT` and waits for the reply. `COPY` sends all the rows in a stream, and PostgreSQL runs one command.

**3. Why not `COPY` directly into `trips`?**

The CSV has names where `trips` has ids, and `COPY` cannot transform the data. It also has no `ON CONFLICT`: one trip already loaded would stop everything.

**4. What is the difference between ELT and ETL?**

In ELT the raw data enters the database first, and is transformed there. In ETL it is transformed before, outside the database.

**5. The load fails halfway. What is in `trips_raw`?**

The previous month, as before. `TRUNCATE`, `COPY` and the transformation are in one transaction, and in PostgreSQL `TRUNCATE` can be rolled back too.

**6. Why is the download outside the transaction?**

Otherwise `trips_raw` would stay locked while the script waits for the network.

**7. Why is the file downloaded as `.partial` and renamed at the end?**

`run.py` skips the download if the CSV exists. Without the temporary name, a download cut halfway would be taken for a complete month.

**8. Why is the end of the month excluded, with `<` and not `<=`?**

A trip that starts on March 1 at 00:00 belongs to March. With `<=` it would be in both files.

**9. Why does the load slow down as the table grows?**

For each trip PostgreSQL checks the index on `trip_id`, which is random and much larger than the cache. More and more pages must be read from outside it.

**10. Why does `Prepaid` have id 115 if there are only 8 payment types?**

Rows discarded by `ON CONFLICT` still use a number. A gap does not mean that a row is missing.

</details>

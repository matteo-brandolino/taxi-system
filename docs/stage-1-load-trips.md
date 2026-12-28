# Stage 1: load trips with Python

Branch: `stage-1/load-trips` (in progress)

This branch replaces the manual `\copy` of the [first load](stage-1-first-load.md) with a Python script. The goal is to load 2024 and 2025, about 13 million trips, and to compare `INSERT` row by row with `COPY`.

So far `load_trips.py` only connects to the database and counts the rows of `trips_raw`. The comparison is done: `COPY` is about 75 times faster than the best `INSERT` version.

| File | Purpose |
|---|---|
| `load_trips.py` | Connects to PostgreSQL and prints the number of raw trips |
| `compare_loads.py` | Measures three ways of loading the same 4,000 trips |
| `pyproject.toml`, `uv.lock` | Python version and dependencies, with the exact versions locked |
| `.env.example` | Now also contains `POSTGRES_HOST` |

## Commands

Run them from the root of the repository. They need [uv](https://docs.astral.sh/uv/), and assume that January 2025 is already in `trips_raw`.

### 1. Update your settings

If your `.env` was created before this branch, add this line:

```text
POSTGRES_HOST=localhost
```

### 2. Start the database

```bash
docker compose up -d --wait
```

### 3. Run the script

```bash
uv run --env-file .env load_trips.py
```

Expected: `424927`. On the first run, `uv` also creates the virtual environment and installs the dependencies.

`--env-file .env` goes before the file name: anything after `load_trips.py` is passed to the script as an argument.

### 4. Compare `INSERT` and `COPY`

```bash
uv run --env-file .env compare_loads.py
```

It takes about 50 seconds, and needs `data/2025-01-a.csv`. It writes only to its own table, `load_test`, which can be deleted afterwards:

```bash
docker compose exec -T postgres psql -U taxi -d taxi -c "DROP TABLE load_test;"
```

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

### How it is measured

- The file is read before the clock starts, so the times do not include reading the CSV.
- The table is emptied before each run, outside the measured time. The final commit is inside it.
- After each run the script counts the rows, and stops if some are missing.
- After the last `COPY`, the number of rows, the missing dropoff areas (476) and the sum of `trip_total` ($116,959.27) match the CSV.
- An earlier test with 10,000 trips gave the same time per trip for A and B, so the smaller sample is enough.

### The limit of `COPY`

`COPY` has no `ON CONFLICT`: one row that breaks a constraint makes the whole load fail. This is why the trips go first into `trips_raw`, which has no constraints, and then `load_trips.sql` cleans them and skips the duplicates.

## Choices

- **`psycopg`, not an ORM.** An ORM turns rows into Python objects, which helps when an application works on a few of them at a time. Here millions of rows go from a file to a table, and an object for each one would only cost time and memory. With plain SQL, the comparison also measures the database and not the ORM.
- **Settings from the environment.** The password is never in the code, and Docker Compose and the script read the same `.env`. If a variable is missing, `os.environ["..."]` stops the script with a `KeyError` that names it.
- **`uv.lock` is committed.** Everyone installs the same versions, for the same reason the PostgreSQL image is pinned.

## Next steps

- [x] Load a sample of 4,000 trips with `INSERT`, with one commit per row and with a single commit.
- [x] Load the same sample with `COPY` and compare the times.
- [ ] Load one month from the command line, safely repeatable.
- [ ] Check the other months for negative amounts, which the `CHECK` constraints would reject.
- [ ] Load 2024 and 2025.

# Stage 1: load trips with Python

Branch: `stage-1/load-trips` (in progress)

This branch replaces the manual `\copy` of the [first load](stage-1-first-load.md) with a Python script. The goal is to load 2024 and 2025, about 13 million trips, and to compare `INSERT` row by row with `COPY`.

So far the script only connects to the database and counts the rows of `trips_raw`.

| File | Purpose |
|---|---|
| `load_trips.py` | Connects to PostgreSQL and prints the number of raw trips |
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

## Choices

- **`psycopg`, not an ORM.** An ORM turns rows into Python objects, which helps when an application works on a few of them at a time. Here millions of rows go from a file to a table, and an object for each one would only cost time and memory. With plain SQL, the comparison also measures the database and not the ORM.
- **Settings from the environment.** The password is never in the code, and Docker Compose and the script read the same `.env`. If a variable is missing, `os.environ["..."]` stops the script with a `KeyError` that names it.
- **`uv.lock` is committed.** Everyone installs the same versions, for the same reason the PostgreSQL image is pinned.

## Next steps

- [ ] Load a sample of 10,000 trips with `INSERT`, with one commit per row and with a single commit.
- [ ] Load the same sample with `COPY` and compare the times.
- [ ] Load one month from the command line, safely repeatable.
- [ ] Check the other months for negative amounts, which the `CHECK` constraints would reject.
- [ ] Load 2024 and 2025.

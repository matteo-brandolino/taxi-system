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

One real month of trips in a raw table: [commands and notes](docs/stage-1-first-load.md).

## Stage 1: final schema

Five tables with keys and constraints, filled from the raw table: [choices, commands and measurements](docs/stage-1-schema.md).

## Stage 1: load trips with Python

13.3 million trips, two full years, loaded with an extract, load and transform process: [commands, choices and measurements](docs/stage-1-load-trips.md).

## Stage 1: slow queries

10 analysis queries on the full table, 6 of them made faster, measured before and after each change: [plans, choices and measurements](docs/stage-1-slow-queries.md).

## Stage 1: partitions by month

The same queries on a copy of the table divided by month, and why the original stays as it is: [measurements and choice](docs/stage-1-partitioning.md).

## Stage 1: break it

Deadlock, lost update, useless indexes and a bloated table, caused on purpose and then solved: [steps, measurements and solutions](docs/stage-1-break-it.md).

## Stage 2: API skeleton

FastAPI, a connection pool and `GET /health`, which answers `503` when PostgreSQL is down and recovers on its own: [commands, choices and measurements](docs/stage-2-api-skeleton.md).

"""Loads one month of trips: CSV files -> trips_raw -> trips.

Usage: uv run --env-file .env load_trips.py 2025-01
"""

import os
import sys
import time
from pathlib import Path

import psycopg

FILES_PER_MONTH = 4  # download_trips.py splits each month into parts a, b, c, d
CHUNK_SIZE = 1024 * 1024  # 1 MB

# HEADER MATCH stops the load if the CSV columns are not the ones of the table
COPY = "COPY trips_raw FROM STDIN WITH (FORMAT csv, HEADER MATCH)"


def find_files(month):
    files = sorted(Path("data").glob(f"{month}-?.csv"))
    if len(files) != FILES_PER_MONTH:
        sys.exit(
            f"Expected {FILES_PER_MONTH} files for {month}, found {len(files)}. "
            f"Run: uv run download_trips.py {month}"
        )
    return files


def copy_file(cur, path):
    with path.open("rb") as f, cur.copy(COPY) as copy:
        while chunk := f.read(CHUNK_SIZE):
            copy.write(chunk)


def count_rows(cur, table):
    return cur.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def load_month(conn, files):
    with conn.cursor() as cur:
        trips_before = count_rows(cur, "trips")

        cur.execute("TRUNCATE trips_raw")
        for path in files:
            copy_file(cur, path)
        raw_trips = count_rows(cur, "trips_raw")

        cur.execute(Path("load_trips.sql").read_text())
        new_trips = count_rows(cur, "trips") - trips_before

    return raw_trips, new_trips


def main():
    if len(sys.argv) != 2:
        sys.exit("Usage: uv run --env-file .env load_trips.py 2025-01")
    month = sys.argv[1]
    files = find_files(month)

    start = time.perf_counter()
    # One transaction: commit at the end of the block, rollback if anything fails
    with psycopg.connect(
        host=os.environ["POSTGRES_HOST"],
        port=os.environ["POSTGRES_PORT"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        dbname=os.environ["POSTGRES_DB"],
    ) as conn:
        raw_trips, new_trips = load_month(conn, files)
    seconds = time.perf_counter() - start

    print(f"{month}: {raw_trips} trips in the files, {new_trips} new, {seconds:.1f} s")


if __name__ == "__main__":
    main()

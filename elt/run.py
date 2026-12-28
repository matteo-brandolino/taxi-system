"""Runs the whole process for one month: extract, load, transform.

Usage: uv run --env-file .env elt/run.py 2025-01
"""

import os
import time
from importlib import import_module
from pathlib import Path

import psycopg

# A normal import does not accept names that start with a number
extract = import_module("1-extract")
load = import_module("2-load")

TRANSFORM = Path(__file__).with_name("3-transform.sql")


def count_rows(cur, table):
    return cur.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def main():
    month = extract.read_month("uv run --env-file .env elt/run.py 2025-01")
    path = extract.month_file(month)

    # 1. Extract: Chicago -> CSV file. Before connecting, and only if needed
    if not path.exists():
        extract.extract_month(month)

    start = time.perf_counter()
    # One transaction: commit at the end of the block, rollback if anything fails
    with psycopg.connect(
        host=os.environ["POSTGRES_HOST"],
        port=os.environ["POSTGRES_PORT"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        dbname=os.environ["POSTGRES_DB"],
    ) as conn, conn.cursor() as cur:
        trips_before = count_rows(cur, "trips")

        # 2. Load: CSV file -> trips_raw
        load.load_file(cur, path)
        raw_trips = count_rows(cur, "trips_raw")

        # 3. Transform: trips_raw -> trips
        cur.execute(TRANSFORM.read_text())
        new_trips = count_rows(cur, "trips") - trips_before
    seconds = time.perf_counter() - start

    print(f"{month}: {raw_trips} trips in the file, {new_trips} new, {seconds:.1f} s")


if __name__ == "__main__":
    main()

"""Runs the whole process for one month: extract, load, transform.

Usage: uv run --env-file .env elt/run.py 2025-01
"""

import os
import time
from pathlib import Path

import psycopg

from extract import extract_month, month_files, read_month
from load import load_files

TRANSFORM = Path(__file__).with_name("transform.sql")


def count_rows(cur, table):
    return cur.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def main():
    month = read_month("uv run --env-file .env elt/run.py 2025-01")
    files = month_files(month)

    # 1. Extract: Chicago -> CSV files. Before connecting, and only if needed
    if not all(path.exists() for path in files):
        extract_month(month)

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

        # 2. Load: CSV files -> trips_raw
        load_files(cur, files)
        raw_trips = count_rows(cur, "trips_raw")

        # 3. Transform: trips_raw -> trips
        cur.execute(TRANSFORM.read_text())
        new_trips = count_rows(cur, "trips") - trips_before
    seconds = time.perf_counter() - start

    print(f"{month}: {raw_trips} trips in the files, {new_trips} new, {seconds:.1f} s")


if __name__ == "__main__":
    main()

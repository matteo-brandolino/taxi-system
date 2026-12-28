"""Compares ways of loading the same sample of trips into a test table."""

import csv
import os
import statistics
import time
from itertools import islice

import psycopg

SAMPLE_FILE = "data/2025-01-a.csv"
SAMPLE_SIZE = 4_000
RUNS = 3

# One %s for each of the 15 CSV columns, in the same order as the table
INSERT = f"INSERT INTO load_test VALUES ({', '.join(['%s'] * 15)})"


def read_sample():
    with open(SAMPLE_FILE, newline="") as f:
        reader = csv.reader(f)
        next(reader)  # skip the header
        # An empty field is a missing value: None becomes NULL
        return [[value or None for value in row] for row in islice(reader, SAMPLE_SIZE)]


def insert_commit_each_row(conn, rows):
    with conn.cursor() as cur:
        for row in rows:
            cur.execute(INSERT, row)
            conn.commit()


def insert_commit_once(conn, rows):
    with conn.cursor() as cur:
        for row in rows:
            cur.execute(INSERT, row)
    conn.commit()


def copy_rows(conn, rows):
    with conn.cursor() as cur:
        with cur.copy("COPY load_test FROM STDIN") as copy:
            for row in rows:
                copy.write_row(row)
    conn.commit()


def measure(conn, load, rows):
    conn.execute("TRUNCATE load_test")
    conn.commit()

    start = time.perf_counter()
    load(conn, rows)
    seconds = time.perf_counter() - start

    count = conn.execute("SELECT count(*) FROM load_test").fetchone()[0]
    conn.commit()
    if count != len(rows):
        raise RuntimeError(f"expected {len(rows)} rows, found {count}")
    return seconds


def main():
    # Read the file before measuring: the times are about the database only
    rows = read_sample()
    print(f"{len(rows)} trips, {RUNS} runs each")

    with psycopg.connect(
        host=os.environ["POSTGRES_HOST"],
        port=os.environ["POSTGRES_PORT"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        dbname=os.environ["POSTGRES_DB"],
    ) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS load_test (LIKE trips_raw)")
        conn.commit()

        for name, load in [
            ("A: INSERT, one commit per row", insert_commit_each_row),
            ("B: INSERT, one commit at the end", insert_commit_once),
            ("C: COPY", copy_rows),
        ]:
            times = [measure(conn, load, rows) for _ in range(RUNS)]
            runs = ", ".join(f"{t:.2f}" for t in times)
            print(f"{name}: median {statistics.median(times):.2f} s ({runs})")


if __name__ == "__main__":
    main()

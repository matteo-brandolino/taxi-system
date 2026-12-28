"""Load: copies the CSV file of one month into trips_raw, without changing it.

Used by run.py, which also decides when to commit.
"""

CHUNK_SIZE = 1024 * 1024  # 1 MB

# HEADER MATCH stops the load if the CSV columns are not the ones of the table
COPY = "COPY trips_raw FROM STDIN WITH (FORMAT csv, HEADER MATCH)"


def load_file(cur, path):
    # trips_raw holds one month at a time
    cur.execute("TRUNCATE trips_raw")
    with path.open("rb") as f, cur.copy(COPY) as copy:
        while chunk := f.read(CHUNK_SIZE):
            copy.write(chunk)

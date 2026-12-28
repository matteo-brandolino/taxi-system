import os

import psycopg

with psycopg.connect(
    host=os.environ["POSTGRES_HOST"],
    port=os.environ["POSTGRES_PORT"],
    user=os.environ["POSTGRES_USER"],
    password=os.environ["POSTGRES_PASSWORD"],
    dbname=os.environ["POSTGRES_DB"],
) as conn:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT count(*) as c FROM trips_raw
        """)
        print(cur.fetchone()[0])

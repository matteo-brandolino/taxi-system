"""TaxiHub API.

Usage: uv run poe dev
"""

import psycopg
from fastapi import FastAPI, HTTPException

from app.db import PoolDep

app = FastAPI(title="TaxiHub")


@app.get("/health")
def health(pool: PoolDep) -> dict[str, str]:
    """Says if the API can use the database."""
    try:
        with pool.connection() as conn:
            conn.execute("SELECT 1")
    except psycopg.OperationalError as error:  # also when no connection is free in time
        raise HTTPException(status_code=503, detail="Database unavailable") from error
    return {"status": "ok"}

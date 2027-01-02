"""Connection pool to PostgreSQL."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from psycopg_pool import ConnectionPool

from app.config import Settings

POOL_MIN_SIZE = 2  # connections always open
POOL_MAX_SIZE = 10  # the most connections open at the same time
POOL_TIMEOUT = 3  # seconds a request waits for a connection, the default is 30


def get_pool() -> Iterator[ConnectionPool]:
    """Opens the pool when the API starts and closes it when the API stops."""
    settings = Settings()
    with ConnectionPool(
        kwargs={
            "host": settings.postgres_host,
            "port": settings.postgres_port,
            "user": settings.postgres_user,
            "password": settings.postgres_password.get_secret_value(),
            "dbname": settings.postgres_db,
            "connect_timeout": POOL_TIMEOUT,
        },
        min_size=POOL_MIN_SIZE,
        max_size=POOL_MAX_SIZE,
        timeout=POOL_TIMEOUT,
        # Tries a connection before lending it: after a restart of PostgreSQL the old ones are dead
        check=ConnectionPool.check_connection,
    ) as pool:
        yield pool


# scope="lifespan": one pool for the whole life of the API, not one for each request
PoolDep = Annotated[ConnectionPool, Depends(get_pool, scope="lifespan")]

import os

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import database_url

_pool: ConnectionPool | None = None


def init_pool(url: str | None = None) -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            url or database_url(),
            min_size=1,
            max_size=int(os.environ.get("POOL_MAX", "10")),
            timeout=float(os.environ.get("POOL_TIMEOUT", "30")),  # wait for a free connection; then 503 (retry-safe)
            # No server-side prepared statements: safe behind PgBouncer transaction pooling.
            kwargs={"row_factory": dict_row, "prepare_threshold": None},
            open=False,
        )
        _pool.open(wait=True, timeout=15)
    return _pool


def pool() -> ConnectionPool:
    if _pool is None:
        raise RuntimeError("pool not initialised")
    return _pool


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None

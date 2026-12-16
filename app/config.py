import os


def database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    return url


def migration_database_url() -> str:
    return os.environ.get("MIGRATION_DATABASE_URL") or database_url()

"""Versioned SQL migration runner: `python -m app.migrate`.

Uses MIGRATION_DATABASE_URL (a DIRECT Neon connection). A session-level advisory lock stops
two deploys migrating at once; that lock needs a direct connection, which is why the
runner must not go through a transaction pooler.
"""
import hashlib
import sys
from pathlib import Path

import psycopg

from .config import migration_database_url

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"
LOCK_KEY = 727001


def run(url: str | None = None) -> list[str]:
    applied_now: list[str] = []
    with psycopg.connect(url or migration_database_url(), autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (LOCK_KEY,))
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "version text PRIMARY KEY, checksum text NOT NULL, "
                "applied_at timestamptz NOT NULL DEFAULT now())"
            )
            done = {r[0]: r[1] for r in conn.execute("SELECT version, checksum FROM schema_migrations")}
            for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
                sql = path.read_text(encoding="utf-8")
                checksum = hashlib.sha256(sql.encode()).hexdigest()
                if path.stem in done:
                    if done[path.stem] != checksum:
                        raise RuntimeError(f"migration {path.stem} was modified after being applied")
                    continue
                with conn.transaction():  # each migration is atomic
                    conn.execute(sql)
                    conn.execute(
                        "INSERT INTO schema_migrations (version, checksum) VALUES (%s, %s)",
                        (path.stem, checksum),
                    )
                applied_now.append(path.stem)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (LOCK_KEY,))
    return applied_now


if __name__ == "__main__":
    done = run()
    print("applied:", ", ".join(done) if done else "nothing (up to date)")
    sys.exit(0)

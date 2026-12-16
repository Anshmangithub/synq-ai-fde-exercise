"""Generate demo credentials: `python -m app.seed [--out .demo-credentials.json]`.

Tokens are random, only their SHA-256 is stored in the DB, and the plaintext goes to a
gitignored file (never printed). Re-running rotates every token.
"""
import json
import secrets
import sys

import psycopg

from .auth import hash_token
from .config import migration_database_url

COMPANIES = {1: "alder", 2: "birch"}
IDENTITIES = [  # label, company, role
    ("alder_feed", 1, "feed"),
    ("birch_feed", 2, "feed"),
    ("alder_ops", 1, "operations"),
    ("alder_finance", 1, "finance"),
    ("birch_ops", 2, "operations"),
    ("birch_finance", 2, "finance"),
]


def seed(url: str | None = None) -> dict[str, str]:
    tokens = {}
    with psycopg.connect(url or migration_database_url()) as conn:
        for cid, name in COMPANIES.items():
            conn.execute(
                "INSERT INTO companies (id, name) VALUES (%s,%s) ON CONFLICT (id) DO NOTHING", (cid, name)
            )
        for label, cid, role in IDENTITIES:
            tok = secrets.token_urlsafe(32)
            conn.execute(
                "INSERT INTO credentials (token_hash, label, company_id, role) VALUES (%s,%s,%s,%s) "
                "ON CONFLICT (label) DO UPDATE SET token_hash = EXCLUDED.token_hash",
                (hash_token(tok), label, cid, role),
            )
            tokens[label] = tok
    return tokens


if __name__ == "__main__":
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else ".demo-credentials.json"
    toks = seed()
    with open(out, "w") as f:
        json.dump(toks, f, indent=2)
    print(f"seeded {len(toks)} identities; tokens written to {out}")

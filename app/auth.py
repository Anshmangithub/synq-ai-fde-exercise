import hashlib
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException

from .db import pool


@dataclass(frozen=True)
class Principal:
    label: str
    company_id: int
    role: str  # feed | operations | finance


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def authenticate(authorization: str | None = Header(default=None)) -> Principal:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(401, {"error": "missing_credentials"})
    with pool().connection() as conn:
        row = conn.execute(
            "SELECT label, company_id, role FROM credentials WHERE token_hash = %s",
            (hash_token(token.strip()),),
        ).fetchone()
    if row is None:
        raise HTTPException(401, {"error": "invalid_credentials"})
    return Principal(row["label"], row["company_id"], row["role"])


def require_feed(p: Principal = Depends(authenticate)) -> Principal:
    if p.role != "feed":
        raise HTTPException(403, {"error": "feed_credential_required"})
    return p


def require_reader(p: Principal = Depends(authenticate)) -> Principal:
    if p.role not in ("operations", "finance"):
        raise HTTPException(403, {"error": "reader_credential_required"})
    return p

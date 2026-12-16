"""Transactional event ingestion.

One request = one transaction. Per-document serialisation uses pg_advisory_xact_lock, which is
released automatically at COMMIT/ROLLBACK, so nothing depends on session state (safe behind a
transaction pooler). Any exception rolls everything back, so a caller may simply retry.
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, StrictInt, StrictStr, field_validator, model_validator

from .db import pool

BUSINESS_FIELDS = ("operation", "supplier", "visibility", "excerpt")


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: StrictStr
    document_id: StrictStr
    revision: StrictInt
    operation: Literal["upsert", "withdraw"]
    supplier: StrictStr | None = None
    visibility: Literal["operations", "finance"] | None = None
    excerpt: StrictStr | None = None

    @field_validator("event_id", "document_id")
    @classmethod
    def _non_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("must be a non-empty string")
        return v

    @field_validator("revision")
    @classmethod
    def _positive(cls, v: int) -> int:
        if v < 1:
            raise ValueError("must be a positive integer")
        return v

    @model_validator(mode="after")
    def _shape(self):
        present = {f for f in ("supplier", "visibility", "excerpt") if f in self.model_fields_set}
        if self.operation == "upsert":
            missing = {"supplier", "visibility", "excerpt"} - present
            if missing:
                raise ValueError(f"upsert requires {sorted(missing)}")
            if not self.supplier.strip() or not self.excerpt.strip():
                raise ValueError("supplier and excerpt must be non-empty")
        elif present:
            raise ValueError(f"withdraw must omit {sorted(present)}")
        return self

    def payload(self) -> dict:
        return self.model_dump(exclude_unset=True)

    def business(self) -> dict:
        return {k: v for k, v in self.payload().items() if k in BUSINESS_FIELDS}


class Conflict(Exception):
    def __init__(self, reason: str):
        self.reason = reason


def ingest(company_id: int, ev: Event) -> dict:
    payload = ev.payload()
    from psycopg.types.json import Jsonb

    with pool().connection() as conn:  # commits on clean exit, rolls back on exception
        conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
            (f"{company_id}/{ev.document_id}",),
        )

        existing = conn.execute(
            "SELECT payload, outcome FROM events WHERE company_id=%s AND event_id=%s",
            (company_id, ev.event_id),
        ).fetchone()
        if existing:
            return _retry_or_conflict(existing, payload, ev)

        # Any earlier event for the same document+revision fixes that revision's business fields.
        prior = conn.execute(
            "SELECT payload FROM events WHERE company_id=%s AND document_id=%s AND revision=%s LIMIT 1",
            (company_id, ev.document_id, ev.revision),
        ).fetchone()
        if prior:
            prior_biz = {k: v for k, v in prior["payload"].items() if k in BUSINESS_FIELDS}
            if prior_biz != ev.business():
                raise Conflict("revision_conflict")
            outcome = "duplicate_revision"
        else:
            cur = conn.execute(
                "SELECT revision FROM documents WHERE company_id=%s AND document_id=%s",
                (company_id, ev.document_id),
            ).fetchone()
            outcome = "applied" if cur is None or ev.revision > cur["revision"] else "stale"

        inserted = conn.execute(
            "INSERT INTO events (company_id, event_id, document_id, revision, payload, outcome) "
            "VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (company_id, event_id) DO NOTHING RETURNING 1",
            (company_id, ev.event_id, ev.document_id, ev.revision, Jsonb(payload), outcome),
        ).fetchone()
        if inserted is None:
            # Same event_id raced in under a different document lock; the winner has committed.
            existing = conn.execute(
                "SELECT payload, outcome FROM events WHERE company_id=%s AND event_id=%s",
                (company_id, ev.event_id),
            ).fetchone()
            return _retry_or_conflict(existing, payload, ev)

        if outcome == "applied":
            withdrawn = ev.operation == "withdraw"
            conn.execute(
                "INSERT INTO documents (company_id, document_id, revision, withdrawn, supplier, visibility, excerpt) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (company_id, document_id) DO UPDATE SET revision=EXCLUDED.revision, "
                "withdrawn=EXCLUDED.withdrawn, supplier=EXCLUDED.supplier, visibility=EXCLUDED.visibility, "
                "excerpt=EXCLUDED.excerpt, updated_at=now() WHERE documents.revision < EXCLUDED.revision",
                (company_id, ev.document_id, ev.revision, withdrawn, ev.supplier, ev.visibility, ev.excerpt),
            )
        return _result(outcome, ev)


def _retry_or_conflict(existing: dict, payload: dict, ev: Event) -> dict:
    if existing["payload"] != payload:  # dict equality: key order is irrelevant
        raise Conflict("event_id_reused_with_different_content")
    res = _result("retry", ev)
    res["original_status"] = existing["outcome"]
    return res


def _result(status: str, ev: Event) -> dict:
    return {
        "status": status,
        "event_id": ev.event_id,
        "document_id": ev.document_id,
        "revision": ev.revision,
    }

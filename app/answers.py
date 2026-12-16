import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, StrictStr

from .db import pool

SUPPORTED_QUESTION = "what are the payment terms?"
TERMS_LINE = re.compile(r"Payment terms: net ([0-9]+) days\.")


class AnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    supplier: StrictStr
    question: StrictStr


def is_supported(question: str) -> bool:
    return question.strip().lower() == SUPPORTED_QUESTION


def supporting_lines(excerpt: str) -> list[tuple[str, int]]:
    out = []
    for line in excerpt.splitlines():
        m = TERMS_LINE.fullmatch(line)
        if m and int(m.group(1)) > 0:
            out.append((line, int(m.group(1))))
    return out


def answer(company_id: int, role: str, supplier: str) -> dict:
    visible = ["operations", "finance"] if role == "finance" else ["operations"]
    # documents holds only each document's LATEST revision, so an inaccessible or withdrawn
    # latest revision simply drops out - there is no older revision to fall back to.
    with pool().connection() as conn:
        rows = conn.execute(
            "SELECT document_id, revision, excerpt FROM documents "
            "WHERE company_id=%s AND NOT withdrawn AND visibility = ANY(%s) "
            "AND lower(btrim(supplier)) = lower(btrim(%s)) ORDER BY document_id",
            (company_id, visible, supplier),
        ).fetchall()

    citations, values = [], set()
    for r in rows:
        for line, n in supporting_lines(r["excerpt"]):
            citations.append({"document_id": r["document_id"], "revision": r["revision"], "line": line})
            values.add(n)

    if not values:
        return {"status": "insufficient_evidence", "net_days": None, "citations": []}
    if len(values) > 1:
        return {"status": "conflicting_evidence", "net_days": None, "citations": citations}
    return {"status": "answered", "net_days": values.pop(), "citations": citations}

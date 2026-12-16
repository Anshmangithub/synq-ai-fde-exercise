# Operations note

**Readiness:** `GET /healthz` = process up. `GET /readyz` = can read the DB (reads `schema_migrations` and `credentials`),
returns `schema_version`; 503 means DB unreachable or unmigrated. `scripts/smoke.py` adds an authenticated `/answers` read.

**Repeated errors after a deploy:** (1) `/readyz` – 503 → wrong `DATABASE_URL` or migrations not run. (2) Status mix:
401 = tokens not seeded/rotated; 403 = reader token on `/events` or feed token on `/answers`; 422 = feed changed shape
(response lists field names only); 409 = upstream reusing an event_id or revision with changed content (a feed bug, not
ours); 503 = DB errors, logged as exception class only. (3) `events` table is the audit log: `SELECT outcome, count(*)
FROM events GROUP BY 1`. Logs deliberately contain no tokens, excerpts or request bodies (access log is off).

**Helping a customer verify an answer:** every answer carries citations (document ID, revision, exact line). Have them open
that document at that revision in the source system. If they expect a different number: check whether a newer revision
exists (it replaces only that document), whether it is Finance-only (Operations users get "insufficient evidence" by design,
indistinguishable from "no such supplier"), or was withdrawn. Two documents disagreeing yields `conflicting_evidence` with
both lines – we never pick one.

**Known gaps:** no credential expiry/rotation endpoint (re-run `app.seed`, which rotates all); `documents` keeps only the latest
revision (history is in `events` payloads); no rate limiting; supplier match is SQL `lower()` (not full Unicode casefold);
no metrics/tracing; no event retention policy.

**Next priority:** per-company credential management with expiry, plus an audit endpoint to show why an answer was or wasn't given.

**Decision + test that guards it:** retries must compare the stored payload, and a retry of an old event must not re-apply
it. My first instinct was to detect retries by `event_id` alone; `test_retry_same_event_ignores_key_order_and_does_not_reapply`
and `test_event_id_reused_with_changed_content_is_409` catch that. The race where one `event_id` arrives for two different
documents (different locks) is caught by `test_same_event_id_on_different_documents_concurrently`.

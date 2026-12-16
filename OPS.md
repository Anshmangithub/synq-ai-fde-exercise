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

## One decision I made, and one mistake a test caught

**The decision: how to stop two requests for the same document from stepping on each other.**
The worst bug in a feed like this is two events for one document arriving at the same moment, both reading the same
"current revision", and the lower one winning. I serialise them with a per-document lock, `pg_advisory_xact_lock`, taken at
the start of the transaction.

I picked the transaction-scoped version on purpose. It lets go by itself at commit or rollback, so it never leaks if a request
crashes, and it doesn't depend on the connection staying the same between requests. That matters because the app talks to
Neon through the pooled endpoint (PgBouncer), where a session-level lock could be taken on one connection and never released
on the one that gets reused. The lock is only one layer: the unique key on `(company_id, event_id)` is the safety net for the
case the lock can't cover, the same `event_id` showing up for two different documents (two different locks).
The tests behind it: `test_concurrent_revisions_in_random_order_keep_highest`, `test_same_revision_new_ids_one_applied_rest_duplicate`
and `test_same_event_id_on_different_documents_concurrently`.

**The mistake a test caught.** I had hard-coded the connection-pool timeout to 10 seconds and the pool to 10 connections. It
looked fine locally. When I ran the concurrency tests against Neon from India (about 0.3 s per query), 2 of them failed: 20-30
simultaneous requests were queueing for 10 connections and some waited past 10 seconds. The service did the safe thing
(a retryable `503`, nothing half-written), so no data was wrong, but it showed the setting was wrong for a slow link. I made
it configurable (`POOL_MAX`, `POOL_TIMEOUT`, default 30 s) and re-ran the whole rehearsal: 23 of 23 passed.
The takeaway for me: the concurrency tests were worth running against the real hosted database, not just locally.

# Deployment evidence (2026-12-16)

Deployed service: https://synq-ai-fde-exercise.onrender.com (Render, Docker) → Neon Postgres (AWS us-east-2), pooled endpoint.
Demo credentials are shared privately, not in this repo.

## Connections
| Use | Endpoint | Why |
|---|---|---|
| App runtime (`DATABASE_URL`) | Neon **pooled** (`-pooler`) | Every request is one self-contained transaction: `pg_advisory_xact_lock` (released at commit/rollback), no prepared statements (`prepare_threshold=None`), no `SET`/temp tables/session locks → safe under PgBouncer transaction mode. |
| Migrations (`MIGRATION_DATABASE_URL`) | Neon **direct** | The runner takes a *session* advisory lock to serialise concurrent deploys; that needs a real session. |

## Migration rehearsal (disposable Neon branch `rehearsal`, deleted afterwards)
1. Fresh database on the branch: `python -m app.migrate` → `applied: 0001_init`
2. Run again → `applied: nothing (up to date)` (idempotent; checksums verified)
3. `python -m app.seed` → 6 identities
4. Fixture replay against the app on the branch (pooled): 12 lines
   `applied, applied, applied, stale, retry, duplicate_revision, applied, applied, stale, applied, applied, 409`
5. `scripts/smoke.py`: healthz / readyz / authenticated `/answers` all PASS
6. Full test suite over the **pooled** Neon connection: **23 passed in 442 s** (high latency from India → Ohio, ~0.3 s/query).
   Concurrency tests, real parallel connections: 30 shuffled revisions → 5 applied / 25 stale, highest wins;
   one event_id ×20 → 1 applied / 19 retry; same revision, 20 new ids → 1 applied / 19 duplicate_revision;
   same revision with conflicting content ×10 → 1 applied / 9 × 409.
   An earlier run of this rehearsal had 2 failures from `PoolTimeout` (10 s hard-coded vs a slow link): the service
   returned a retryable 503 and wrote nothing wrong. Pool size/timeout are now `POOL_MAX` / `POOL_TIMEOUT`.

## Production smoke check (public URL)
`GET /readyz` → `{"status":"ready","schema_version":"0001_init","credentials":6}` (reads Neon)
`scripts/smoke.py --url https://synq-ai-fde-exercise.onrender.com` → PASS ×3

Access control on the live service:
| Request | Result |
|---|---|
| `/events`, no token | 401 |
| `/events`, operations reader | 403 |
| `/answers`, feed token | 403 |
| `/answers` unsupported question | 400 |
| Alder operations reader, Kite Bearings | answered, 30 days, cites terms-02 only |
| Alder finance reader | conflicting_evidence (terms-01 r3 = 45, terms-02 = 30), no value chosen |
| Birch operations / finance reader | answered, 90 days (Birch's own record only) |

## Fallback if the hosted demo is offline
`PGPASSWORD=<x> docker compose up --build`, then `python -m app.seed`, `python scripts/replay.py`, `python scripts/smoke.py` (see README).
Free-tier Render sleeps when idle: open `/readyz` a minute before a demo.

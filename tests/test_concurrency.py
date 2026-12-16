"""Real concurrency: many simultaneous HTTP requests, each served by its own pooled Postgres connection."""
import asyncio
import random
from collections import Counter

import httpx
import psycopg
from conftest import TEST_URL, auth, up, wd

from app.main import app


def fire(tokens, label, events):
    async def go():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            rs = await asyncio.gather(*[c.post("/events", json=e, headers=auth(tokens, label)) for e in events])
        return [(r.status_code, r.json().get("status") or "409") for r in rs]
    return asyncio.run(go())


def db_one(sql):
    with psycopg.connect(TEST_URL) as c:
        return c.execute(sql).fetchall()


def test_concurrent_revisions_in_random_order_keep_highest(tokens):
    revs = list(range(1, 31))
    random.shuffle(revs)
    events = [up(f"e{r}", rev=r, excerpt=f"Payment terms: net {r} days.") for r in revs]
    res = fire(tokens, "alder_feed", events)
    print("statuses:", Counter(res))
    assert all(code == 200 for code, _ in res)
    assert db_one("SELECT revision, excerpt FROM documents") == [(30, "Payment terms: net 30 days.")]
    assert db_one("SELECT count(*) FROM events") == [(30,)]
    # exactly the events that were the running maximum when they ran can be 'applied'; the highest always is
    assert db_one("SELECT outcome FROM events WHERE event_id='e30'") == [("applied",)]


def test_concurrent_withdraw_beats_concurrent_lower_upserts(tokens):
    events = [wd("w", rev=10)] + [up(f"u{r}", rev=r) for r in range(1, 10)]
    random.shuffle(events)
    fire(tokens, "alder_feed", events)
    assert db_one("SELECT revision, withdrawn FROM documents") == [(10, True)]


def test_same_event_id_sent_concurrently_applies_once(tokens):
    res = Counter(fire(tokens, "alder_feed", [up("same")] * 20))
    print("statuses:", res)
    assert res == {(200, "applied"): 1, (200, "retry"): 19}
    assert db_one("SELECT count(*) FROM events") == [(1,)]


def test_same_revision_new_ids_one_applied_rest_duplicate(tokens):
    res = Counter(fire(tokens, "alder_feed", [up(f"id{i}", rev=2) for i in range(20)]))
    print("statuses:", res)
    assert res == {(200, "applied"): 1, (200, "duplicate_revision"): 19}
    assert db_one("SELECT revision FROM documents") == [(2,)]


def test_same_revision_conflicting_content_exactly_one_wins(tokens):
    events = [up(f"id{i}", rev=2, excerpt=f"variant {i}") for i in range(10)]
    res = fire(tokens, "alder_feed", events)
    print("statuses:", Counter(res))
    assert Counter(c for c, _ in res) == {200: 1, 409: 9}
    assert db_one("SELECT count(*) FROM events") == [(1,)]
    winner = [e for e, (c, _) in zip(events, res) if c == 200][0]
    assert db_one("SELECT excerpt FROM documents") == [(winner["excerpt"],)]


def test_same_event_id_on_different_documents_concurrently(tokens):
    # Different advisory locks, same (company,event_id): the unique key must still decide one winner.
    res = Counter(c for c, _ in fire(tokens, "alder_feed", [up("x", doc=f"doc{i}") for i in range(10)]))
    assert res == {200: 1, 409: 9}
    assert db_one("SELECT count(*) FROM events") == [(1,)]

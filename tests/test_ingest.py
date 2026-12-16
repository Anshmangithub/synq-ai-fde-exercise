import json

import psycopg
from conftest import TEST_URL, ask, post, up, wd


def state(doc="d1", company=1):
    with psycopg.connect(TEST_URL) as c:
        return c.execute(
            "SELECT revision, withdrawn, visibility FROM documents WHERE company_id=%s AND document_id=%s",
            (company, doc)).fetchone()


def n_events():
    with psycopg.connect(TEST_URL) as c:
        return c.execute("SELECT count(*) FROM events").fetchone()[0]


def test_withdraw_at_highest_revision_then_stale_update_stays_withdrawn(client, tokens):
    assert post(client, tokens, "alder_feed", up("e1", rev=1)).json()["status"] == "applied"
    r = post(client, tokens, "alder_feed", wd("e2", rev=4))
    assert (r.status_code, r.json()["status"]) == (200, "applied")
    r = post(client, tokens, "alder_feed", up("e3", rev=3))
    assert (r.status_code, r.json()["status"]) == (200, "stale")
    assert state() == (4, True, None)
    assert ask(client, tokens, "alder_ops").json()["status"] == "insufficient_evidence"
    # a later higher upsert restores it
    assert post(client, tokens, "alder_feed", up("e4", rev=5)).json()["status"] == "applied"
    assert ask(client, tokens, "alder_ops").json()["net_days"] == 30


def test_older_revision_is_recorded_stale_and_leaves_state(client, tokens):
    post(client, tokens, "alder_feed", up("e1", rev=3, vis="finance"))
    assert post(client, tokens, "alder_feed", up("e2", rev=2)).json()["status"] == "stale"
    assert state() == (3, False, "finance")
    assert n_events() == 2


def test_retry_same_event_ignores_key_order_and_does_not_reapply(client, tokens):
    ev = up("e1", rev=2)
    post(client, tokens, "alder_feed", ev)
    post(client, tokens, "alder_feed", wd("e2", rev=3))
    reordered = json.dumps(dict(reversed(list(ev.items()))))
    r = client.post("/events", content=reordered, headers={**{"Authorization": f"Bearer {tokens['alder_feed']}"},
                                                            "Content-Type": "application/json"})
    assert (r.status_code, r.json()["status"], r.json()["original_status"]) == (200, "retry", "applied")
    assert state() == (3, True, None)  # the retry of rev 2 did not resurrect the document
    assert n_events() == 2


def test_event_id_reused_with_changed_content_is_409(client, tokens):
    post(client, tokens, "alder_feed", up("e1"))
    r = post(client, tokens, "alder_feed", up("e1", excerpt="changed"))
    assert r.status_code == 409
    assert n_events() == 1


def test_duplicate_revision_vs_conflicting_revision(client, tokens):
    post(client, tokens, "alder_feed", up("e1", rev=3))
    assert post(client, tokens, "alder_feed", up("e2", rev=2, excerpt="a")).json()["status"] == "stale"
    r = post(client, tokens, "alder_feed", up("e3", rev=2, excerpt="a"))
    assert (r.status_code, r.json()["status"]) == (200, "duplicate_revision")
    # different business fields at an already-stale revision -> 409, nothing recorded
    assert post(client, tokens, "alder_feed", up("e4", rev=2, excerpt="b")).status_code == 409
    # conflicting with the applied revision too
    assert post(client, tokens, "alder_feed", up("e5", rev=3, supplier="Other")).status_code == 409
    assert n_events() == 3
    # a retry of the recorded duplicate is a retry
    assert post(client, tokens, "alder_feed", up("e3", rev=2, excerpt="a")).json()["status"] == "retry"


def test_malformed_input_is_4xx_and_changes_nothing(client, tokens):
    bad = [
        {**up("e1"), "revision": 0}, {**up("e1"), "revision": "2"}, {**up("e1"), "revision": 1.5},
        {**up("e1"), "revision": True}, {**up("e1"), "visibility": "public"}, {**up("e1"), "event_id": ""},
        {**up("e1"), "operation": "delete"}, {**up("e1"), "company": "birch"},
        {k: v for k, v in up("e1").items() if k != "excerpt"}, {**wd("e1"), "supplier": "x"},
    ]
    for ev in bad:
        r = post(client, tokens, "alder_feed", ev)
        assert 400 <= r.status_code < 500, ev
    r = client.post("/events", content="{not json", headers={"Authorization": f"Bearer {tokens['alder_feed']}",
                                                              "Content-Type": "application/json"})
    assert 400 <= r.status_code < 500
    assert n_events() == 0 and state() is None


def test_same_ids_in_two_companies_are_isolated(client, tokens):
    assert post(client, tokens, "alder_feed", up("evt-001", excerpt="Payment terms: net 30 days.")).json()["status"] == "applied"
    assert post(client, tokens, "birch_feed", up("evt-001", excerpt="Payment terms: net 90 days.")).json()["status"] == "applied"
    assert ask(client, tokens, "alder_ops").json()["net_days"] == 30
    assert ask(client, tokens, "birch_ops").json()["net_days"] == 90


def test_reader_cannot_ingest_and_feed_cannot_read(client, tokens):
    for label in ("alder_ops", "alder_finance"):
        assert post(client, tokens, label, up("e1")).status_code == 403
    assert ask(client, tokens, "alder_feed").status_code == 403
    assert client.post("/events", json=up("e1")).status_code == 401
    assert client.post("/events", json=up("e1"), headers={"Authorization": "Bearer nope"}).status_code == 401
    assert n_events() == 0

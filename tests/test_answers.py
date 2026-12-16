from conftest import ask, post, up, wd


def seed_alder(client, tokens):
    f = lambda ev: post(client, tokens, "alder_feed", ev)
    f(up("1", "terms-01", 1, excerpt="Alder purchase schedule.\nPayment terms: net 30 days."))
    f(up("2", "terms-01", 3, vis="finance", excerpt="Confidential.\nPayment terms: net 45 days."))
    f(up("3", "terms-01", 2, excerpt="Superseded.\nPayment terms: net 60 days."))
    f(up("5", "terms-02", 1, excerpt="Alternate.\nPayment terms: net 30 days."))


def test_ops_never_falls_back_to_older_revision_of_finance_only_document(client, tokens):
    seed_alder(client, tokens)
    r = ask(client, tokens, "alder_ops").json()
    assert r["status"] == "answered" and r["net_days"] == 30
    assert r["citations"] == [{"document_id": "terms-02", "revision": 1, "line": "Payment terms: net 30 days."}]


def test_finance_sees_conflict_with_no_chosen_value(client, tokens):
    seed_alder(client, tokens)
    r = ask(client, tokens, "alder_finance").json()
    assert r["status"] == "conflicting_evidence" and r["net_days"] is None
    assert {(c["document_id"], c["revision"]) for c in r["citations"]} == {("terms-01", 3), ("terms-02", 1)}


def test_absent_supplier_and_hidden_only_evidence_look_identical(client, tokens):
    post(client, tokens, "alder_feed", up("1", "w", 2, supplier="Wren Plastics", vis="finance",
                                          excerpt="Payment terms: net 75 days."))
    hidden = ask(client, tokens, "alder_ops", "Wren Plastics")
    absent = ask(client, tokens, "alder_ops", "Nobody Inc")
    assert hidden.status_code == absent.status_code == 200
    assert hidden.json() == absent.json() == {"status": "insufficient_evidence", "net_days": None, "citations": []}
    assert ask(client, tokens, "alder_finance", "Wren Plastics").json()["net_days"] == 75


def test_withdrawn_document_contributes_nothing(client, tokens):
    post(client, tokens, "alder_feed", up("1", "t", 1, supplier="Finch Metals"))
    post(client, tokens, "alder_feed", wd("2", "t", 2))
    assert ask(client, tokens, "alder_finance", "Finch Metals").json()["status"] == "insufficient_evidence"


def test_line_format_is_strict(client, tokens):
    bad = ["Payment terms will be confirmed later.", "A review was requested 10 days ago.",
           "Payment terms: net 0 days.", "Payment terms: net -5 days.", "Payment terms: net 30 days",
           "payment terms: net 30 days.", "Payment terms: net thirty days.", "see Payment terms: net 30 days."]
    for i, ex in enumerate(bad):
        post(client, tokens, "alder_feed", up(f"e{i}", f"d{i}", 1, supplier="Cedar", excerpt=ex))
    assert ask(client, tokens, "alder_ops", "Cedar").json()["status"] == "insufficient_evidence"


def test_supplier_match_is_case_insensitive_exact_and_trimmed(client, tokens):
    post(client, tokens, "alder_feed", up("1"))
    assert ask(client, tokens, "alder_ops", "  kite BEARINGS ").json()["status"] == "answered"
    assert ask(client, tokens, "alder_ops", "Kite").json()["status"] == "insufficient_evidence"


def test_question_normalisation_and_unsupported_question(client, tokens):
    post(client, tokens, "alder_feed", up("1"))
    assert ask(client, tokens, "alder_ops", q="  WHAT ARE THE PAYMENT TERMS?  ").status_code == 200
    r = ask(client, tokens, "alder_ops", q="Who is the CEO?")
    assert r.status_code == 400 and r.json()["detail"]["error"] == "unsupported_question"


def test_company_isolation_in_answers(client, tokens):
    post(client, tokens, "alder_feed", up("1"))
    r = ask(client, tokens, "birch_finance").json()
    assert r["status"] == "insufficient_evidence" and r["citations"] == []


def test_newer_revision_overrides_only_its_own_document(client, tokens):
    post(client, tokens, "alder_feed", up("1", "a", 1, excerpt="Payment terms: net 30 days."))
    post(client, tokens, "alder_feed", up("2", "b", 1, excerpt="Payment terms: net 60 days."))
    post(client, tokens, "alder_feed", up("3", "a", 2, excerpt="Payment terms: net 60 days."))
    r = ask(client, tokens, "alder_ops").json()
    assert r["status"] == "answered" and r["net_days"] == 60 and len(r["citations"]) == 2

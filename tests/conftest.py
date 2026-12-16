import os

import app.config  # noqa: F401  (loads .env)

import psycopg
import pytest

TEST_URL = os.environ.get("TEST_DATABASE_URL")
if not TEST_URL:
    pytest.exit("Set TEST_DATABASE_URL (a disposable Postgres; database name must contain 'test')", 2)
if "test" not in psycopg.conninfo.conninfo_to_dict(TEST_URL).get("dbname", ""):
    pytest.exit("Refusing to run: TEST_DATABASE_URL database name must contain 'test'", 2)
os.environ["DATABASE_URL"] = TEST_URL
os.environ["MIGRATION_DATABASE_URL"] = TEST_URL

from fastapi.testclient import TestClient  # noqa: E402

from app import db, migrate, seed  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def tokens():
    with psycopg.connect(TEST_URL, autocommit=True) as c:
        c.execute("DROP SCHEMA public CASCADE")
        c.execute("CREATE SCHEMA public")
    migrate.run(TEST_URL)
    toks = seed.seed(TEST_URL)
    db.init_pool(TEST_URL)
    yield toks
    db.close_pool()


@pytest.fixture(autouse=True)
def clean(tokens):
    with psycopg.connect(TEST_URL, autocommit=True) as c:
        c.execute("TRUNCATE events, documents")


@pytest.fixture
def client(tokens):
    return TestClient(app)  # no lifespan: the pool is owned by the session fixture


def auth(tokens, label):
    return {"Authorization": f"Bearer {tokens[label]}"}


def up(event_id, doc="d1", rev=1, supplier="Kite Bearings", vis="operations", excerpt="x\nPayment terms: net 30 days."):
    return {"event_id": event_id, "document_id": doc, "revision": rev, "operation": "upsert",
            "supplier": supplier, "visibility": vis, "excerpt": excerpt}


def wd(event_id, doc="d1", rev=1):
    return {"event_id": event_id, "document_id": doc, "revision": rev, "operation": "withdraw"}


def post(client, tokens, label, ev):
    return client.post("/events", json=ev, headers=auth(tokens, label))


def ask(client, tokens, label, supplier="Kite Bearings", q="What are the payment terms?"):
    return client.post("/answers", json={"supplier": supplier, "question": q}, headers=auth(tokens, label))

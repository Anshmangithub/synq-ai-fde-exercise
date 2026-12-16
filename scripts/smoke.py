"""Smoke check against a running deployment (proves the app can read its database).

usage: python scripts/smoke.py --url https://host [--creds .demo-credentials.json]
Checks /healthz, /readyz (reads schema_migrations + credentials from the DB), and an
authenticated /answers call that reads documents from the DB.
"""
import argparse
import json
import sys
import urllib.error
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--url", default="http://localhost:8000")
ap.add_argument("--creds", default=".demo-credentials.json")
a = ap.parse_args()


def call(path, body=None, token=None):
    req = urllib.request.Request(a.url.rstrip("/") + path, data=json.dumps(body).encode() if body else None)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


ok = True
for name, (code, body) in {
    "healthz": call("/healthz"),
    "readyz": call("/readyz"),
    "answers": call(
        "/answers",
        {"supplier": "Kite Bearings", "question": "What are the payment terms?"},
        json.load(open(a.creds))["alder_finance"],
    ),
}.items():
    good = code == 200
    ok &= good
    print(f"{'PASS' if good else 'FAIL'} {name}: {code} {body.get('status')}")
sys.exit(0 if ok else 1)

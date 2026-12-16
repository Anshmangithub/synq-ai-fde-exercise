"""Replay events.jsonl in file order, one request per line, continuing past errors.

usage: python scripts/replay.py [--url http://localhost:8000] [--file events.jsonl] [--creds .demo-credentials.json]
"""
import argparse
import json
import urllib.error
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--url", default="http://localhost:8000")
ap.add_argument("--file", default="events.jsonl")
ap.add_argument("--creds", default=".demo-credentials.json")
a = ap.parse_args()

tokens = json.load(open(a.creds))
for n, line in enumerate(open(a.file, encoding="utf-8"), 1):
    if not line.strip():
        continue
    rec = json.loads(line)
    req = urllib.request.Request(
        a.url.rstrip("/") + "/events",
        data=json.dumps(rec["event"]).encode(),
        headers={"Authorization": "Bearer " + tokens[rec["feed"]], "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as r:
            code, body = r.status, json.load(r)
    except urllib.error.HTTPError as e:
        code, body = e.code, json.load(e)
    print(f"{n:>2} {rec['feed']:<11} {rec['event']['event_id']} -> {code} {body.get('status') or body.get('reason') or body}")

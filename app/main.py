import logging
from contextlib import asynccontextmanager

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import answers, db
from .auth import Principal, require_feed, require_reader
from .ingest import Conflict, Event, ingest

log = logging.getLogger("synq")


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_pool()
    yield
    db.close_pool()


app = FastAPI(title="Supplier terms pilot", lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def _validation(request: Request, exc: RequestValidationError):
    # Report field + message only; never echo input (it may hold restricted text).
    errs = [{"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()]
    return JSONResponse({"error": "invalid_request", "details": errs}, status_code=422)


@app.exception_handler(psycopg.Error)
async def _db_error(request: Request, exc: psycopg.Error):
    log.error("database error on %s: %s", request.url.path, type(exc).__name__)
    return JSONResponse({"error": "database_unavailable", "retry": True}, status_code=503)


@app.exception_handler(Exception)
async def _unexpected(request: Request, exc: Exception):
    log.error("unexpected error on %s: %s", request.url.path, type(exc).__name__)
    return JSONResponse({"error": "internal_error", "retry": True}, status_code=500)


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/readyz")
def readyz():
    try:
        with db.pool().connection() as conn:
            v = conn.execute("SELECT max(version) AS v FROM schema_migrations").fetchone()["v"]
            n = conn.execute("SELECT count(*) AS n FROM credentials").fetchone()["n"]
    except Exception as e:
        log.error("readiness failed: %s", type(e).__name__)
        return JSONResponse({"status": "not_ready"}, status_code=503)
    return {"status": "ready", "schema_version": v, "credentials": n}


@app.post("/events")
def post_events(ev: Event, p: Principal = Depends(require_feed)):
    try:
        return ingest(p.company_id, ev)
    except Conflict as c:
        return JSONResponse(
            {"error": "conflict", "reason": c.reason, "event_id": ev.event_id}, status_code=409
        )


@app.post("/answers")
def post_answers(req: answers.AnswerRequest, p: Principal = Depends(require_reader)):
    if not answers.is_supported(req.question):
        raise HTTPException(
            400, {"error": "unsupported_question", "supported": "What are the payment terms?"}
        )
    return answers.answer(p.company_id, p.role, req.supplier)

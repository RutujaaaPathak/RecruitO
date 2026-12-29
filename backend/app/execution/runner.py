"""Runs code for the API on a server, where the API itself has no access to Docker.

    uvicorn app.execution.runner:app --host 0.0.0.0 --port 8100

Submissions go through the workers. This answers the few requests that need a result at once: checking the runner before
a timed test, proving generated coding questions, and practice in the learning pages. It uses the worker image, has no
database, and must be reachable for the API only. The API finds it with CODE_RUNNER_URL and CODE_RUNNER_TOKEN.
"""
import hmac
import os
from dataclasses import asdict
from threading import BoundedSemaphore
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from app.services import code_executor as sandbox

SLOTS = BoundedSemaphore(int(os.getenv("WORKER_SLOTS", "2") or 2))


def allowed(authorization: str = Header("")):
    token = os.getenv("CODE_RUNNER_TOKEN", "")
    if len(token) < 32 or not hmac.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
        raise HTTPException(403, "Not allowed")


class Case(BaseModel):
    input: str
    expected: str


class Work(BaseModel):
    language: Literal["python", "java", "cpp"]
    code: str = Field(max_length=sandbox.MAX_CODE_LENGTH)
    cases: list[Case] = Field(min_length=1, max_length=200)
    time_limit: float = Field(gt=0, le=30)
    memory: int = Field(ge=32, le=1024)


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/ready", dependencies=[Depends(allowed)])
def ready():
    try:
        sandbox.prepare_code_runner()
    except sandbox.SandboxUnavailableError as exc:
        raise HTTPException(503, str(exc)[:300]) from None
    return dict(status="ready")


@app.post("/run", dependencies=[Depends(allowed)])
def run(work: Work):
    if not SLOTS.acquire(timeout=60):
        raise HTTPException(503, "Every place is busy")
    try:
        return asdict(sandbox.execute_code(work.language, work.code, [c.model_dump() for c in work.cases],
                                           time_limit=work.time_limit, memory_limit_mb=work.memory))
    finally:
        SLOTS.release()

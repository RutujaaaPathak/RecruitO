"""Alive: this process answers. Ready: it can do its work now, so new requests may be sent here."""
import hmac
import os

from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import text

from app.auth import get_current_user
from app.bootstrap import heads
from app.database import SessionLocal
from app.execution import jobs, metrics, runtime

router = APIRouter(tags=["health"])


@router.get("/health/live")
def live():
    return dict(status="alive")


def checks():
    out = dict(database="unavailable",migrations="unknown",execution=runtime.state["mode"],code_workers=0,redis="not used")
    try:
        with SessionLocal() as db:
            db.execute(text("select 1"))
            out["database"] = "ok"
            current = set(db.scalars(text("select version_num from alembic_version")))
            out["migrations"] = "ok" if current==heads() else "pending"
            if jobs.ready(db):
                out["code_workers"] = len(jobs.alive(db,"official"))
    except Exception:
        pass
    broker = runtime.state["broker"]
    if broker:
        out["redis"] = "ok" if broker.ping() else "unavailable"
    return out


@router.get("/health/ready")
def ready(response: Response):
    """The database decides. Without Redis or workers the API still accepts and keeps submissions, so that is `degraded`."""
    out = checks()
    if out["database"]!="ok":
        response.status_code, status = 503,"not ready"
    else:
        short = out["redis"]=="unavailable" or out["execution"]!="off" and not out["code_workers"] or out["migrations"]!="ok"
        status = "degraded" if short else "ready"
    return dict(status=status,**out)


@router.get("/metrics",include_in_schema=False)
def prometheus(request: Request):
    """For Prometheus with RECRUITO_METRICS_TOKEN, or for an administrator's own token."""
    given = request.headers.get("authorization","").removeprefix("Bearer ").strip()
    expected = os.getenv("RECRUITO_METRICS_TOKEN","")
    if not (expected and hmac.compare_digest(given.encode(),expected.encode())):
        with SessionLocal() as db:
            if not given or get_current_user(given,db,None).role.value!="admin":
                raise HTTPException(403,"Administrators only")
    return Response(metrics.page(),media_type="text/plain; version=0.0.4; charset=utf-8")

"""How an accepted job looks to the person who sent it, and the headers that ask for background work."""
from fastapi import HTTPException
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select

from app.execution import jobs, observe, runtime, settings
from app.rate_limit import check_cost

J = jobs.J
MESSAGE = dict(created="Submission accepted",queued="Waiting for a free runner",running="Working on it",retry_pending="The runner had a problem. It will be tried again automatically.",
    succeeded="Completed",cancelled="Replaced by a newer submission",failed="This could not be run",timed_out="This could not be graded",dead_lettered="This could not be graded")
STAGE = dict(preparing="Preparing",compiling="Compiling",running="Running test cases",evaluating="Evaluating results")
LATE = "No code runner is available at the moment. Your submission is saved and will be graded when one returns."


def wanted(request, db):
    """Clients opt in with `Prefer: respond-async` (RFC 7240). Without it, or without an engine, the request grades as before."""
    return request is not None and "respond-async" in request.headers.get("prefer","").lower() and runtime.accepting(db)


def key(request):
    value = request.headers.get("idempotency-key")
    if value is not None and not observe.SAFE.match(value):
        raise HTTPException(400,"Idempotency-Key must have 8 to 64 letters, digits, dots, dashes or underscores.")
    return value


def received(request):
    """When the whole request had arrived. Waiting inside the server never makes an answer late."""
    return getattr(request.state,"received",None) or jobs.now()


def number():
    return observe.correlation.get()


def clean(code):
    if "\0" in code:
        raise HTTPException(400,"Code cannot contain null characters")
    return code


def interactive(request, db, user):
    """Limits for runs that change nothing. They do not apply to submissions of an assessment."""
    if not jobs.alive(db,"practice"):
        raise HTTPException(503,"Code runner unavailable. Try again shortly. Nothing was lost.",headers={"Retry-After":"15"})
    check_cost("run",user.id)


def view(db, row, workers=None):
    """No code, no hidden data, and for official answers no verdict."""
    official = row.kind=="assessment_answer"
    message = STAGE.get(row.stage,MESSAGE["running"]) if row.status=="running" else MESSAGE[row.status]
    late = False
    if row.status in jobs.WAITING:
        late = not (jobs.alive(db,row.klass) if workers is None else [w for w in workers if row.klass in w.classes.split(",") and w.docker])
        message = LATE if late else message
    elif row.status in jobs.UNRESOLVED:
        message = "The answer is saved, but a system fault stopped the grading. It does not count against you and will be reviewed." if official else "A system fault stopped this run. It does not count against you. Submit again."
    elif row.status=="succeeded" and official:
        message = "Answer saved and graded"
    counted = row.kind in ("practice_run","practice_submit") and row.status=="running"
    return dict(id=row.uid,kind=row.kind,status=row.status,stage=row.stage if row.status=="running" else None,message=message,delayed=late,finished=row.status in jobs.DONE,
        done=row.done if counted else None,total=row.total if counted else None,attempt=row.attempts,question=row.question,current=row.current,accepted_at=row.accepted,finished_at=row.finished,result=row.result)


def reply(db, row, **more):
    return JSONResponse(jsonable_encoder(dict(view(db,row),**more)),202,headers={"Location":f"/executions/{row.uid}","Preference-Applied":"respond-async"})


def open_work(db, *, assignment=None, test=None):
    """Work of an attempt that is not graded yet, so that a refreshed page can pick it up again."""
    if not jobs.ready(db):
        return []
    mine = J.c.assignment==assignment if assignment else J.c.test==test
    rows = db.execute(select(J).where(mine,J.c.current,J.c.resolution.is_(None),J.c.kind.in_(jobs.GRADED),J.c.status.in_((*jobs.OPEN,*jobs.UNRESOLVED))).order_by(J.c.id)).all()
    workers = jobs.alive(db) if rows else []
    return [view(db,r,workers) for r in rows]

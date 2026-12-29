"""System health for administrators. Real state only, and three safe actions: retry, cancel and take out of a result.

No code, no answers, no names of candidates and no shell or Docker access are available here.
"""
from datetime import timedelta
from typing import Literal

import psutil
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, insert, select, update
from sqlalchemy.orm import Session

from app import models as m
from app.auth import RoleChecker
from app.deps import get_db
from app.execution import cache, jobs, kinds, metrics, runtime
from app.routes.health import checks

admin = RoleChecker(["admin"])
psutil.cpu_percent()          # The first call only sets the starting point.


def private(response: Response):
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/admin/execution",tags=["admin execution"],dependencies=[Depends(private)])
J, A, E, W, X = jobs.J, jobs.A, jobs.E, jobs.W, jobs.T["actions"]
NEED = "The database update 0044_execution_jobs is pending. Code is graded during the request until then."


def need(db):
    if not jobs.ready(db):
        raise HTTPException(503,NEED)


def brief(row):
    return dict(id=row.uid,kind=row.kind,klass=row.klass,status=row.status,language=row.language,attempts=row.attempts,most=row.most,error=row.error,outcome=row.outcome,resolution=row.resolution,
        accepted=row.accepted,started=row.started,finished=row.finished,run_ms=row.run_ms,wait_ms=round((row.started-row.accepted).total_seconds()*1000) if row.started else None,
        correlation=row.correlation,company=row.company,assignment=row.assignment,official=row.kind=="assessment_answer",can=able(row))


def able(row):
    can = []
    if row.status in jobs.UNRESOLVED and row.current and not row.resolution and (row.code is not None):
        can.append("retry")
        if row.kind=="assessment_answer":
            can.append("void")
    if row.status in jobs.WAITING and row.kind!="assessment_answer":
        can.append("cancel")
    return can


@router.get("/overview")
def overview(user=Depends(admin), db: Session=Depends(get_db)):
    out = dict(checks=checks(),mode=runtime.state["mode"],live=bool(runtime.state["hub"] and runtime.state["hub"].up),pending=None if jobs.ready(db) else NEED,
        machine=dict(cpu=psutil.cpu_percent(),memory=psutil.virtual_memory().percent))
    if out["pending"]:
        return out
    found, workers = metrics.states()
    since = jobs.now()-timedelta(days=1)
    oldest = dict(db.execute(select(J.c.klass,func.min(J.c.accepted)).where(J.c.status.in_(jobs.WAITING)).group_by(J.c.klass)).all())
    queues = {k:dict(waiting=sum(n for (c,s),n in found.items() if c==k and s in jobs.WAITING),retrying=found.get((k,"retry_pending"),0),running=found.get((k,"running"),0),
        unresolved=sum(n for (c,s),n in found.items() if c==k and s in jobs.UNRESOLVED),oldest=oldest.get(k)) for k in ("official","practice","background")}
    recent = db.execute(select(W).where(W.c.beat>since).order_by(W.c.beat.desc()).limit(20)).all()
    running = dict(db.execute(select(J.c.worker,func.count()).where(J.c.status=="running").group_by(J.c.worker)).all())
    live = {w.id for w in workers}
    official = db.scalar(select(func.count()).select_from(J).where(J.c.kind=="assessment_answer",J.c.status.in_(jobs.UNRESOLVED),J.c.current,J.c.resolution.is_(None)))
    lookups = {}
    for (space,result),n in cache.counts.items():
        lookups.setdefault(space,{})[result] = n
    return dict(out,queues=queues,unresolved_official=official,hour=metrics.summary(60),day=metrics.summary(1440),cache=lookups,
        workers=[dict(id=w.id[:8],name=w.name,kind=w.kind,classes=w.classes.split(","),slots=w.slots,busy=running.get(w.id,0),docker=w.docker if w.kind!="background" and w.classes!="background" else None,
            alive=w.id in live,stopped=w.stopped,beat=w.beat,started=w.started) for w in recent])


@router.get("/jobs")
def listing(user=Depends(admin), db: Session=Depends(get_db), status: Literal["open","unresolved","succeeded","cancelled","all"]="unresolved", kind: str | None=Query(None,max_length=30),
            error: str | None=Query(None,max_length=40), before: int | None=Query(None,ge=1), size: int=Query(25,ge=1,le=100)):
    """Newest first. `before` continues after the last row, so that new jobs do not shift the pages."""
    need(db)
    q = select(J)
    if status=="open":
        q = q.where(J.c.status.in_(jobs.OPEN))
    elif status=="unresolved":
        q = q.where(J.c.status.in_(jobs.UNRESOLVED),J.c.resolution.is_(None))
    elif status!="all":
        q = q.where(J.c.status==status)
    if kind:
        q = q.where(J.c.kind==kind)
    if error:
        q = q.where(J.c.error==error)
    if before:
        q = q.where(J.c.id<before)
    rows = db.execute(q.order_by(J.c.id.desc()).limit(size+1)).all()
    return dict(items=[brief(r) for r in rows[:size]],next=rows[size-1].id if len(rows)>size else None)


@router.get("/jobs/{uid}")
def detail(uid: str, user=Depends(admin), db: Session=Depends(get_db)):
    need(db)
    row = db.execute(select(J).where(J.c.uid==uid)).first()
    if not row:
        raise HTTPException(404,"Job not found")
    title = db.scalar(select(m.Assessment.title).join(m.AssessmentAssignment,m.AssessmentAssignment.assessment_id==m.Assessment.id).where(m.AssessmentAssignment.id==row.assignment)) if row.assignment else None
    return dict(brief(row),assessment=title,
        tries=[dict(number=a.number,worker=a.worker[:8] if a.worker else None,started=a.started,finished=a.finished,outcome=a.outcome,error=a.error,run_ms=a.run_ms,message=a.message) for a in db.execute(select(A).where(A.c.job==row.id).order_by(A.c.number))],
        history=[dict(before=e.before,after=e.after,reason=e.reason,at=e.at) for e in db.execute(select(E).where(E.c.job==row.id).order_by(E.c.id).limit(200))],
        actions=[dict(actor=x.name,action=x.action,reason=x.reason,before=x.before,at=x.at) for x in db.execute(select(X,m.User.name).join(m.User.__table__,m.User.id==X.c.actor).where(X.c.job==row.id).order_by(X.c.id))])


class Act(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    action: Literal["retry","cancel","void"]
    reason: str = Field(min_length=5,max_length=500)


@router.post("/jobs/{uid}")
def act(uid: str, data: Act, user=Depends(admin), db: Session=Depends(get_db)):
    """Only the state can change. The code, the tests and the owner of a job cannot be edited."""
    need(db)
    found = db.execute(select(J).where(J.c.uid==uid)).first()
    if not found:
        raise HTTPException(404,"Job not found")
    kinds.lock(db,found)
    row = db.execute(select(J).where(J.c.id==found.id).with_for_update()).first()
    if data.action not in able(row):
        raise HTTPException(409,"This is not possible for the job in its present state. Reload the page.")
    db.execute(insert(X).values(job=row.id,actor=user.id,action=data.action,reason=data.reason.strip(),before=row.status))
    if data.action=="retry":
        jobs.reopen(db,row,reason="administrator")
    elif data.action=="cancel":
        jobs.shift(db,row,"cancelled","administrator")
        kinds.settled(db,row)
    else:
        # The question leaves this candidate's result. It counts neither for nor against them.
        db.execute(update(J).where(J.c.id==row.id).values(resolution="void"))
        db.query(m.AssessmentAnswer).filter_by(assignment_id=row.assignment,question_id=row.question).update(dict(status="void",score=None))
        db.flush()
        kinds.settled(db,row)
    db.commit()
    return detail(uid,user,db)

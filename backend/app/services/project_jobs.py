"""Durable background work on the existing database. No broker is needed.

A job is claimed with SKIP LOCKED and a lease. If the server stops, the lease runs out
and another worker continues from the last committed state.
"""
from datetime import timedelta
import logging

from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError

from app.database import SessionLocal
from app.models import project_tables as T
from app.services import roadmap as svc

J = T["jobs"]
LEASE, ATTEMPTS = timedelta(seconds=180), 4
log = logging.getLogger("recruito.projects")
_down = 0


def enqueue(db, uid, kind, target, total=0):
    """Add a job, or return the one already open for this target."""
    where = (J.c.kind==kind,J.c.target==target,J.c.status.in_(("queued","running")))
    old = db.scalar(select(J.c.id).where(*where))
    if old:
        return old
    try:
        with db.begin_nested():
            return db.execute(insert(J).values(user_id=uid,kind=kind,target=target,total=total,due=svc.now(),stage="Waiting to start").returning(J.c.id)).scalar_one()
    except IntegrityError:
        return db.scalar(select(J.c.id).where(*where))


def progress(jid, stage, done, total):
    """Report progress and extend the lease in its own transaction."""
    with SessionLocal.begin() as db:
        db.execute(update(J).where(J.c.id==jid,J.c.status=="running").values(stage=stage,done=done,total=total,lease=svc.now()+LEASE))


def claim():
    now = svc.now()
    with SessionLocal.begin() as db:
        row = db.execute(select(J).where(J.c.status.in_(("queued","running")),J.c.due<=now,(J.c.lease.is_(None))|(J.c.lease<now))
            .order_by(J.c.kind,J.c.due,J.c.id).limit(1).with_for_update(skip_locked=True)).first()
        if row:
            db.execute(update(J).where(J.c.id==row.id).values(status="running",attempts=J.c.attempts+1,lease=now+LEASE))
        return row


def tick():
    """Run at most one job. Returns whether there was one."""
    global _down
    if _down:
        _down -= 1
        return False
    try:
        job = claim()
    except (ProgrammingError,OperationalError):
        _down = 60          # The tables are missing until the migration runs. Look again later.
        return False
    if job is None:
        return False
    from app.services import github_projects, mentor
    from app.services.github_client import GitHubError
    handler = dict(analysis=github_projects.run,agent=mentor.run)[job.kind]
    error, due, final = None, None, False
    try:
        if job.attempts>=ATTEMPTS:
            raise GitHubError("This stopped several times. Start it again, or try later.")
        handler(job)
    except GitHubError as exc:
        error, final = str(exc), not exc.temporary or job.attempts+1>=ATTEMPTS
        due = exc.retry or svc.now()+timedelta(seconds=15*2**job.attempts)
    except Exception as exc:        # Repository text or answers may be in the message, so log the type only.
        log.warning("Project job %s failed (%s)",job.id,type(exc).__name__)
        error, final = "Something went wrong while working on this. Nothing was changed.", job.attempts+1>=ATTEMPTS
        due = svc.now()+timedelta(seconds=15*2**job.attempts)
    with SessionLocal.begin() as db:
        values = dict(lease=None,error=error)
        if error is None:
            values.update(status="done",finished=svc.now(),stage="Finished")
        elif final:
            values.update(status="failed",finished=svc.now())
        else:
            values.update(status="queued",due=due,stage="Waiting to retry")
        db.execute(update(J).where(J.c.id==job.id,J.c.status=="running").values(**values))
        if error and final:
            if job.kind=="analysis":
                db.execute(update(T["analyses"]).where(T["analyses"].c.id==job.target).values(status="failed",error=error,finished=svc.now()))
            else:
                db.execute(update(T["sessions"]).where(T["sessions"].c.id==job.target).values(status="failed",reason=error,updated=svc.now()))
    return True


def state(db, uid, kind, target):
    row = db.execute(select(J).where(J.c.user_id==uid,J.c.kind==kind,J.c.target==target).order_by(J.c.id.desc()).limit(1)).first()
    return dict(status=row.status,stage=row.stage,done=row.done,total=row.total,error=row.error,due=row.due,attempts=row.attempts) if row else None

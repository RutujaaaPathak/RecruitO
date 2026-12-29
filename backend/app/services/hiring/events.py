"""Transactional outbox on PostgreSQL.

`emit` writes in the caller's transaction, so an event exists exactly when its change does. The worker handles
an event and marks it done in one transaction. A failure rolls the handler back and is tried again later.
"""
from datetime import timedelta
import logging

from sqlalchemy import insert, or_, select, update
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.exc import OperationalError, ProgrammingError

from app import models as m
from app.database import SessionLocal
from app.models import team_tables
from app.services.hiring import teams
from app.services.notifications import create_notification
from app.services.roadmap import now

E = team_tables["events"]
ATTEMPTS, LEASE = 5, timedelta(seconds=60)
HANDLERS = {}
log = logging.getLogger("recruito.hiring")
_down = 0


def emit(db, key, kind, company=None, correlation=None, **payload):
    """False when this event was already written."""
    return db.execute(upsert(E).values(key=key,kind=kind,company=company,payload=payload,correlation=correlation or key).on_conflict_do_nothing(index_elements=["key"]).returning(E.c.id)).scalar() is not None


def handles(kind):
    def add(work):
        HANDLERS[kind] = work
        return work
    return add


@handles("notify")
def deliver(db, event):
    """In-app notifications only. Nothing here sends email."""
    p = event.payload
    for uid in p["to"]:
        user = db.get(m.User,uid)
        if user and user.is_active and user.deleted_at is None:
            create_notification(db,uid,type=m.NotificationType[p.get("type","system")],title=p["title"][:255],message=p["message"],link=p.get("link"))


def notify(db, key, to, title, message, link=None, type="system", company=None, correlation=None):
    to = [int(u) for u in dict.fromkeys(to) if u]
    return bool(to) and emit(db,"notify:"+key,"notify",company,correlation,to=to,title=title,message=message,link=link,type=type)


def step():
    """Handle one event. False when none is due."""
    with SessionLocal() as db:
        if not teams.ready(db):
            raise LookupError
        due = select(E).where(E.c.status=="pending",E.c.due<=now(),or_(E.c.lease.is_(None),E.c.lease<now())).order_by(E.c.id).limit(1).with_for_update(skip_locked=True)
        event = db.execute(due).first()
        if not event:
            return False
        db.execute(update(E).where(E.c.id==event.id).values(attempts=E.c.attempts+1,lease=now()+LEASE))
        db.commit()
        error = None
        try:
            # Re-lock: if the lease ran out and another worker finished it, there is nothing left to do.
            if db.scalar(select(E.c.status).where(E.c.id==event.id).with_for_update())=="pending":
                HANDLERS[event.kind](db,event)
                db.execute(update(E).where(E.c.id==event.id).values(status="done",finished=now(),lease=None,error=None))
            db.commit()
        except Exception as exc:        # Event data may be private, so only the type is kept.
            db.rollback()
            error = type(exc).__name__
        if error:
            last = event.attempts+1>=ATTEMPTS
            log.warning("Hiring event %s failed (%s)",event.id,error)
            db.execute(update(E).where(E.c.id==event.id,E.c.status=="pending").values(status="failed" if last else "pending",finished=now() if last else None,lease=None,error=error,due=now()+timedelta(seconds=10*4**event.attempts)))
            db.commit()
    return True


def tick():
    """One worker step: an event if there is one, else the timed work."""
    global _down
    if _down:
        _down -= 1
        return False
    try:
        from app.services.hiring import upkeep
        return step() or upkeep.step()
    except (LookupError,OperationalError,ProgrammingError):
        _down = 30          # The migrations are pending, or the database is away.
        return False


def drain(most=500):
    """Handle everything that is due. Used by tests and by maintenance."""
    n = 0
    while n<most and step():
        n += 1
    return n


def failures(db, company):
    return [dict(id=r.id,kind=r.kind,attempts=r.attempts,error=r.error,created=r.created) for r in db.execute(select(E).where(E.c.company==company,E.c.status=="failed").order_by(E.c.id.desc()).limit(50))]


def retry(db, company, eid):
    return db.execute(update(E).where(E.c.id==eid,E.c.company==company,E.c.status=="failed").values(status="pending",attempts=0,due=now(),error=None,finished=None)).rowcount

"""The one rule for application deadlines, used by applying, the feed, search, alerts and the job lists.

A deadline is a calendar day in a timezone. Applications are accepted until that day ends there.
Without a chosen timezone the day is a day in India.
"""
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, available_timezones

from fastapi import HTTPException
from sqlalchemy import DateTime, cast, delete, func, inspect, literal, or_, select
from sqlalchemy.dialects.postgresql import insert as upsert

from app import models as m
from app.models import job_deadlines as D
from app.services.roadmap import now

DEFAULT = "Asia/Kolkata"
J = m.Job.__table__
_ready = set()


def ready(db):
    """False while revision 0039 is pending. Every deadline then ends with the day in India."""
    try:
        engine = id(db.get_bind().engine)
        if engine not in _ready and inspect(db.connection()).has_table("job_deadlines"):
            _ready.add(engine)
    except AttributeError:      # A stand-in session without a real database.
        return False
    return engine in _ready


def known(zone):
    return zone in available_timezones()


def closes(day, zone=DEFAULT):
    """The UTC moment at which `day` ends in `zone`. Daylight saving follows the date."""
    return datetime.combine(day+timedelta(days=1),time(),ZoneInfo(zone)).astimezone(timezone.utc)


def moment(db):
    """SQL for the UTC moment at which a job closes. Null without a deadline."""
    usual = func.timezone(DEFAULT,cast(J.c.deadline+1,DateTime))
    return func.coalesce(select(D.c.closes_at).where(D.c.job==J.c.id,D.c.day==J.c.deadline).scalar_subquery(),usual) if ready(db) else usual


def zone(db):
    """SQL for the timezone the employer chose. Null when none was chosen."""
    return select(D.c.timezone).where(D.c.job==J.c.id,D.c.day==J.c.deadline).scalar_subquery() if ready(db) else literal(None)


def running(db):
    """SQL condition: no deadline, or one that has not ended."""
    return or_(J.c.deadline.is_(None),moment(db)>now())


def read(db, jobs):
    """{job id: what a listing says about its deadline}"""
    dated = [j for j in jobs if j.deadline]
    rows = {r.job:r for r in db.execute(select(D).where(D.c.job.in_([j.id for j in dated])))} if dated and ready(db) else {}
    out = {}
    for j in dated:
        r = rows.get(j.id)
        out[j.id] = dict(deadline_timezone=r.timezone,closes_at=r.closes_at.astimezone(timezone.utc)) if r and r.day==j.deadline else dict(deadline_timezone=None,closes_at=closes(j.deadline))
    return out


def passed(db, job):
    return bool(job.deadline) and read(db,[job])[job.id]["closes_at"]<=now()


def save(db, job, chosen, given):
    """Keep the closing moment in step with the day. `given` says whether the request named a timezone.

    A new day without a timezone keeps the one chosen earlier for this job."""
    if given and chosen and not ready(db):
        if chosen==DEFAULT:
            return
        raise HTTPException(503,"Other deadline timezones are not available yet. The database update 0039_job_deadlines is pending.")
    if not ready(db):
        return
    db.flush()
    if not given:
        chosen = db.scalar(select(D.c.timezone).where(D.c.job==job.id))
    if not job.deadline or not chosen:
        db.execute(delete(D).where(D.c.job==job.id))
        return
    values = dict(day=job.deadline,timezone=chosen,closes_at=closes(job.deadline,chosen),updated=now())
    db.execute(upsert(D).values(job=job.id,**values).on_conflict_do_update(index_elements=["job"],set_=values))

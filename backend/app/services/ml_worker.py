"""Backend-only ML incident reconciliation and transactional SMTP outbox."""
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import os
import re
from threading import Event, Thread

from sqlalchemy import text

from app.database import SessionLocal
from app.services.ml_monitoring import monitor
from app.services.ml_preferences import read as preferences

log = logging.getLogger("recruito.ml")
POLL_SECONDS = 5
MAX_ATTEMPTS = 5


def mail_enabled():
    # Deliberately process-only opt-in. No queued backlog while disabled.
    return os.getenv("RECRUITO_ML_EMAIL", "off").lower() == "on"


def now():
    return datetime.now(timezone.utc)


def ready(db):
    return (db.get_bind().dialect.name == "postgresql" and
            db.scalar(text("SELECT to_regclass('public.ml_worker') IS NOT NULL")))


def key(alert):
    scope = [alert.get(k) for k in ("type","source","model","scenario","panel","version")]
    return hashlib.sha256(json.dumps(scope).encode()).hexdigest()


def enqueue(db, incident, alert, event, at):
    if (not mail_enabled() or alert["source"] not in ("live","reviewed")
            or not preferences(db).allows(alert,event)):
        return
    db.execute(text("""
        INSERT INTO ml_deliveries(incident, recipient, event, state, due)
        SELECT :incident, u.id, :event, 'queued', :at FROM users u
        WHERE u.role='admin' AND u.is_active AND u.deleted_at IS NULL
          AND (:event='opened' OR EXISTS (
              SELECT 1 FROM ml_deliveries d WHERE d.incident=:incident
                AND d.recipient=u.id AND d.event='opened' AND d.state='sent'))
        ON CONFLICT (incident, recipient, event) DO NOTHING
    """), dict(incident=incident,event=event,at=at))


def reconcile(db, signals, eligible, at):
    existing = {r.open_key:r for r in db.execute(text(
        "SELECT id,open_key,latest FROM ml_incidents WHERE open_key IS NOT NULL"))}
    for alert in {key(a):a for a in signals["alerts"]}.values():
        identity = key(alert)
        prior = existing.pop(identity,None)
        payload = json.dumps(alert,allow_nan=False)
        if prior:
            db.execute(text("""UPDATE ml_incidents SET observed=:at, latest=CAST(:data AS json)
                               WHERE id=:id"""),dict(id=prior.id,at=at,data=payload))
            continue
        incident = db.scalar(text("""
            INSERT INTO ml_incidents(open_key, initial, latest, opened, observed)
            VALUES (:key, CAST(:data AS json), CAST(:data AS json), :at, :at) RETURNING id
        """),dict(key=identity,data=payload,at=at))
        enqueue(db,incident,alert,"opened",at)
    for identity, prior in existing.items():
        # No evidence is not a recovery. Wait for the matching check to pass.
        if identity not in eligible:
            continue
        db.execute(text("UPDATE ml_incidents SET resolved=:at, open_key=NULL WHERE id=:id"),
                   dict(at=at,id=prior.id))
        db.execute(text("UPDATE ml_deliveries SET state='cancelled' WHERE incident=:id AND state='queued'"),
                   dict(id=prior.id))
        enqueue(db,prior.id,prior.latest,"resolved",at)


def scan():
    with SessionLocal.begin() as db:
        if not ready(db):
            return
        at = now()
        # A singleton row serializes concurrent API workers and gates scan frequency.
        worker = db.execute(text("SELECT checked FROM ml_worker WHERE id=1 FOR UPDATE SKIP LOCKED")).first()
        policy = preferences(db)
        if not worker or (worker.checked and at-worker.checked < timedelta(seconds=policy.interval_seconds)):
            return
        evaluated = []
        result = monitor(db, evaluated=evaluated, policy=policy, include_usage=False)
        eligible = {key(a) for a in evaluated if not result["skipped"] or a["source"]=="live"}
        reconcile(db,result["signals"],eligible,at)
        enabled = mail_enabled() and policy.any_email
        if not enabled:
            db.execute(text("UPDATE ml_deliveries SET state='cancelled' WHERE state='queued'"))
        db.execute(text("UPDATE ml_worker SET checked=:at,mail_enabled=:enabled WHERE id=1"),
                   dict(at=at,enabled=enabled))


def send_one():
    if not mail_enabled():
        return False
    from app.routes.auth_routes import send_email
    with SessionLocal.begin() as db:
        if not ready(db):
            return False
        row = db.execute(text("""
            SELECT d.id,d.event,d.attempts,d.incident,i.latest,u.email,u.role,u.is_active,u.deleted_at
            FROM ml_deliveries d JOIN ml_incidents i ON i.id=d.incident
            JOIN users u ON u.id=d.recipient
            WHERE d.state='queued' AND d.due<=:at
            ORDER BY d.due,d.id LIMIT 1 FOR UPDATE OF d SKIP LOCKED
        """),dict(at=now())).first()
        if not row:
            return False
        a = row.latest
        if (row.role!="admin" or not row.is_active or row.deleted_at is not None
                or not preferences(db).allows(a,row.event)
                or not re.fullmatch(r"[^\s,;<>@]+@[^\s,;<>@]+",row.email or "")):
            db.execute(text("UPDATE ml_deliveries SET state='cancelled' WHERE id=:id"),dict(id=row.id))
            return True
        subject = f"RecruitO ML incident #{row.incident} {row.event}"
        body = (f"{a['source'].title()} monitoring · {a['type']} · {a['model']} · {a['metric']}\n"
                f"Incident #{row.incident} was {row.event}.\n"
                "Open the RecruitO Admin Dashboard and select ML & fairness to review the evidence. "
                "No hiring decisions have been changed.")
        try:
            send_email(row.email,subject,body)
        except Exception:
            state = "failed" if row.attempts+1 >= MAX_ATTEMPTS else "queued"
        else:
            state = "sent"
        at = now()
        db.execute(text("""
            UPDATE ml_deliveries SET attempts=attempts+1,state=:state,due=:due,sent=:sent
            WHERE id=:id
        """),dict(id=row.id,state=state,due=at+timedelta(minutes=2**row.attempts),
                  sent=at if state=="sent" else None))
        return True


def history(db, page, size):
    if not ready(db):
        return dict(available=False,total=0,items=[])
    state = db.execute(text("SELECT checked,mail_enabled FROM ml_worker WHERE id=1")).one()
    total = db.scalar(text("SELECT count(*) FROM ml_incidents"))
    rows = db.execute(text("""
        SELECT id,initial,latest,opened,observed,resolved FROM ml_incidents
        ORDER BY id DESC LIMIT :size OFFSET :offset
    """), dict(size=size,offset=(page-1)*size)).mappings().all()
    items = {r["id"]:dict(r,deliveries={}) for r in rows}
    if items:
        for r in db.execute(text("""
            SELECT incident,state,count(*) AS n FROM ml_deliveries
            WHERE incident=ANY(:ids) GROUP BY incident,state
        """),dict(ids=list(items))):
            items[r.incident]["deliveries"][r.state]=r.n
    policy = preferences(db)
    return dict(available=True, checked=state.checked,
                healthy=bool(state.checked and now()-state.checked<timedelta(seconds=policy.interval_seconds*3)),
                enabled=mail_enabled() and policy.any_email,total=total,items=list(items.values()))


def loop(stop, task, delay):
    while not stop.is_set():
        try:
            more = task()
        except Exception as exc:
            log.warning("ML %s failed (%s). Retrying.",task.__name__,type(exc).__name__)
            more = False
        stop.wait(.1 if more else delay)


@asynccontextmanager
async def lifespan(app):
    stop = Event()
    threads = []
    if os.getenv("RECRUITO_ML_WORKER","on").lower() != "off":
        for task,delay in ((scan,POLL_SECONDS),(send_one,10)):
            thread=Thread(target=loop,args=(stop,task,delay),daemon=True,name="ml-"+task.__name__)
            thread.start()
            threads.append(thread)
    try:
        yield
    finally:
        stop.set()
        for thread in threads:
            await asyncio.to_thread(thread.join,35)

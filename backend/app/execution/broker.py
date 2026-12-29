"""Celery on Redis, used as a doorbell.

A message says "there is work of this class". It carries no code, no answers and no names. The worker then takes
the most deserving job from PostgreSQL. So a lost message costs a few seconds, a repeated one does nothing, and
priorities hold even for messages that were sent in another order. While Redis is away, workers look into
PostgreSQL themselves, only a few seconds later.
"""
from datetime import timedelta
import logging

from sqlalchemy import select, update

from app.database import SessionLocal
from app.execution import jobs, settings

O, J = jobs.O, jobs.J
log = logging.getLogger("recruito.execution")
PREFIX = "recruito:"
TASK = "recruito.execution.wake"


def make(url=None):
    from celery import Celery
    app = Celery("recruito",broker=url or settings.redis_url() or "redis://127.0.0.1:6380/0")
    app.conf.update(task_ignore_result=True,task_default_queue="practice",worker_prefetch_multiplier=1,task_acks_late=False,          # A lost message is harmless, a consumer that waits for a failed acknowledgement is not.
       
        broker_connection_retry_on_startup=True,broker_connection_timeout=2,task_serializer="json",accept_content=["json"],worker_hijack_root_logger=False,
        worker_send_task_events=False,worker_enable_remote_control=False,
        broker_transport_options=dict(global_keyprefix=PREFIX,visibility_timeout=600,socket_timeout=5,socket_connect_timeout=2,max_retries=1,queue_order_strategy="priority"))
    return app


class Broker:
    def __init__(self, url=None):
        import redis
        self.url = url or settings.redis_url()
        self.app = make(self.url)
        self.redis = redis.Redis.from_url(self.url,socket_timeout=2,socket_connect_timeout=2)
        self.up = None
        # Without an external background worker, the API takes those jobs itself and nobody would hear the bell.
        self.classes = ("official","practice")+(("background",) if settings.number("RECRUITO_BACKGROUND_EXTERNAL",0,0,1) else ())

    def note(self, up):
        if up!=self.up:
            log.warning("Redis is %s","available" if up else "unavailable. Accepted work stays in PostgreSQL")
        self.up = up

    def ring(self, klass, correlation=None):
        return self.app.send_task(TASK,kwargs=dict(klass=klass),queue=klass,retry=False,headers=dict(correlation=correlation) if correlation else None)

    def ping(self):
        try:
            self.note(bool(self.redis.ping()))
        except Exception:
            self.note(False)
        return self.up

    def dispatch(self, most=100):
        """Send due outbox rows. If the process dies between sending and committing, the row is sent again."""
        sent = 0
        with SessionLocal.begin() as db:
            if not jobs.ready(db):
                return 0
            rows = db.execute(select(O,J.c.correlation,J.c.status,J.c.user_id,J.c.uid,J.c.klass).join(J,J.c.id==O.c.job).where(O.c.sent.is_(None),O.c.due<=jobs.now()).order_by(O.c.due).limit(most).with_for_update(of=O,skip_locked=True)).all()
            for row in rows:
                try:
                    if row.queue in self.classes:
                        self.ring(row.queue,row.correlation)
                except Exception as exc:
                    self.note(False)
                    db.execute(update(O).where(O.c.job==row.job).values(attempts=O.c.attempts+1,due=jobs.now()+timedelta(seconds=jobs.backoff(min(row.attempts+1,4),1,30))))
                    log.warning("Dispatch failed (%s)",type(exc).__name__)
                    break
                self.note(True)
                db.execute(update(O).where(O.c.job==row.job).values(sent=jobs.now()))
                sent += 1
                # Only a job that is still waiting becomes queued. The worker may already have it.
                job = db.execute(select(J).where(J.c.id==row.job).with_for_update(skip_locked=True)).first()
                if job and job.status in ("created","retry_pending"):
                    jobs.shift(db,job,"queued","sent",queued=jobs.now())
        return sent

    def depth(self, klass):
        return int(self.redis.llen(PREFIX+klass))

    def reconcile(self):
        """Ring again for work that waits although no message is left, for example after Redis lost its data."""
        with SessionLocal() as db:
            waiting = jobs.waiting(db,self.classes,older=5)
        try:
            for klass,n in waiting.items():
                for _ in range(min(20,n-self.depth(klass))):
                    self.ring(klass)
            self.note(True)
        except Exception:
            self.note(False)

"""Runs jobs. The same engine works inside the API (local mode) and inside a separate worker process."""
from datetime import timedelta
import logging
from pathlib import Path
from threading import Condition, Event, Lock, Semaphore, Thread
import time
from uuid import uuid4

from sqlalchemy import delete, insert, or_, select, text, update
from sqlalchemy.exc import DBAPIError

from app.database import SessionLocal
from app.execution import jobs, kinds, settings
from app.services import attempts, code_executor

J, W = jobs.J, jobs.W
log = logging.getLogger("recruito.execution")
KEEP_RUNS, KEEP_CODE = timedelta(days=1), timedelta(days=90)


class Lease:
    """One running job in this process."""
    def __init__(self, row, budget):
        self.row, self.end, self.stopped = row, time.monotonic()+budget, None

    def check(self):
        if self.stopped:
            raise jobs.Stop(self.stopped)
        if time.monotonic()>self.end:
            raise kinds.Fault("timeout")

    def step(self, stage, done=0, total=0):
        self.check()
        with SessionLocal.begin() as db:
            n = db.execute(update(J).where(J.c.id==self.row.id,J.c.lease==self.row.lease,J.c.status=="running").values(stage=stage,done=done,total=total,leased_until=jobs.now()+timedelta(seconds=settings.LEASE))).rowcount
            if n:
                jobs.announce(db,self.row.user_id,self.row.uid,self.row.klass,"running")
        if not n:
            raise jobs.Stop("lost")


class Engine:
    def __init__(self, kind, classes, slots, name=None):
        self.id, self.kind, self.classes, self.slots = str(uuid4()), kind, tuple(classes), slots
        self.name = name or f"{settings.host()}/{kind}"
        self.code = any(c!="background" for c in self.classes)
        self.docker, self.leases, self.lock, self.stop, self.threads = False, {}, Lock(), Event(), []
        self.waiters, self.signals, self.free = Condition(), 0, Semaphore(slots)

    # --- presence ---------------------------------------------------------------------------------------------------------------------
    def probe(self):
        """A worker that cannot reach Docker takes no code, so an outage does not use up attempts."""
        if not self.code:
            return
        try:
            code_executor.prepare_code_runner()
            ok = True
        except code_executor.SandboxUnavailableError:
            ok = False
        if ok!=self.docker:
            log.warning("Code runner is %s","available" if ok else "unavailable")
        self.docker = ok

    def register(self):
        self.probe()
        with SessionLocal.begin() as db:
            if not jobs.ready(db):
                return False
            db.execute(insert(W).values(id=self.id,name=self.name,kind=self.kind,classes=",".join(self.classes),slots=self.slots,docker=self.docker,version=settings.VERSION))
        return True

    def beat(self):
        """Report as alive, extend the leases of running jobs, and notice the ones that were taken away."""
        with self.lock:
            held = dict(self.leases)
        with SessionLocal.begin() as db:
            if not db.execute(update(W).where(W.c.id==self.id).values(beat=jobs.now(),docker=self.docker,stopped=None)).rowcount:
                db.execute(insert(W).values(id=self.id,name=self.name,kind=self.kind,classes=",".join(self.classes),slots=self.slots,docker=self.docker,version=settings.VERSION))
            if held:
                rows = {r.id:r for r in db.execute(update(J).where(J.c.id.in_(list(held)),J.c.status=="running",J.c.worker==self.id).values(leased_until=jobs.now()+timedelta(seconds=settings.LEASE)).returning(J.c.id,J.c.lease,J.c.current,J.c.scope))}
        if settings.ALIVE:
            Path(settings.ALIVE).touch()          # For the health check of the container.
        for jid,lease in held.items():
            r = rows.get(jid)
            if not r or r.lease!=lease.row.lease:
                lease.stopped = "lost"
            elif r.scope and not r.current:
                lease.stopped = "superseded"

    def pulse(self):
        n = 0
        while not self.stop.wait(settings.BEAT):
            n += 1
            try:
                if n%(1 if not self.docker else 4)==0:
                    self.probe()
                self.beat()
            except Exception as exc:          # The database is away. The leases run out by themselves if this lasts.
                log.warning("Heartbeat failed (%s)",type(exc).__name__)

    # --- work -------------------------------------------------------------------------------------------------------------------------
    def take(self, message=None):
        if self.code and not self.docker or self.stop.is_set():
            return None
        with SessionLocal.begin() as db:
            return jobs.claim(db,self.id,self.classes,message)

    def run_one(self, message=None):
        """Take and finish one job. False when there was none, or no free slot in this worker."""
        if not self.free.acquire(blocking=False):
            return False
        try:
            return self.work(message)
        finally:
            self.free.release()

    def work(self, message):
        row = self.take(message)
        if row is None:
            return False
        lease = Lease(row,900 if row.kind=="ai_generation" else 90)
        with self.lock:
            self.leases[row.id] = lease
        extra = dict(correlation=row.correlation,job=row.uid,kind=row.kind,attempt=row.attempts)
        log.info("Job started",extra=extra)
        t = time.monotonic()
        error, transient, result = None, True, None
        try:
            spec = kinds.load(row)
            lease.end += len(spec.get("cases",()))*(spec.get("limit",0)+6)
            result = kinds.run(row,spec,lease.step)
            lease.check()
        except jobs.Stop as exc:
            error = str(exc)
        except kinds.Fault as exc:
            error, transient = exc.category,exc.transient
        except DBAPIError:
            error = "database"
        except Exception as exc:          # Code and answers may be in the message, so only the type is logged.
            log.warning("Job failed (%s)",type(exc).__name__,extra=extra)
            error = "internal"
        try:
            outcome = self.settle(row,result,error,transient)
        finally:
            with self.lock:
                self.leases.pop(row.id,None)
        if error=="sandbox":
            self.docker = False          # The next probe decides. Until then other workers take over.
        log.info("Job %s",outcome,extra=dict(extra,ms=int((time.monotonic()-t)*1000)))
        return True

    def settle(self, row, result, error, transient):
        """Write the end of this attempt. A short database outage is waited out: the lease is what decides."""
        for wait in (0,.5,1,2,4,8,None):
            try:
                with SessionLocal.begin() as db:
                    return conclude(db,row,result,error,transient)
            except DBAPIError as exc:
                if wait is None:
                    log.warning("Result not stored (%s). The job will run again.",type(exc).__name__)
                    return "unstored"
                time.sleep(wait)

    # --- threads ----------------------------------------------------------------------------------------------------------------------
    def wake(self, n=1):
        with self.waiters:
            self.signals = min(self.signals+n,self.slots)
            self.waiters.notify(n)

    def loop(self):
        while not self.stop.is_set():
            self.drain()
            with self.waiters:
                if not self.signals and not self.stop.is_set():
                    self.waiters.wait(3)
                self.signals = max(0,self.signals-1)

    def drain(self):
        try:
            while self.run_one():
                pass
        except Exception as exc:
            log.warning("Worker thread failed (%s)",type(exc).__name__)

    def rescue(self):
        """With a broker: take work that waits although a slot is free, because Redis is away or lost the message."""
        while not self.stop.wait(3):
            if len(self.leases)>=self.slots or self.code and not self.docker:
                continue
            try:
                with SessionLocal() as db:
                    late = sum(jobs.waiting(db,self.classes,older=6).values())
            except DBAPIError:
                continue
            for _ in range(min(late,self.slots-len(self.leases))):
                Thread(target=self.drain,name="execution-rescue",daemon=True).start()

    def start(self, pull=True):
        """`pull`: own threads look for work. Otherwise a broker calls `run_one`."""
        self.probe()
        self.beat()
        self.threads = [Thread(target=self.pulse,name="execution-beat",daemon=True)]
        if not pull:
            self.threads.append(Thread(target=self.rescue,name="execution-rescue",daemon=True))
        else:
            self.threads += [Thread(target=self.loop,name=f"execution-{i}",daemon=True) for i in range(self.slots)]
        for t in self.threads:
            t.start()
        return self

    def close(self, wait=60):
        """Finish running jobs, take no new ones, then say goodbye."""
        self.stop.set()
        with self.waiters:
            self.waiters.notify_all()
        end = time.monotonic()+wait
        while self.leases and time.monotonic()<end:
            time.sleep(.1)
        for t in self.threads:
            t.join(max(.1,end-time.monotonic()))
        try:
            with SessionLocal.begin() as db:
                db.execute(update(W).where(W.c.id==self.id).values(stopped=jobs.now()))
        except DBAPIError:
            pass


def conclude(db, row, result, error, transient=True):
    owner = kinds.lock(db,row)
    held = jobs.mine(db,row.id,row.lease)
    if held is None:
        db.execute(update(jobs.A).where(jobs.A.c.job==row.id,jobs.A.c.number==row.attempts,jobs.A.c.finished.is_(None)).values(finished=jobs.now(),outcome="discarded"))
        return "discarded"
    if error=="lost":
        error = "worker_lost"          # The lease is still ours after all. Repeat the work, never drop it.
    if error=="superseded" and not held.current:
        jobs.closed(db,held,"stopped",error)
        jobs.shift(db,held,"cancelled","superseded",stage=None)
        kinds.settled(db,held)
        return "cancelled"
    if error:
        to = jobs.fault(db,held,error,transient)
        if to in jobs.UNRESOLVED:
            kinds.unresolved(db,held)
        if to!="retry_pending":
            kinds.settled(db,held)
        return to
    outcome, private = kinds.save(db,held,result,owner)
    ms = jobs.closed(db,held,outcome)
    jobs.shift(db,held,"succeeded",outcome,outcome=outcome,result=private,run_ms=ms,stage=None,done=held.total)
    db.flush()
    kinds.settled(db,held)
    return "succeeded"


def reclaim(db):
    """Take jobs back from workers that stopped reporting."""
    found = jobs.lost(db)
    for row in found:
        to = jobs.fault(db,row,"worker_lost")
        if to in jobs.UNRESOLVED:
            kinds.unresolved(db,row)
    return len(found)


def tidy(db):
    """Retention. Results of public runs last a day. Official submissions and their history stay."""
    old = select(J.c.id).where(J.c.kind.in_(("practice_run","assessment_sample")),J.c.finished<jobs.now()-KEEP_RUNS).order_by(J.c.id).limit(500)
    n = db.execute(delete(J).where(J.c.id.in_(old))).rowcount
    spare = select(J.c.id).where(J.c.finished<jobs.now()-KEEP_CODE,J.c.code.isnot(None),or_(~J.c.current,J.c.status=="succeeded")).limit(500)
    n += db.execute(update(J).where(J.c.id.in_(spare)).values(code=None)).rowcount
    return n+db.execute(delete(W).where(W.c.beat<jobs.now()-timedelta(days=7))).rowcount


class Steward:
    """Housekeeping: tells the broker about work, takes work back from dead workers, finishes closed attempts.

    It runs in the API and in every worker. An advisory lock lets one of them do the timed part at a time.
    """
    def __init__(self, broker=None, sandboxes=False):
        self.broker, self.sandboxes, self.stop, self.kicked = broker, sandboxes, Event(), Event()
        self.thread = Thread(target=self.loop,name="execution-steward",daemon=True)

    def kick(self):
        self.kicked.set()

    def loop(self):
        timed = tidied = swept = float("-inf")
        while not self.stop.is_set():
            try:
                if self.broker:
                    self.broker.dispatch()
                if time.monotonic()-timed>=min(5,settings.LEASE/2):
                    timed = time.monotonic()
                    late = timed-tidied>3600
                    self.upkeep(late)
                    tidied = timed if late else tidied
                if self.sandboxes and time.monotonic()-swept>300:
                    swept = time.monotonic()
                    code_executor.sweep_sandboxes()
            except Exception as exc:
                log.warning("Execution upkeep failed (%s)",type(exc).__name__)
                self.stop.wait(1)
            self.kicked.wait(1)
            self.kicked.clear()

    def upkeep(self, hourly=False):
        with SessionLocal.begin() as db:
            if not jobs.ready(db) or not db.scalar(text("select pg_try_advisory_xact_lock(:n)"),dict(n=jobs.STEWARD)):
                return
            reclaim(db)
        with SessionLocal.begin() as db:
            attempts.overdue(db)
        if hourly:
            with SessionLocal.begin() as db:
                tidy(db)
        if self.broker:
            self.broker.reconcile()

    def start(self):
        self.thread.start()
        return self

    def close(self):
        self.stop.set()
        self.kicked.set()
        self.thread.join(10)

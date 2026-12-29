"""The job state machine. Every change of state goes through `shift`, in one transaction with its history.

created -> queued -> running -> succeeded
                       |-> retry_pending -> running            transient fault
                       |-> failed | timed_out | dead_lettered  unresolved, an administrator can retry
created, queued, retry_pending, running -> cancelled           replaced by a newer submission, or cancelled

`succeeded` means that the code was graded, whatever the verdict. A wrong answer is never a failed job, and a
failed job is never a wrong answer.
"""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import random
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import bindparam, delete, func, insert, inspect, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert as upsert

from app.execution import settings
from app.models import execution_tables as T

J, A, E, O, W, C = (T[k] for k in ("jobs","attempts","events","outbox","workers","closings"))
WAITING = ("created","queued","retry_pending")
OPEN = (*WAITING,"running")
UNRESOLVED = ("failed","timed_out","dead_lettered")
DONE = ("succeeded","cancelled",*UNRESOLVED)
NEXT = dict(created=("queued","running","cancelled"),queued=("running","cancelled"),retry_pending=("queued","running","cancelled"),
    running=("succeeded","failed","timed_out","dead_lettered","retry_pending","cancelled"),
    failed=("retry_pending","cancelled"),timed_out=("retry_pending","cancelled"),dead_lettered=("retry_pending","cancelled"),succeeded=(),cancelled=())
GRADED = ("assessment_answer","practice_submit")
# klass, seconds a job of this kind may be overtaken by, attempts
KIND = dict(assessment_answer=("official",0,6),assessment_sample=("official",20,3),practice_run=("practice",30,2),practice_submit=("practice",45,4),ai_generation=("background",0,2))
SAME_PERSON, SAME_COMPANY = 15, 3
CLAIM, STEWARD = 7204401, 7204402          # Advisory lock numbers.
CHANNEL = "recruito_execution"
_ready = set()


class Stop(Exception):
    """The job was cancelled, replaced or taken over. Its result must not be written."""


def now():
    return datetime.now(timezone.utc)


def ready(db):
    """False while the migration is pending. Grading then stays synchronous, as before."""
    try:
        engine = id(db.get_bind().engine)
        if engine not in _ready and db.get_bind().dialect.name=="postgresql" and inspect(db.connection()).has_table("execution_actions"):
            _ready.add(engine)
    except (AttributeError,TypeError):
        return False
    return engine in _ready


def announce(db, user, uid, klass, status):
    """Delivered by PostgreSQL when, and only when, the transaction commits."""
    db.execute(text("select pg_notify(:c,:p)"),dict(c=CHANNEL,p=f"{user}:{uid}:{klass}:{status}"))


def shift(db, row, to, reason=None, **values):
    """Move a job that the caller has locked. An impossible move is a programming error and is never written."""
    if to not in NEXT[row.status]:
        raise ValueError(f"{row.status} cannot become {to}")
    if to in DONE:
        values.setdefault("finished",now())
    if to!="running":
        values.update(lease=None,leased_until=None)
    done = db.execute(update(J).where(J.c.id==row.id,J.c.status==row.status).values(status=to,**values)).rowcount
    if done!=1:
        raise ValueError("The job was not locked")
    db.execute(insert(E).values(job=row.id,before=row.status,after=to,reason=reason))
    announce(db,row.user_id,row.uid,row.klass,to)
    if to in DONE:
        db.execute(delete(O).where(O.c.job==row.id))


def publish_later(db, row_id, klass, due=None):
    """Write the outbox row in the transaction that makes the job claimable."""
    values = dict(queue=klass,due=due or now(),attempts=0,sent=None)
    db.execute(upsert(O).values(job=row_id,**values).on_conflict_do_update(index_elements=["job"],set_=values))


def digest(kind, scope, language, code):
    return sha256(json.dumps([kind,scope,language,code]).encode()).hexdigest()


def replace(db, scope, before=None):
    """Older work of this scope no longer counts. The caller holds the attempt's row lock."""
    rows = db.execute(select(J).where(J.c.scope==scope,J.c.current).with_for_update()).all()
    for row in rows:
        db.execute(update(J).where(J.c.id==row.id).values(current=False))
        if row.status in WAITING:
            shift(db,row,"cancelled","superseded")
        elif row.status in UNRESOLVED and not row.resolution:
            db.execute(update(J).where(J.c.id==row.id).values(resolution="superseded"))
    return len(rows)


def newer(db, scope, since):
    return db.scalar(select(J.c.id).where(J.c.scope==scope,J.c.current,J.c.accepted>since)) is not None


def accept(db, kind, user_id, *, scope, language=None, code=None, context=None, key=None, correlation=None, accepted=None, **owner):
    """Create the job inside the caller's transaction. Returns (row, created).

    The caller has locked the attempt, so two requests for one question are handled one after the other. A
    repeated key returns the first job. The same key with other code is refused.
    """
    mark = digest(kind,scope,language,code)
    if key:
        old = db.execute(select(J).where(J.c.user_id==user_id,J.c.key==key)).first()
        if old:
            if old.digest!=mark:
                raise HTTPException(409,"This request key was already used for a different submission.")
            return old,False
    klass, allowance, most = KIND[kind]
    if scope:
        replace(db,scope)
    row = db.execute(insert(J).values(uid=str(uuid4()),kind=kind,klass=klass,user_id=user_id,scope=scope,language=language,code=code,digest=mark,context=context,key=key,
        correlation=correlation or uuid4().hex,allowance=allowance,most=most,accepted=accepted or now(),**owner).returning(J)).first()
    db.execute(insert(E).values(job=row.id,after="created"))
    publish_later(db,row.id,klass)
    announce(db,user_id,row.uid,klass,"created")
    return row,True


def busy(db):
    """Backpressure for practice. Official submissions are always accepted: at most one waits per question."""
    n = db.scalar(select(func.count()).select_from(J).where(J.c.status.in_(WAITING),J.c.klass=="practice"))
    if n>=settings.WAITING_MOST:
        raise HTTPException(503,"Practice runs are very busy right now. Your code is still in the editor. Try again in a minute.",headers={"Retry-After":"60"})


def alive(db, klass=None):
    """Workers that reported within the last lease. For code they must also reach Docker."""
    q = select(W).where(W.c.stopped.is_(None),W.c.beat>now()-timedelta(seconds=max(15,settings.LEASE)))
    return [w for w in db.execute(q) if not klass or klass in w.classes.split(",") and (w.docker or klass=="background")]


PICK = text("""
select j.id from execution_jobs j
left join (select user_id, count(*) n from execution_jobs where status='running' group by user_id) u on u.user_id=j.user_id
left join (select company, count(*) n from execution_jobs where status='running' and company is not null group by company) c on c.company=j.company
where j.status in ('created','queued','retry_pending') and j.klass in :classes and j.due<=now()
order by j.accepted + make_interval(secs => j.allowance + :person*coalesce(u.n,0) + :company*coalesce(c.n,0)), j.id
limit 1 for update of j skip locked""").bindparams(bindparam("classes",expanding=True))


def claim(db, worker, classes, message=None):
    """Take the most deserving job, or None. Claims run one after the other, so the counts they use are exact.

    Each job has a virtual deadline: the time it was accepted, plus the allowance of its kind, plus a penalty for
    work its owner already has running. A practice run therefore waits for at most 30 seconds of newer official
    work, and nobody can fill every slot while others wait.
    """
    db.execute(text("select pg_advisory_xact_lock(:n)"),dict(n=CLAIM))
    classes = list(classes)
    if "practice" in classes and "official" in classes:
        # While assessments are running, one slot stays free for them.
        exam = db.scalar(select(func.count()).select_from(select(J.c.id).where(J.c.klass=="official",or_(J.c.status.in_(OPEN),J.c.finished>now()-timedelta(seconds=120))).limit(1).subquery()))
        if exam:
            slots = sum(w.slots for w in alive(db,"practice"))
            if slots>1 and db.scalar(select(func.count()).select_from(J).where(J.c.status=="running",J.c.klass=="practice"))>=slots-1:
                classes.remove("practice")
    jid = db.scalar(PICK,dict(classes=classes,person=SAME_PERSON,company=SAME_COMPANY))
    if jid is None:
        return None
    row = db.execute(select(J).where(J.c.id==jid)).first()
    lease = str(uuid4())
    shift(db,row,"running",lease=lease,leased_until=now()+timedelta(seconds=settings.LEASE),worker=worker,attempts=row.attempts+1,started=row.started or now(),stage="preparing",done=0,error=None)
    db.execute(insert(A).values(job=jid,number=row.attempts+1,worker=worker,lease=lease,message=message))
    return db.execute(select(J).where(J.c.id==jid)).first()


def mine(db, jid, lease):
    """Lock the job if this lease still holds it. A worker that lost its lease gets None and writes nothing."""
    row = db.execute(select(J).where(J.c.id==jid).with_for_update()).first()
    return row if row and row.status=="running" and row.lease==lease else None


def closed(db, row, outcome, error=None):
    began = db.scalar(select(A.c.started).where(A.c.job==row.id,A.c.number==row.attempts))
    ms = int((now()-began).total_seconds()*1000) if began else None
    db.execute(update(A).where(A.c.job==row.id,A.c.number==row.attempts).values(finished=now(),outcome=outcome,error=error,run_ms=ms))
    return ms


def backoff(attempt, base=5, most=300):
    """5, 15, 45, 135, 300 seconds, each spread by a fifth so that retries do not arrive together."""
    return min(most,base*3**(attempt-1))*random.uniform(.8,1.2)


def fault(db, row, error, transient=True):
    """The infrastructure failed, not the candidate. Try again later, or keep the job for a person to resolve."""
    closed(db,row,"error",error)
    if row.scope and not row.current:
        shift(db,row,"cancelled","superseded",error=error)
        return "cancelled"
    if transient and row.attempts<row.most:
        due = now()+timedelta(seconds=backoff(row.attempts))
        shift(db,row,"retry_pending",error,error=error,due=due,stage=None)
        publish_later(db,row.id,row.klass,due)
        return "retry_pending"
    to = "failed" if not transient else "timed_out" if error=="timeout" else "dead_lettered"
    shift(db,row,to,error,error=error,stage=None)
    return to


def reopen(db, row, actor=None, reason="retried"):
    """A person starts an unresolved job again, with new attempts. Its history stays."""
    due = now()
    shift(db,row,"retry_pending",reason,most=row.attempts+KIND[row.kind][2],due=due,finished=None,error=None,resolution=None)
    publish_later(db,row.id,row.klass,due)


def lost(db, most=50):
    """Running jobs whose lease ran out. The worker died, or lost the database."""
    return db.execute(select(J).where(J.c.status=="running",J.c.leased_until<now()).order_by(J.c.leased_until).limit(most).with_for_update(skip_locked=True)).all()


def waiting(db, classes, older=0):
    q = select(J.c.klass,func.count()).where(J.c.status.in_(WAITING),J.c.klass.in_(classes),J.c.due<=now()-timedelta(seconds=older)).group_by(J.c.klass)
    return dict(db.execute(q).all())


def purge(db, user):
    """The account is closed. Practice work goes. Official answers follow the rules of the assessment, so only the second copy of their code goes."""
    db.execute(delete(J).where(J.c.user_id==user,J.c.kind!="assessment_answer"))
    db.execute(update(J).where(J.c.user_id==user,J.c.status.in_(("succeeded","cancelled"))).values(code=None))

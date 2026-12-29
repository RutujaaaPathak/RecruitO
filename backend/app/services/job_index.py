"""Keeps derived job facts in step with the listings. The database computes the digest, so any change is noticed."""
from sqlalchemy import insert, inspect, select, text as sql, update
from sqlalchemy.dialects.postgresql import insert as upsert

from app import models as m
from app.models import discovery_tables as T
from app.services import job_fields, resume_retriever
from app.services.roadmap import now

D, I = T["details"], T["index"]
VERSION = "job-index-1"
_ready = set()
CURRENT = f"""md5(row('{VERSION}',j.title,j.location,j.type,j.experience,j.salary,j.skills::text,j.description,
    (select row(d.*)::text from discovery_job_details d where d.job=j.id))::text)"""


def ready(db):
    """False while the migration is pending. The existing listings then work as before."""
    try:
        engine = id(db.get_bind().engine)
        if engine not in _ready and inspect(db.connection()).has_table("discovery_feeds"):
            _ready.add(engine)
    except AttributeError:      # A stand-in session without a real database.
        return False
    return engine in _ready


def facts(job, details=None):
    return job_fields.read(job.title,job.location,job.type,job.experience,job.salary,job.skills or [],job.description,details)


def stated(db, ids):
    return {r["job"]:{k:r[k] for k in job_fields.FACTS} for r in db.execute(select(D).where(D.c.job.in_(ids))).mappings()} if ids else {}


def public(db, ids):
    return {r["job"]:job_fields.public(r) for r in db.execute(select(I).where(I.c.job.in_(ids))).mappings()} if ids else {}


def save_details(db, jid, values):
    """Store what the employer entered. An empty set of fields removes the row."""
    values = {k:values.get(k) for k in job_fields.FACTS}
    if all(v is None for v in values.values()):
        db.execute(D.delete().where(D.c.job==jid))
    else:
        db.execute(upsert(D).values(job=jid,**values,updated=now()).on_conflict_do_update(index_elements=["job"],set_=dict(values,updated=now())))


def refresh(db, ids):
    """Recompute the given jobs without the language model. The worker adds the embedding later."""
    if not ids:
        return
    given = stated(db,ids)
    digests = dict(db.execute(sql(f"select j.id,{CURRENT} from jobs j where j.id = any(:ids)"),dict(ids=list(ids))).all())
    for job in db.query(m.Job).filter(m.Job.id.in_(ids)):
        f = facts(job,given.get(job.id))
        values = {k:f[k] for k in (*job_fields.FACTS,"monthly_min","monthly_max","places","skills","requirements","sources","notes","document")}
        old = I.c.document==values["document"]
        kept = sql("case when discovery_job_index.document = excluded.document then discovery_job_index.embedding end")
        db.execute(upsert(I).values(job=job.id,digest=digests[job.id],**values,updated=now()).on_conflict_do_update(index_elements=["job"],
            set_=dict(values,digest=digests[job.id],embedding=kept,updated=now())))


def missing(db, most=200):
    """Jobs that were never indexed. Cheap enough for every request."""
    return list(db.scalars(select(m.Job.id).where(m.Job.status==m.JobStatusEnum.open,~select(I.c.job).where(I.c.job==m.Job.id).exists()).order_by(m.Job.id.desc()).limit(most)))


def stale(db, most=200):
    return [r[0] for r in db.execute(sql(f"""select j.id from jobs j left join discovery_job_index i on i.job=j.id
        where i.job is null or i.digest<>{CURRENT} order by (j.status='open') desc, j.id desc limit :most"""),dict(most=most))]


def embed(db, most=64):
    """Add missing embeddings. Returns how many, 0 when none are due or the model is unavailable."""
    rows = db.execute(select(I.c.job,I.c.document,I.c.digest).where(I.c.embedding.is_(None),I.c.document!="").order_by(I.c.job.desc()).limit(most)).all()
    model = resume_retriever.get_model() if rows else None
    found = resume_retriever.embed_texts(model,[r.document for r in rows]) if model is not None else None
    for r,v in zip(rows,found or []):
        # Only if the text is still the one that was embedded.
        db.execute(update(I).where(I.c.job==r.job,I.c.digest==r.digest).values(embedding=v,updated=now()))
    return len(rows) if found else 0


def sync(db):
    """One worker step: bring stale jobs up to date, then embed."""
    ids = stale(db)
    refresh(db,ids)
    db.commit()
    done = embed(db)
    db.commit()
    return len(ids)+done

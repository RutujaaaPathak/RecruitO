"""Resume versions. Every save adds a revision, so earlier wording can always be restored."""
from datetime import timezone
from hashlib import sha256
import json
import logging
import os

from fastapi import HTTPException
from sqlalchemy import delete, func, insert, inspect, null, select, text as sql, update
from sqlalchemy.dialects.postgresql import insert as upsert

from app import models as m
from app.models import resume_tables as T
from app.services import job_requirements, resume_match, resume_quality, resume_structure as structure
from app.services.roadmap import now

V, R, G, Q, S = T["versions"], T["revisions"], T["targets"], T["requirements"], T["snapshots"]
MOST = 40           # Versions per candidate.
_ready = set()


def ready(db):
    """False while the migration is pending. Uploads and applications then work as before."""
    try:
        engine = id(db.get_bind().engine)
        if engine not in _ready and inspect(db.connection()).has_table("application_snapshots"):
            _ready.add(engine)
    except AttributeError:      # A stand-in session without a real database.
        return False
    return engine in _ready


def utc(value):
    """Older tables store UTC without saying so."""
    return value.replace(tzinfo=timezone.utc) if value and value.tzinfo is None else value


def lock(db, uid):
    db.execute(sql("select pg_advisory_xact_lock(37, :uid)"),dict(uid=uid))


def digest(content, text):
    return sha256((json.dumps(content,sort_keys=True)+"\x1f"+text).encode()).hexdigest()


def owned(db, uid, vid, write=False):
    query = select(V).where(V.c.id==vid,V.c.user_id==uid)
    row = db.execute(query.with_for_update() if write else query).first()
    if not row:
        raise HTTPException(404,"Resume version not found")
    return row


def revision(db, version, number=None):
    row = db.execute(select(R).where(R.c.version==version.id,R.c.number==(number or version.current))).first()
    if not row:
        raise HTTPException(404,"That earlier version was not found")
    return row


def unique_name(db, uid, name):
    name = " ".join(name.split())[:100] or "Resume"
    taken = set(db.scalars(select(V.c.name).where(V.c.user_id==uid)))
    if name not in taken:
        return name
    return next(f"{name[:92]} ({n})" for n in range(2,1000) if f"{name[:92]} ({n})" not in taken)


def create(db, uid, name, origin, content, text=None, reason="Created", issues=(), default=None, **links):
    """The caller holds the candidate's lock and commits."""
    if db.scalar(select(func.count()).select_from(V).where(V.c.user_id==uid))>=MOST:
        raise HTTPException(409,f"You can keep {MOST} resume versions. Delete one you no longer need.")
    content = structure.Content.model_validate(content).model_dump()
    text = structure.text(content) if text is None else text
    if default is None:
        default = not db.scalar(select(V.c.id).where(V.c.user_id==uid,V.c.is_default))
    if default:
        db.execute(update(V).where(V.c.user_id==uid,V.c.is_default).values(is_default=False))
    vid = db.execute(insert(V).values(user_id=uid,name=unique_name(db,uid,name),origin=origin,is_default=default,**links).returning(V.c.id)).scalar()
    db.execute(insert(R).values(version=vid,number=1,content=content,text=text,digest=digest(content,text),reason=reason,issues=list(issues)))
    return vid


def save(db, uid, vid, content, number, reason="Edited"):
    """Add a revision. `number` is the one the editor started from, so parallel edits cannot overwrite each other."""
    v = owned(db,uid,vid,True)
    if v.status!="active":
        raise HTTPException(409,"Restore this version before editing it")
    if v.current!=number:
        raise HTTPException(409,"This resume was changed elsewhere. Reload it before saving.")
    content = structure.Content.model_validate(content).model_dump()
    old = revision(db,v)
    if old.content==content:
        return v.current
    if v.current>=300:
        raise HTTPException(409,"This version has 300 saved edits. Duplicate it to continue.")
    text = structure.text(content)
    db.execute(insert(R).values(version=vid,number=number+1,content=content,text=text,digest=digest(content,text),reason=reason[:200],issues=[]))
    db.execute(update(V).where(V.c.id==vid).values(current=number+1,updated=now()))
    return number+1


def restore(db, uid, vid, number, current):
    v = owned(db,uid,vid,True)
    old = revision(db,v,number)
    if v.current!=current or v.status!="active":
        raise HTTPException(409,"This resume was changed elsewhere. Reload it first.")
    if number==v.current:
        return v.current
    # The original wording and parsing result come back exactly, as a new revision.
    db.execute(insert(R).values(version=vid,number=current+1,content=old.content,text=old.text,digest=old.digest,reason=f"Restored edit {number}",issues=old.issues))
    db.execute(update(V).where(V.c.id==vid).values(current=current+1,updated=now()))
    return current+1


# Uploads --------------------------------------------------------------------

def structured(resume, data=None):
    """(content, issues) of an uploaded file. The parser's own text stays the matching text."""
    if data is None and resume.stored_path and os.path.isfile(resume.stored_path):
        try:
            with open(resume.stored_path,"rb") as f:
                data = f.read(5*1024*1024+1)
        except OSError:
            data = None
    source, issues = structure.read(data,resume.extension or "",resume.parsed_text or "") if data else (resume.parsed_text or "",[])
    content = structure.parse(source)
    share,lost = structure.coverage(source,content)
    if lost and share<.98:
        issues.append(f"{len(lost)} words could not be placed in a section, for example: {', '.join(lost[:6])}. Compare with your original.")
    return content,issues


def adopt(db, uid, resume, data=None, name=None, default=None):
    """Give one upload a version. Safe to repeat."""
    if db.scalar(select(V.c.id).where(V.c.resume==resume.id)):
        return None
    if not (resume.parsed_text or "").strip():
        return None
    content,issues = structured(resume,data)
    label = name or (resume.original_filename or "Resume").rsplit(".",1)[0]
    return create(db,uid,label,"upload",content,text=resume.parsed_text,reason="Uploaded",issues=issues,default=default,resume=resume.id,created=utc(resume.uploaded_at),updated=utc(resume.uploaded_at))


def adopt_all(db, uid):
    """Earlier uploads become versions the first time the workspace opens. The files are not changed."""
    known = select(V.c.resume).where(V.c.user_id==uid,V.c.resume.is_not(None))
    rows = db.query(m.Resume).filter(m.Resume.user_id==uid,m.Resume.id.not_in(known)).order_by(m.Resume.uploaded_at,m.Resume.id).all()
    if not rows:
        return
    lock(db,uid)
    latest = rows[-1].id
    room = MOST-db.scalar(select(func.count()).select_from(V).where(V.c.user_id==uid))
    for r in rows[-room:] if room>0 else []:
        # The newest upload was the one used everywhere, so it is the default unless one is set.
        adopt(db,uid,r,default=r.id==latest and not db.scalar(select(V.c.id).where(V.c.user_id==uid,V.c.is_default)))
    db.commit()


def uploaded(db, uid, resume, data):
    """Called by the upload endpoint. A failure here must not lose the upload."""
    if not ready(db):
        return
    try:
        with db.begin_nested():
            lock(db,uid)
            adopt(db,uid,resume,data,default=True)
    except Exception as exc:
        logging.getLogger("recruito").warning("Resume structuring skipped: %s",type(exc).__name__)


def promote(db, uid):
    """Make the newest active version the default when none is."""
    if not db.scalar(select(V.c.id).where(V.c.user_id==uid,V.c.is_default)):
        newest = db.scalar(select(V.c.id).where(V.c.user_id==uid,V.c.status=="active").order_by(V.c.updated.desc(),V.c.id.desc()).limit(1))
        if newest:
            db.execute(update(V).where(V.c.id==newest).values(is_default=True))


def upload_removed(db, uid, resume_id):
    """An untouched version goes with its file. One the candidate edited stays."""
    if ready(db):
        lock(db,uid)
        db.execute(delete(V).where(V.c.user_id==uid,V.c.resume==resume_id,V.c.current==1))
        promote(db,uid)


def remove(db, uid, vid):
    """Delete a version and its original file. Submitted applications keep their own copy."""
    lock(db,uid)
    v = owned(db,uid,vid,True)
    resume = db.get(m.Resume,v.resume) if v.resume else None
    db.execute(delete(V).where(V.c.id==vid))
    path = resume.stored_path if resume else None
    if resume:
        db.delete(resume)
        db.flush()
    promote(db,uid)
    return path


def active(db, uid):
    """(version, revision) used by default, or None."""
    if not ready(db):
        return None
    v = db.execute(select(V).where(V.c.user_id==uid,V.c.is_default)).first()
    return (v,revision(db,v)) if v else None


def active_text(db, uid):
    """Text of the default version, else the newest upload."""
    found = active(db,uid)
    if found:
        return found[1].text
    row = db.query(m.Resume.parsed_text).filter(m.Resume.user_id==uid).order_by(m.Resume.uploaded_at.desc(),m.Resume.id.desc()).first()
    return row[0] if row else None


def usage(db, uid, vid):
    """Applications that were submitted with any revision of this version."""
    return db.scalar(select(func.count()).select_from(S).where(S.c.user_id==uid,S.c.revision.in_(select(R.c.id).where(R.c.version==vid))))


def summary(db, v):
    return dict(id=v.id,name=v.name,origin=v.origin,template=v.template,status=v.status,default=v.is_default,current=v.current,created=v.created,updated=v.updated,
                file=bool(v.resume),parent=v.parent,target=v.target,applications=usage(db,v.user_id,v.id))


def listing(db, uid):
    return [summary(db,v) for v in db.execute(select(V).where(V.c.user_id==uid).order_by(V.c.is_default.desc(),V.c.updated.desc(),V.c.id.desc()))]


def detail(db, uid, vid):
    v = owned(db,uid,vid)
    r = revision(db,v)
    history = [dict(number=h.number,reason=h.reason,created=h.created) for h in db.execute(select(R.c.number,R.c.reason,R.c.created).where(R.c.version==vid).order_by(R.c.number.desc()).limit(100))]
    return dict(summary(db,v),content=r.content,issues=r.issues,history=history)


# Analysis and matching, cached by revision ----------------------------------

def analysis(db, r):
    A = T["analyses"]
    known = db.scalar(select(A.c.report).where(A.c.revision==r.id,A.c.algorithm==resume_quality.ALGORITHM))
    if known:
        return known
    report = resume_quality.analyze(r.content,r.issues,r.text)
    db.execute(upsert(A).values(revision=r.id,algorithm=resume_quality.ALGORITHM,report=report).on_conflict_do_nothing())
    return report


def target_for(db, uid, title, company, description, skills, experience, job=None, ai=False):
    """One stored target per distinct job text. Returns (id, notice)."""
    key = job_requirements.digest(title,description,skills,experience)
    known = db.execute(select(G).where(G.c.user_id==uid,G.c.digest==key)).first()
    if known and (known.method=="rules+ai" or not ai):
        return known.id,None
    rows = job_requirements.extract(title,description,skills,experience)
    notice, more = None, None
    if ai:
        more = job_requirements.suggest(description,rows)
        notice = "The AI service was not available, so the built-in rules were used." if more is None else f"AI added {len(more)} quoted requirement{'s'*(len(more)!=1)} that the rules missed."
    if known:
        if more:
            start = db.scalar(select(func.coalesce(func.max(Q.c.position),-1)).where(Q.c.target==known.id))+1
            store_requirements(db,known.id,more,start)
            db.execute(delete(T["matches"]).where(T["matches"].c.target==known.id))
        if more is not None:
            db.execute(update(G).where(G.c.id==known.id).values(method="rules+ai"))
        return known.id,notice
    if db.scalar(select(func.count()).select_from(G).where(G.c.user_id==uid))>=200:
        raise HTTPException(409,"You have saved 200 job targets. Delete one first.")
    tid = db.execute(upsert(G).values(user_id=uid,job=job,title=title[:300],company=company,description=description,skills=list(skills),experience=experience,digest=key,
        method="rules" if more is None else "rules+ai").on_conflict_do_nothing().returning(G.c.id)).scalar()
    if tid is None:
        return db.scalar(select(G.c.id).where(G.c.user_id==uid,G.c.digest==key)),notice
    store_requirements(db,tid,rows+(more or []))
    return tid,notice


def store_requirements(db, tid, rows, start=0):
    if rows:
        db.execute(insert(Q),[dict(target=tid,position=n,**{k:r[k] for k in ("text","kind","importance","skills","years","quote","origin")}) for n,r in enumerate(rows,start)])


def job_target(db, uid, job_id, ai=False):
    job = db.get(m.Job,job_id)
    if job is None:
        raise HTTPException(404,"Job not found")
    if job.status!=m.JobStatusEnum.open and not db.query(m.Application.id).filter_by(job_id=job_id,user_id=uid).first():
        raise HTTPException(404,"Job not found")
    return target_for(db,uid,job.title,job.company.name if job.company else None,job.description or "",job.skills or [],job.experience,job.id,ai)


def target(db, uid, tid):
    row = db.execute(select(G).where(G.c.id==tid,G.c.user_id==uid)).first()
    if not row:
        raise HTTPException(404,"Job target not found")
    return row


def requirement_rows(db, tid):
    return [dict(r) for r in db.execute(select(Q).where(Q.c.target==tid).order_by(Q.c.position)).mappings()]


def target_view(db, g):
    return dict(id=g.id,job=g.job,title=g.title,company=g.company,experience=g.experience,skills=g.skills,description=g.description,method=g.method,created=g.created)


def matched(db, r, g):
    """The stored report for this exact resume text and job text."""
    M = T["matches"]
    known = db.scalar(select(M.c.report).where(M.c.revision==r.id,M.c.target==g.id,M.c.algorithm==resume_match.ALGORITHM))
    if known:
        return known
    report = resume_match.match(r.content,r.text,dict(description=g.description,skills=g.skills),requirement_rows(db,g.id))
    if report["embeddings"]:        # A result without the language model is worth computing again later.
        db.execute(upsert(M).values(revision=r.id,target=g.id,algorithm=resume_match.ALGORITHM,report=report).on_conflict_do_nothing())
    return report


def purge(db, uid):
    """Used when an account is closed. Applications stay, without the resume copy."""
    for name in ("tailorings","facts","versions","targets"):
        db.execute(delete(T[name]).where(T[name].c.user_id==uid))
    db.execute(update(S).where(S.c.user_id==uid).values(content=null(),resume_text=None,resume_name=None,analysis=null()))

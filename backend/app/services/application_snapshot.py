"""What was submitted with an application. Written once and never recalculated.

Applications made before revision 0037 have no snapshot. Their resume was not recorded, so the
older behaviour stays and the response says which resume it used.
"""
from fastapi import HTTPException
from sqlalchemy import insert, select
from sqlalchemy.orm import joinedload

from app import models as m
from app.models import resume_tables as T
from app.services import job_requirements, resume_match, resume_retriever, resume_versions as versions
from app.services.resume_chunker import chunk_resume_text
from app.services.match_score import job_text
from app.services.resume_parser import compute_match_score
from app.services.semantic_matcher import compute_semantic_score
from app.services.skill_gap import analyze_skill_gap

S = T["snapshots"]
LEGACY = "This application was made before submitted resumes were recorded, so this uses the candidate's current resume."
FROZEN = "Based on the resume and job description as submitted."


def chosen(db, uid, version_id=None):
    """The revision to submit: the one picked, the default, or the newest upload."""
    if version_id is not None:
        v = versions.owned(db,uid,version_id)
        if v.status!="active":
            raise HTTPException(409,"Restore this resume version before applying with it")
        return v,versions.revision(db,v)
    versions.adopt_all(db,uid)
    return versions.active(db,uid) or (None,None)


def retrieved(text, description):
    """The same ranking as the resume index, over the submitted text only."""
    chunks = chunk_resume_text(text)
    rows = resume_retriever.build_chunk_rows(0,chunks)
    for n,r in enumerate(rows,1):
        r.id = n
    found = resume_match.vectors([description]+[c.content for c in chunks]) if chunks and description.strip() else None
    if found:
        scored = sorted(((round((1-resume_retriever._cosine_distance(found[0],v))*100),r) for r,v in zip(rows,found[1:])),key=lambda x:-x[0])
        out,model,fallback = [resume_retriever._to_retrieved_chunk(r,s) for s,r in scored[:resume_retriever.DEFAULT_TOP_K] if s>=0],"all-MiniLM-L6-v2",False
    else:
        out,model,fallback = resume_retriever.keyword_retrieval(rows,description),"fallback" if rows else "none",bool(rows)
    return dict(model=model,fallback=fallback,chunks=[dict(chunk_id=c.chunk_id,chunk_index=c.chunk_index,section=c.section,score=c.score,content=c.content) for c in out])


def analyze(content, text, job, requirements):
    """Everything later pages show about this application."""
    description, skills = job.description or "", job.skills or []
    report = resume_match.match(content,text,dict(title=job.title,description=description,skills=skills),requirements)
    gap = analyze_skill_gap(text,skills,description)
    similar = compute_semantic_score(text,job_text(job.title,skills,description))
    return dict(ats=compute_match_score(text,skills,description),match=report,
        gap=dict(required_skills=gap.required_skills,matched_skills=gap.matched_skills,missing_skills=[dict(skill=i.skill,recommendation=i.recommendation) for i in gap.missing_skills],
                 matched_count=gap.matched_count,missing_count=gap.missing_count,coverage_percent=gap.coverage_percent,summary=gap.summary),
        semantic=dict(score=similar.score,cosine_similarity=similar.cosine_similarity,embedding_model=similar.embedding_model,used_fallback=similar.used_fallback,explanation=similar.explanation),
        retrieved=retrieved(text,description))


def prepare(db, user, job, version_id=None):
    """Values for the snapshot row, or None while the migration is pending."""
    if not versions.ready(db):
        return None
    v,r = chosen(db,user.id,version_id)
    requirements = job_requirements.extract(job.title,job.description or "",job.skills or [],job.experience)
    values = dict(user_id=user.id,job_title=job.title,company=job.company.name if job.company else None,description=job.description,skills=list(job.skills or []),
                  experience=job.experience,requirements=requirements,algorithm=resume_match.ALGORITHM)
    if r and r.text.strip():
        values.update(revision=r.id,resume_name=v.name,content=r.content,resume_text=r.text,resume_digest=r.digest,template=v.template,analysis=analyze(r.content,r.text,job,requirements))
    return values


def record(db, application, values):
    db.execute(insert(S).values(application=application.id,submitted=versions.utc(application.created_at),**values))


def get(db, application_id):
    if not versions.ready(db):
        return None
    return db.execute(select(S).where(S.c.application==application_id)).first()


def current(db, application):
    """(snapshot, resume text, resume row, note) for the application pages."""
    snap = get(db,application.id)
    if snap:
        return snap,snap.resume_text,None,FROZEN
    resume = db.query(m.Resume).filter(m.Resume.user_id==application.user_id).order_by(m.Resume.uploaded_at.desc()).first()
    return None,resume.parsed_text if resume else None,resume,LEGACY


def sources(db, uid):
    """Resume text and job of all applications of one candidate, in three queries."""
    rows = db.query(m.Application).options(joinedload(m.Application.job)).filter(m.Application.user_id==uid).order_by(m.Application.created_at.desc()).all()
    saved = {s.application:s for s in db.execute(select(S.c.application,S.c.resume_text,S.c.job_title,S.c.skills,S.c.description).where(S.c.application.in_([a.id for a in rows])))} if rows and versions.ready(db) else {}
    latest = db.query(m.Resume.parsed_text).filter(m.Resume.user_id==uid).order_by(m.Resume.uploaded_at.desc()).limit(1).scalar() if len(saved)<len(rows) else None
    out = []
    for a in rows:
        s = saved.get(a.id)
        out.append(dict(id=a.id,basis="submitted",text=s.resume_text,title=s.job_title,skills=s.skills or [],description=s.description) if s else
                   dict(id=a.id,basis="current",text=latest,title=a.job.title,skills=a.job.skills or [],description=a.job.description))
    return out


def view(db, application, owner=True):
    s = get(db,application.id)
    if not s:
        return dict(recorded=False,notice="The resume and job description were not recorded when this application was made. RecruitO does not guess them.",submitted=application.created_at)
    return dict(recorded=True,submitted=s.submitted,resume=dict(name=s.resume_name,text=s.resume_text,digest=s.resume_digest) if s.resume_text else None,
        job=dict(title=s.job_title,company=s.company,description=s.description,skills=s.skills,experience=s.experience),algorithm=s.algorithm,
        analysis=s.analysis["match"] if s.analysis else None,ats=s.analysis["ats"] if s.analysis else None,
        notice=FROZEN if s.resume_text else "No resume was submitted, or its copy was removed when the account closed.")

# RecruitO ranking — application-scoped review. No hiring status writes.
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import case, exists, select, text
from sqlalchemy.orm import Session
from app import models as m
from app.services import resume_versions
from app.deps import get_db, get_company_for_user, require_company_approved
from app.routes.jobs import company_scoped
from app.routes.account_settings import visible
from app.services import ranking

router = APIRouter(prefix="/jobs", tags=["jobs"])


def owned_job(db, user, job_id):
    job = db.get(m.Job, job_id)
    if user.role != m.RoleEnum.admin:
        company = get_company_for_user(db, user)
        require_company_approved(company)
        if not job or company.id != job.company_id:
            raise HTTPException(404, "Job not found")
    if not job:
        raise HTTPException(404, "Job not found")
    return job


def applicants(db, job_id):
    return (db.query(m.Application, m.User)
            .join(m.User, m.User.id == m.Application.user_id)
            .filter(m.Application.job_id == job_id,
                    m.Application.status != m.ApplicationStatusEnum.withdrawn,
                    m.User.role == m.RoleEnum.user, m.User.is_active.is_(True),
                    m.User.deleted_at.is_(None)))


def application_resume(db):
    # Only consider documents already uploaded when the candidate applied.
    earlier = (db.query(m.Resume.parsed_text)
              .filter(m.Resume.user_id == m.Application.user_id,
                      m.Resume.uploaded_at <= m.Application.created_at)
              .order_by(m.Resume.uploaded_at.desc(), m.Resume.id.desc())
              .limit(1).correlate(m.Application).scalar_subquery())
    if not resume_versions.ready(db):
        return earlier
    # The recorded copy wins, also when it says that no resume was submitted.
    saved = m.resume_tables["snapshots"].c
    mine = saved.application == m.Application.id
    return case((exists().where(mine).correlate(m.Application),
                 select(saved.resume_text).where(mine).correlate(m.Application).scalar_subquery()),
                else_=earlier)


@router.post("/{job_id}/ranking")
def run_ranking(job_id: int, response: Response, db: Session = Depends(get_db),
                user=Depends(company_scoped)):
    response.headers["Cache-Control"] = "no-store"
    job = owned_job(db, user, job_id)
    resume = application_resume(db)
    rows, manual = [], []
    for application, candidate, document in applicants(db, job_id).add_columns(resume):
        if not visible(candidate):
            continue
        document = ranking.qualification_text(document)
        if not document:
            manual.append(dict(application_id=application.id, name=candidate.name))
            continue
        rows.append(dict(application_id=application.id, name=candidate.name,
                         skills=job.skills or [], description=job.description or "",
                         experience=job.experience, resume=document))
    items, model, version, warning = ranking.rank(rows)
    run_id = uuid4().hex
    if items:
        db.execute(text("""
            INSERT INTO ranking_history(job_id,application_id,run_id,model,version,position,score)
            VALUES (:job,:app,:run,:model,:version,:position,:score)
        """), [dict(job=job_id,app=i["application_id"],run=run_id,model=model,version=version,
                   position=i["rank"],score=i["score"]) for i in items])
        db.commit()
    return dict(items=items, manual=manual, model=model, version=version,
                warning=warning, run_id=run_id if items else None)


@router.get("/{job_id}/ranking/history")
def history(job_id: int, response: Response, db: Session = Depends(get_db),
            user=Depends(company_scoped)):
    response.headers["Cache-Control"] = "no-store"
    owned_job(db, user, job_id)
    allowed = {a.id for a,u in applicants(db, job_id) if visible(u)}
    results = db.execute(text("""
        SELECT run_id, model, version, created_at, application_id, position, score
        FROM ranking_history WHERE job_id=:job
        ORDER BY created_at DESC,id DESC LIMIT 500
    """), dict(job=job_id)).mappings()
    return [dict(r) for r in results if r["application_id"] in allowed]

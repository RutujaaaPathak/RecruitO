"""Candidate self-service and employer-scoped aggregate skill evidence."""
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import models as m
from app.auth import RoleChecker
from app.deps import get_db
from app.routes.account_settings import visible
from app.routes.job_ranking import applicants, application_resume, owned_job
from app.services.skill_evidence import report

def report_snapshot(db: Session = Depends(get_db)):
    """Keep authorization, visibility, claims and evidence on one request snapshot."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))


router = APIRouter(tags=["skill verification"], dependencies=[Depends(report_snapshot)])


@router.get("/profile/skill-verification")
def personal(response: Response, db: Session = Depends(get_db), user=Depends(RoleChecker(["user"]))):
    response.headers["Cache-Control"] = "private, no-store"
    doc = db.query(m.Resume.parsed_text).filter(m.Resume.user_id==user.id).order_by(
        m.Resume.uploaded_at.desc(),m.Resume.id.desc()).limit(1).scalar()
    return report(db,user,doc)


@router.get("/jobs/{job_id}/applications/{application_id}/skill-verification")
def recruiter(job_id: int, application_id: int, response: Response,
              db: Session = Depends(get_db), user=Depends(RoleChecker(["company"]))):
    response.headers["Cache-Control"] = "private, no-store"
    job = owned_job(db,user,job_id)
    row = applicants(db,job_id).filter(m.Application.id==application_id).add_columns(application_resume(db)).first()
    if not row or not visible(row[1]):
        raise HTTPException(404,"Applicant unavailable")
    return report(db,row[1],row[2],job)

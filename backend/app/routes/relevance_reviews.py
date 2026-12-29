# RecruitO ranking — blinded job relevance review, independent of hiring actions.
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models as m
from app.auth import RoleChecker
from app.deps import get_db
from app.routes.account_settings import visible
from app.routes.job_ranking import applicants, application_resume, owned_job
from app.services.ranking import evidence, fingerprint, extract_skills_from_text, qualification_text

router = APIRouter(prefix="/jobs", tags=["jobs"])
reviewer = RoleChecker(["company"])
RUBRIC = "job-evidence-v1"
LABELS = {"skills": 1, "project": 1, "experience": 1,
          "skill_mismatch": 0, "scope_mismatch": 0,
          "insufficient": None, "retract": None}


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0)
    evidence_hash: str = Field(pattern="^[a-f0-9]{64}$")
    reason: Literal["skills", "project", "experience", "skill_mismatch",
                    "scope_mismatch", "insufficient", "retract"]
    independent: StrictBool = False


def latest_reviews(db, job_id):
    rows = db.execute(text("""
        SELECT r.* FROM relevance_reviews r JOIN applications a ON a.id=r.application_id
        WHERE a.job_id=:job AND NOT EXISTS (
          SELECT 1 FROM relevance_reviews n WHERE n.application_id=r.application_id
          AND n.revision>r.revision)
    """), {"job":job_id}).mappings()
    return {r["application_id"]: r for r in rows}


def source(job, document):
    return dict(skills=job.skills or [], description=job.description or "",
                experience=job.experience or "", resume=qualification_text(document))


def digest(job, row):
    return fingerprint([RUBRIC, job.title, row])


def pending(db, job_id):
    return applicants(db, job_id).filter(
        m.Application.status == m.ApplicationStatusEnum.applied,
        m.Application.hiring_stage.is_(None)).add_columns(application_resume(db))


@router.get("/{job_id}/reviews")
def queue(job_id: int, response: Response, db: Session = Depends(get_db), user=Depends(reviewer)):
    response.headers["Cache-Control"] = "no-store"
    job = owned_job(db, user, job_id)
    latest = latest_reviews(db, job_id)
    items = []
    for a, u, doc in pending(db, job_id):
        if not visible(u):
            continue
        row = source(job, doc)
        key = digest(job, row)
        prev = latest.get(a.id)
        current = prev and prev["evidence_hash"] == key and prev["reviewer_id"] == user.id
        e = evidence(row)
        items.append(dict(application_id=a.id, evidence_hash=key,
                          revision=prev["revision"] if prev else 0,
                          reason=prev["reason"] if current else None,
                          stale=bool(prev and not current),
                          has_document=bool(row["resume"].strip()),
                          matched=e["matched"], missing=e["missing"], projects=e["projects"],
                          certifications=e["certifications"],
                          experience=e["values"][-1],
                          skills=extract_skills_from_text(row["resume"])))
    # Independent of scores and submission order.
    items.sort(key=lambda item: fingerprint([job_id, item["application_id"]]))
    return {"items":items, "rubric":RUBRIC}


@router.post("/{job_id}/reviews/{application_id}")
def save(job_id: int, application_id: int, payload: Review, response: Response,
         db: Session = Depends(get_db), user=Depends(reviewer)):
    response.headers["Cache-Control"] = "no-store"
    job = owned_job(db, user, job_id)
    result = pending(db, job_id).filter(m.Application.id == application_id).with_for_update(
        of=[m.Application, m.User]).first()
    if not result or not visible(result[1]):
        raise HTTPException(404, "Application unavailable")
    row = source(job, result[2])
    prev = latest_reviews(db, job_id).get(application_id)
    if payload.evidence_hash != digest(job, row) or payload.revision != (prev["revision"] if prev else 0):
        raise HTTPException(409, "Review or evidence changed. Refresh before saving.")
    label = LABELS[payload.reason]
    if label is not None and (not payload.independent or not row["resume"].strip()):
        raise HTTPException(422, "An independent review and resume evidence are required")
    if payload.reason == "retract" and (not prev or prev["reason"] == "retract"):
        raise HTTPException(422, "No review to retract")
    facts = evidence(row)
    if label is not None and not (facts["matched"] or extract_skills_from_text(row["resume"])):
        raise HTTPException(422, "No usable skill evidence. Mark insufficient instead.")
    if payload.reason == "skills" and not facts["matched"]:
        raise HTTPException(422, "No required skill evidence")
    if payload.reason == "project" and not facts["projects"]:
        raise HTTPException(422, "No project evidence")
    if payload.reason == "experience" and facts["values"][-1] is None:
        raise HTTPException(422, "No experience evidence")
    try:
        db.execute(text("""
            INSERT INTO relevance_reviews
            (application_id,reviewer_id,revision,evidence_hash,label,reason,rubric,independent)
            VALUES (:app,:reviewer,:rev,:digest,:label,:reason,:rubric,:independent)
        """), dict(app=application_id,reviewer=user.id,rev=payload.revision+1,
                   digest=payload.evidence_hash,label=label,reason=payload.reason,rubric=RUBRIC,
                   independent=payload.independent and label is not None))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,"Refresh the review queue before saving.")
    return dict(revision=payload.revision+1, reason=payload.reason)

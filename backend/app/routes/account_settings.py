"""Role-scoped settings and their use in hiring and matching."""
from datetime import datetime
import secrets
from typing import Literal
from fastapi import Response
from sqlalchemy import inspect, update
from app.execution import jobs
from app.routes import account_security
from app.utils import hash_password
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app import models as m
from app.auth import RoleChecker
from app.deps import get_db
from app.services import github_projects, job_alerts, job_index, resume_versions
from app.services.hiring import teams, upkeep
from app.services.notifications import create_notification

router = APIRouter(prefix="/settings", tags=["account settings"])
member = RoleChecker(["user", "company"])
employer = RoleChecker(["company"])


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class CandidatePreferences(Preferences):
    dark_mode: bool = True
    email_notifications: bool = False
    job_alerts: bool = False
    share_profile: bool = True


class CompanyPreferences(Preferences):
    max_warnings: int = Field(3, ge=1, le=20)
    duration: int = Field(30, ge=5, le=480)
    auto_terminate: bool = False
    min_score: int = Field(6, ge=0, le=10)
    mode: Literal["Balanced", "Technical Focused", "Communication Focused"] = "Balanced"
    stages: list[str] = Field(default_factory=lambda: ["Applied", "Shortlisted", "Interview", "Hired"],
                              min_length=1, max_length=20)
    email_new_applicants: bool = False
    email_flagged: bool = False

    @field_validator("stages")
    @classmethod
    def valid_stages(cls, values):
        cleaned = [v.strip() for v in values]
        if any(not 1 <= len(v) <= 60 for v in cleaned) or len(set(v.casefold() for v in cleaned)) != len(values):
            raise ValueError("Each stage needs a distinct name of 1 to 60 characters.")
        return cleaned


def prefs(user):
    return getattr(user, "account_preferences", None) or {}


def visible(user):
    return not getattr(user, "deleted_at", None) and prefs(user).get("share_profile", True)


def interview_policy(user):
    data = CompanyPreferences.model_validate(prefs(user))
    return {**data.model_dump(exclude={"stages", "email_new_applicants", "email_flagged"}), "warnings": 0}


def settings(user):
    schema = CandidatePreferences if user.role == m.RoleEnum.user else CompanyPreferences
    state = user.authenticator or {}
    return {"preferences": schema.model_validate(prefs(user)).model_dump(),
            "two_factor": bool(state.get("secret")), "recovery_remaining": len(state.get("recovery", []))}


@router.get("")
def get_settings(user=Depends(member)):
    return settings(user)


@router.put("")
def update_settings(payload: CandidatePreferences | CompanyPreferences,
                    user=Depends(member), db: Session = Depends(get_db)):
    schema = CandidatePreferences if user.role == m.RoleEnum.user else CompanyPreferences
    if not isinstance(payload, schema) or not payload.model_fields_set:
        raise HTTPException(422, "Select valid preferences for this account.")
    db.refresh(user, with_for_update=True)
    if user.deleted_at is not None:
        raise HTTPException(401, "Sign in again.")
    user.account_preferences = {**prefs(user), **payload.model_dump(exclude_unset=True)}
    result = settings(user)
    db.commit()
    return result


class Stage(Preferences):
    stage: str | None = Field(max_length=60)


@router.put("/applications/{application_id}/stage")
def set_stage(application_id: int, payload: Stage, user=Depends(employer), db: Session = Depends(get_db)):
    application = db.get(m.Application, application_id)
    owner = teams.account(db, user)
    if not application or application.job.company.user_id != owner.id:
        raise HTTPException(404, "Application not found")
    if payload.stage is not None and payload.stage not in CompanyPreferences.model_validate(prefs(owner)).stages:
        raise HTTPException(422, "Choose a configured hiring stage.")
    application.hiring_stage = payload.stage
    db.commit()
    return {"stage": payload.stage}


def deliver(address, subject, body, in_app_only=False):
    if in_app_only:
        return
    from app.routes.auth_routes import send_email
    try:
        send_email(address, subject, body)
    except HTTPException:
        # A delivery failure must not roll back an application or a job.
        import logging
        logging.getLogger(__name__).warning("Preference email delivery failed")


def mail(tasks, user, preference, subject, body, *, in_app_only=False):
    if tasks and user and prefs(user).get(preference) and user.is_active:
        tasks.add_task(deliver, user.email, subject, body, in_app_only)


def job_matches(db, job, tasks):
    if job.status != m.JobStatusEnum.open:
        return
    if job_index.ready(db):
        db.flush()
        job_index.refresh(db, [job.id])
        job_alerts.announce(db, job, tasks)
        return
    skills = {str(s).casefold().strip() for s in job.skills or [] if str(s).strip()}
    if not skills:
        return
    candidates = db.query(m.User).filter(m.User.role == m.RoleEnum.user, m.User.is_active.is_(True),
                                         m.User.account_preferences["job_alerts"].as_boolean().is_(True))
    for user in candidates:
        if skills.intersection(str(s).strip().casefold() for s in user.skills or []):
            body = f"{job.title} matches your profile skills. Sign in to RecruitO to review the listing."
            create_notification(db, user.id, type=m.NotificationType.system, title="Matching job",
                                message=body, link="/dashboard/internships" if (job.type or "").lower()=="internship" else "/dashboard/jobs")
            mail(tasks, user, "email_notifications", "RecruitO job match", body)


@router.post("/interviews/{interview_id}/warning")
def warning(interview_id: int, tasks: BackgroundTasks, user=Depends(employer), db: Session = Depends(get_db)):
    from app.services import scheduling
    owner = teams.account(db, user)
    scheduling.lock(db,owner.id)
    item = db.get(m.Interview, interview_id, with_for_update=True)
    if not item or item.job.company.user_id != owner.id:
        raise HTTPException(404, "Interview not found")
    if item.status != m.InterviewStatusEnum.scheduled:
        raise HTTPException(409, "This interview is no longer scheduled.")
    policy = dict(item.interview_preferences or interview_policy(owner))
    if policy["warnings"] >= policy["max_warnings"]:
        raise HTTPException(409, "The warning limit has been reached.")
    policy["warnings"] += 1
    item.interview_preferences = policy
    flagged = policy["warnings"] >= policy["max_warnings"]
    if flagged:
        mail(tasks, owner, "email_flagged", "RecruitO interview flagged",
             "An interview reached your warning limit. Review it in RecruitO.", in_app_only=True)
    cancelled = flagged and policy["auto_terminate"]
    if cancelled:
        item.status = m.InterviewStatusEnum.cancelled
        item.interview_preferences={**policy,"response":"cancelled"}
        scheduling.record(db,item,user.id,"warning_cancelled")
        scheduling.application_status(db,item.application)
    create_notification(db, item.user_id, type=m.NotificationType.interview,
                        title="Interview cancelled" if cancelled else "Interview warning",
                        message=f"Your interviewer issued warning {policy['warnings']} of {policy['max_warnings']}.",
                        link="/dashboard/interview")
    db.commit()
    return {"warnings": policy["warnings"], "cancelled": cancelled}


class DeleteAccount(account_security.Confirmation):
    model_config = ConfigDict(extra="forbid")
    confirmation: Literal["DELETE"]


@router.post("/delete-account")
def delete_account(payload: DeleteAccount, response: Response, user=Depends(member),
                   db: Session = Depends(get_db)):
    """Close only the caller. Never cascade-delete shared hiring history."""
    state = account_security.recheck(db, user, payload, response)
    if user.role not in (m.RoleEnum.user, m.RoleEnum.company):
        raise HTTPException(403, "Account cannot be deleted here.")
    if not state.get("secret"):
        raise HTTPException(403, "Enable two-factor authentication before deleting your account.")
    account_security.consume(user, payload.code.get_secret_value())

    now = datetime.utcnow()
    alias = f"closed-{secrets.token_hex(20)}@example.org"
    # Invalidate outstanding email challenges even if the address is reused.
    db.execute(update(m.PasswordResetToken).where(m.PasswordResetToken.email == user.email)
               .values(email=alias, expires_at=now, token_hash=secrets.token_hex(32)))
    db.execute(update(m.EmailOTP).where(m.EmailOTP.email == user.email)
               .values(email=alias, otp=secrets.token_hex(16)))
    if user.role == m.RoleEnum.company:
        company = db.query(m.Company).filter_by(user_id=user.id).with_for_update().one_or_none()
        if company:
            company.name = "Deleted company"
            company.approved = False
            company.registration_number = company.website = company.logo_url = None
            company.industry = company.location = company.size = company.about = None
            db.execute(update(m.Job).where(m.Job.company_id == company.id,
                                           m.Job.status == m.JobStatusEnum.open)
                       .values(status=m.JobStatusEnum.closed))
            db.execute(update(m.Assessment).where(
                m.Assessment.company_id == company.id,
                m.Assessment.status == m.CompanyAssessmentStatusEnum.published)
                .values(status=m.CompanyAssessmentStatusEnum.closed))

        if teams.ready(db):
            if company:
                upkeep.close_company(db, company.id, user.id)
            row = teams.membership(db, user)
            if row:
                teams.end(db, row)
    elif teams.ready(db):
        upkeep.close_candidate(db, user)

    # Repository evidence and project work are private to the candidate, so nothing needs them now.
    if user.role == m.RoleEnum.user and inspect(db.connection()).has_table("practical_skill_evidence"):
        github_projects.purge(db, user.id)
    if user.role == m.RoleEnum.user and resume_versions.ready(db):
        resume_versions.purge(db, user.id)
    if user.role == m.RoleEnum.user and job_index.ready(db):
        job_alerts.purge(db, user.id)
    if user.role == m.RoleEnum.user and jobs.ready(db):
        jobs.purge(db, user.id)

    user.deleted_at = now
    user.is_active = False
    user.name = "Deleted company" if user.role == m.RoleEnum.company else "Deleted candidate"
    user.email = alias
    user.password = hash_password(secrets.token_urlsafe(48))
    user.phone = user.category = None
    user.skills = []
    user.account_preferences = {}
    user.authenticator = {"version": secrets.token_hex(16)}
    db.commit()
    return {"deleted": True}

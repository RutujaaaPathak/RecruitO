# pyrefly: ignore [missing-import]
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import select
from fastapi import Response, Query, APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.deps import get_db, require_company_approved
from app.services.ml_preferences import MLPreferences, read as read_ml_preferences
from app.services.admin_console import analytics, audit, latest, preferences, records
from app.utils import verify_password
from app.auth import get_current_user, RoleChecker
from app import models, schemas
from app.services.notifications import create_notification
from app.services import deadlines

router = APIRouter(prefix="/admin", tags=["admin"])

admin_scoped = RoleChecker(["admin"])


class PipelineSchedule(BaseModel):
    minutes: int = Field(strict=True)
    model_config = {"extra":"forbid"}


@router.get("/data-platform")
def data_platform(response: Response, page: int = Query(1,ge=1,le=100000),
                  run: int | None = Query(None,ge=1,le=2**53-1), user=Depends(admin_scoped)):
    from app.services import recruitment_scheduler as scheduler
    response.headers["Cache-Control"] = "private, no-store"
    try:
        return scheduler.history(page,run)
    except LookupError:
        raise HTTPException(404,"No successful dataset for this run.")
    except Exception:
        raise HTTPException(503,"Data store unavailable or integrity check failed.")


@router.put("/data-platform/schedule")
def data_schedule(payload: PipelineSchedule, user=Depends(admin_scoped)):
    from app.services import recruitment_scheduler as scheduler
    if payload.minutes not in scheduler.INTERVALS:
        raise HTTPException(422,"Unsupported schedule.")
    try:
        return {"saved":scheduler.request(user.id,payload.minutes)}
    except Exception:
        raise HTTPException(503,"Unable to save the local schedule.")


@router.post("/data-platform/run", status_code=202)
def data_run(user=Depends(admin_scoped)):
    from app.services import recruitment_scheduler as scheduler
    try:
        queued = scheduler.request(user.id)
    except Exception:
        raise HTTPException(503,"Unable to queue extraction.")
    if not queued:
        raise HTTPException(409,"Extraction is already queued or running.")
    return {"queued":True}


@router.get("/ml-monitoring")
def ml_monitoring(response: Response, current_user=Depends(admin_scoped),
                  db: Session = Depends(get_db)):
    from app.services.ml_monitoring import dashboard_snapshot
    response.headers["Cache-Control"] = "private, no-store"
    return dashboard_snapshot(db)


@router.get("/ml-incidents")
def ml_incidents(response: Response, page: int = Query(1,ge=1,le=1000000),
                 size: int = Query(10,ge=1,le=50),
                 current_user=Depends(admin_scoped), db: Session = Depends(get_db)):
    from app.services.ml_worker import history
    response.headers["Cache-Control"] = "private, no-store"
    return history(db,page,size)


class UserAdminUpdate(schemas.BaseModel):
    is_active: bool | None = None
    role: models.RoleEnum | None = None
    name: str | None = None


# -----------------------------
# Users
# -----------------------------
@router.get("/users", response_model=list[schemas.UserOut])
def list_users(
    current_user: models.User = Depends(admin_scoped),
    db: Session = Depends(get_db),
):
    return db.query(models.User).filter(models.User.deleted_at.is_(None)).order_by(models.User.created_at.desc()).all()


@router.put("/users/{user_id}", response_model=schemas.UserOut,
            response_model_exclude={"phone", "skills", "category", "email"})
def manage_account(user_id: int, payload: UserAdminUpdate,
                   current_user=Depends(admin_scoped), db: Session = Depends(get_db)):
    target = db.get(models.User, user_id, with_for_update=True)
    if not target or target.deleted_at is not None:
        raise HTTPException(404, "User not found")
    if payload.name is not None and user_id == current_user.id:
        raise HTTPException(403, "Use the administrator profile form")
    return update_user(user_id, payload, current_user, db)


def update_user(
    user_id: int,
    payload: UserAdminUpdate,
    current_user: models.User = Depends(admin_scoped),
    db: Session = Depends(get_db),
):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    data = payload.model_dump(exclude_unset=True)
    if not data or any(value is None for value in data.values()):
        raise HTTPException(422, "Supply a non-null account change")
    if "name" in data and user.role == models.RoleEnum.admin and user.id != current_user.id:
        raise HTTPException(403, "Use the administrator profile form")
    new_role = data.get("role", user.role)
    new_active = data.get("is_active", user.is_active)
    removes_active_admin = (
        user.role == models.RoleEnum.admin
        and user.is_active is True
        and not (new_role == models.RoleEnum.admin and new_active is True)
    )
    if removes_active_admin:
        remaining_active_admins = (
            db.query(models.User)
            .filter(models.User.role == models.RoleEnum.admin)
            .filter(models.User.is_active.is_(True))
            .filter(models.User.id != user_id)
            .count()
        )
        if remaining_active_admins == 0:
            raise HTTPException(
                status_code=400,
                detail="Cannot demote or deactivate the last active admin",
            )

    if "name" in data:
        data["name"] = data["name"].strip()
        if not 1 <= len(data["name"]) <= 100:
            raise HTTPException(422, "Name must have 1 to 100 characters")
    if new_role != user.role:
        user.account_preferences = None
    for field, value in data.items():
        setattr(user, field, value)
    changes = []
    if "is_active" in data:
        changes.append("activated" if user.is_active else "deactivated")
    if "role" in data:
        changes.append("role " + user.role.value)
    if "name" in data:
        changes.append("renamed")
    audit(db, current_user, "account", user_id, ", ".join(changes))
    db.commit()
    db.refresh(user)
    return user


# -----------------------------
# Companies
# -----------------------------
@router.get("/companies", response_model=list[schemas.CompanyOut])
def list_companies(
    current_user: models.User = Depends(admin_scoped),
    db: Session = Depends(get_db),
):
    return db.query(models.Company).filter(models.Company.user.has(models.User.deleted_at.is_(None))).order_by(models.Company.created_at.desc()).all()


@router.put("/companies/{company_id}/approval")
def set_company_approval(
    company_id: int,
    approved: bool,
    current_user: models.User = Depends(admin_scoped),
    db: Session = Depends(get_db),
):
    company = (
        db.query(models.Company).filter(models.Company.id == company_id).first()
    )
    if company is None or getattr(getattr(company, "user", None), "deleted_at", None):
        raise HTTPException(status_code=404, detail="Company not found")
    company.approved = approved
    audit(db, current_user, "company", company_id, "verified" if approved else "rejected")

    # Notify the company owner about the approval decision.
    create_notification(
        db,
        company.user_id,
        type=models.NotificationType.system,
        title="Company Approved" if approved else "Company Application Rejected",
        message=(
            f"Your company {company.name} has been approved."
            if approved
            else f"Your company {company.name} was not approved. "
            "Please review the requirements and try again."
        ),
        link="/company/dashboard",
    )

    db.commit()
    db.refresh(company)
    return schemas.CompanyOut.model_validate(company)


# -----------------------------
# Jobs
# -----------------------------
@router.get("/jobs")
def list_all_jobs(
    current_user: models.User = Depends(admin_scoped),
    db: Session = Depends(get_db),
):
    jobs = db.query(models.Job).order_by(models.Job.posted_on.desc()).all()
    return [
        {
            "id": j.id,
            "title": j.title,
            "company_name": j.company.name if j.company else None,
            "status": j.status.value,
            "applicants": len(j.applications),
            "posted_on": j.posted_on,
        }
        for j in jobs
    ]


# -----------------------------
# Applications
# -----------------------------
@router.get("/applications")
def list_all_applications(
    current_user: models.User = Depends(admin_scoped),
    db: Session = Depends(get_db),
):
    applications = (
        db.query(models.Application)
        .order_by(models.Application.created_at.desc())
        .all()
    )
    return [
        {
            "id": a.id,
            "job_title": a.job.title if a.job else None,
            "applicant_name": f"Candidate #{a.user_id}",
            "status": a.status.value,
            "match_score": a.match_score,
            "created_at": a.created_at,
        }
        for a in applications
    ]


# -----------------------------
# Statistics
# -----------------------------
@router.get("/stats")
def system_stats(
    current_user: models.User = Depends(admin_scoped),
    db: Session = Depends(get_db),
):
    return {
        "total_users": db.query(models.User).filter(models.User.deleted_at.is_(None)).count(),
        "total_companies": db.query(models.Company).filter(models.Company.user.has(models.User.deleted_at.is_(None))).count(),
        "total_jobs": db.query(models.Job).count(),
        "open_jobs": db.query(models.Job)
        .filter(models.Job.status == models.JobStatusEnum.open)
        .count(),
        "total_applications": db.query(models.Application).count(),
        "total_resumes": db.query(models.Resume).count(),
        "total_interviews": db.query(models.Interview).count(),
    }


Section = Literal["users", "companies", "jobs", "applications", "interviews",
                  "assessments", "audit", "alerts"]


@router.get("/records/{section}")
def paged_records(section: Section, page: int = Query(1, ge=1, le=1000000),
                  size: int = Query(15, ge=1, le=100), search: str = Query("", max_length=120),
                  alert_subject: int | None = Query(None, ge=1, le=2147483647),
                  state: str = Query("", max_length=50), kind: str = Query("", max_length=60),
                  current_user=Depends(admin_scoped), db: Session = Depends(get_db)):
    return records(db, section, page, size, search, state, kind, alert_subject)


@router.get("/analytics")
def platform_analytics(days: Literal["7", "30", "90"] | None = None,
                       current_user=Depends(admin_scoped), db: Session = Depends(get_db)):
    return {**system_stats(current_user, db), **analytics(db, int(days) if days else None)}


@router.post("/reports")
def export_metrics(days: Literal["7", "30", "90"], current_user=Depends(admin_scoped),
                   db: Session = Depends(get_db)):
    result = platform_analytics(days, current_user, db)
    audit(db, current_user, "report", int(days), "exported aggregate report")
    db.commit()
    return result


@router.get("/review/{resource}/{item_id}")
def review(resource: Literal["companies", "jobs"], item_id: int,
           current_user=Depends(admin_scoped), db: Session = Depends(get_db)):
    company = resource == "companies"
    item = db.get(models.Company if company else models.Job, item_id)
    if not item:
        raise HTTPException(404, "Record not found")
    fields = ("name", "industry", "website", "registration_number", "location", "size", "about") if company else (
        "title", "department", "location", "experience", "salary", "description", "deadline", "vacancies")
    return {key: getattr(item, key) for key in fields}


@router.put("/jobs/{job_id}/moderation")
def moderate_job(job_id: int, remove: bool, current_user=Depends(admin_scoped),
                 db: Session = Depends(get_db)):
    job = db.get(models.Job, job_id, with_for_update=True)
    if not job:
        raise HTTPException(404, "Job not found")
    held = db.scalar(select(latest("job", job.id))) == "removed"
    if remove == held or (remove and job.status != models.JobStatusEnum.open):
        raise HTTPException(409, "Listing status changed. Refresh and try again.")
    if not remove:
        require_company_approved(job.company)
        if deadlines.passed(db, job):
            raise HTTPException(409, "The company must update its expired deadline first.")
    job.status = models.JobStatusEnum.closed if remove else models.JobStatusEnum.open
    audit(db, current_user, "job", job.id, "removed" if remove else "restored")
    db.commit()
    return {"removed": remove}


class Preferences(BaseModel):
    report_days: Literal[7, 30, 90]
    posting_limit: int = Field(ge=1, le=10000)
    application_limit: int = Field(ge=1, le=10000)


class AdminProfile(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    password: SecretStr


def ml_config_view(policy):
    from app.services.ml_worker import mail_enabled
    return {"settings": policy.model_dump(), "defaults": MLPreferences().model_dump(),
            "mail_allowed": mail_enabled(), "delivery_active": mail_enabled() and policy.any_email}


@router.get("/ml-settings")
def get_ml_settings(response: Response, current_user=Depends(admin_scoped), db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "private, no-store"
    return ml_config_view(read_ml_preferences(db))


@router.put("/ml-settings")
def save_ml_settings(payload: MLPreferences, current_user=Depends(admin_scoped),
                     db: Session = Depends(get_db)):
    settings = preferences(db)
    payload = MLPreferences.model_validate({**(settings.ml_preferences or {}),
                                            **payload.model_dump(exclude_unset=True)})
    settings.ml_preferences = payload.model_dump()
    db.add(settings)
    audit(db, current_user, "settings", 1, "updated ML thresholds, scan interval and email preferences")
    db.commit()
    return ml_config_view(payload)


@router.get("/settings")
def get_settings(current_user=Depends(admin_scoped), db: Session = Depends(get_db)):
    return {"name": current_user.name, "email": current_user.email,
            "preferences": Preferences.model_validate(preferences(db), from_attributes=True)}


@router.put("/settings")
def save_settings(payload: Preferences, current_user=Depends(admin_scoped), db: Session = Depends(get_db)):
    db.merge(models.AdminSettings(id=1, **payload.model_dump()))
    audit(db, current_user, "settings", 1, "changed monitoring preferences")
    db.commit()
    return payload


@router.put("/profile")
def update_profile(payload: AdminProfile, current_user=Depends(admin_scoped), db: Session = Depends(get_db)):
    if not verify_password(payload.password.get_secret_value(), current_user.password):
        raise HTTPException(403, "Check your current password.")
    if not payload.name.strip():
        raise HTTPException(422, "Name cannot be blank.")
    current_user.name = payload.name.strip()
    audit(db, current_user, "profile", current_user.id, "updated display name")
    db.commit()
    return {"name": current_user.name}

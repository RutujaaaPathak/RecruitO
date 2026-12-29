# pyrefly: ignore [missing-import]
from app.routes import account_settings as settings
from fastapi import BackgroundTasks, APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.deps import get_db, get_company_for_user, require_company_approved
from app.auth import get_current_user, RoleChecker
from app import models, schemas
from app.services import scheduling as schedule
from app.services.hiring import teams
from app.services.notifications import create_notification

router = APIRouter(prefix="/interviews", tags=["interviews"])

company_scoped = RoleChecker(["company", "admin"])
candidate_scoped = RoleChecker(["user", "admin"])
any_auth = RoleChecker(["user", "company", "admin"])


def _enrich(interview: models.Interview, candidate=False) -> schemas.InterviewOut:
    job = interview.job
    applicant = interview.user
    company = job.company if job else None
    policy = getattr(interview, "interview_preferences", None)
    if candidate and policy:
        policy = {"duration": policy.get("duration",30)}
    return schemas.InterviewOut(
        id=interview.id,
        round_number=interview.round_number or 1,
        version=(interview.interview_preferences or {}).get("version",0),
        response=(interview.interview_preferences or {}).get("response","pending"),
        interview_preferences=policy,
        application_id=interview.application_id,
        job_id=interview.job_id,
        user_id=interview.user_id,
        scheduled_at=schedule.iso(interview.scheduled_at),
        status=interview.status,
        notes=None if candidate else interview.notes,
        score=None if candidate else interview.score,
        created_at=interview.created_at,
        job_title=job.title if job else None,
        company_name=company.name if company else None,
        applicant_name=applicant.name if applicant else None,
        applicant_email=applicant.email if applicant and settings.visible(applicant) else None,
        applicant_phone=applicant.phone if applicant and settings.visible(applicant) else None,
    )


def _company_can_access(
    db: Session, user: models.User, application_id: int
) -> bool:
    """True if the company user owns the job associated with this application."""
    if user.role == models.RoleEnum.admin:
        return True
    if user.role != models.RoleEnum.company:
        return False
    company = (
        db.query(models.Company)
        .filter(teams.mine(db, user))
        .first()
    )
    if company is None:
        return False
    application = (
        db.query(models.Application)
        .filter(models.Application.id == application_id)
        .first()
    )
    if application is None:
        return False
    return application.job.company_id == company.id


def _candidate_can_access(
    db: Session, user: models.User, application_id: int
) -> bool:
    """True if the candidate owns the application for this interview."""
    if user.role == models.RoleEnum.admin:
        return True
    if user.role != models.RoleEnum.user:
        return False
    application = (
        db.query(models.Application)
        .filter(
            models.Application.id == application_id,
            models.Application.user_id == user.id,
        )
        .first()
    )
    return application is not None


# ── Company: schedule interview ──────────────────────────────────────────


@router.post("", response_model=schemas.InterviewOut, status_code=201)
def create_interview(
    payload: schemas.InterviewCreate,
    current_user: models.User = Depends(RoleChecker(["company"])),
    db: Session = Depends(get_db),
    tasks: BackgroundTasks = None,
):
    """Company schedules an interview for a candidate's application."""
    company = (
        db.query(models.Company)
        .filter(teams.mine(db, current_user))
        .first()
    )
    if company is not None:
        require_company_approved(company)

    application = (
        db.query(models.Application)
        .filter(models.Application.id == payload.application_id)
        .first()
    )
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")

    if not _company_can_access(db, current_user, payload.application_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to schedule interviews for this application",
        )

    # Calendars and the interview policy belong to the company owner.
    owner=teams.account(db,current_user)
    schedule.lock(db,owner.id,application.user_id)
    db.refresh(application,with_for_update=True)
    digest=schedule.fingerprint(payload.model_dump(mode="json"))
    prior=schedule.replay(db,current_user.id,payload.request_key,digest)
    if prior:
        return _enrich(prior)
    existing=db.query(models.Interview).filter_by(application_id=application.id).all()
    if any(row.status!="cancelled" for row in existing):
        raise HTTPException(409,"An interview already exists for this application")
    start=schedule.utc(payload.scheduled_at)
    policy=settings.interview_policy(owner)
    schedule.check(db,application,owner.id,start,policy["duration"],manual=True)

    interview = models.Interview(
        application_id=application.id,
        job_id=application.job_id,
        user_id=application.user_id,
        scheduled_at=start,
        round_number=1,
        interview_preferences=policy,
        status=models.InterviewStatusEnum.scheduled,
        notes=payload.notes,
    )
    db.add(interview)
    schedule.record(db,interview,current_user.id,"scheduled",payload.request_key,digest)

    # Update application status to shortlisted when interview is scheduled
    application.status = models.ApplicationStatusEnum.shortlisted

    # Notify the candidate that their interview has been scheduled.
    job = (
        db.query(models.Job).filter(models.Job.id == interview.job_id).first()
    )
    create_notification(
        db,
        application.user_id,
        type=models.NotificationType.interview,
        title="Interview Scheduled",
        message=(
            f"Your interview for {job.title if job else 'this position'} has "
            "been scheduled."
        ),
        link="/dashboard/interview",
    )

    db.commit()
    db.refresh(interview)
    return _enrich(interview, current_user.role == models.RoleEnum.user)


# ── Company: list interviews for their jobs ───────────────────────────────


@router.get("", response_model=list[schemas.InterviewOut])
def list_interviews(
    current_user: models.User = Depends(any_auth),
    db: Session = Depends(get_db),
):
    if current_user.role == models.RoleEnum.company:
        company = (
            db.query(models.Company)
            .filter(teams.mine(db, current_user))
            .first()
        )
        if company is None:
            return []
        # Fetch job ids explicitly to avoid relationship loading issues
        job_ids = [
            j.id
            for j in db.query(models.Job.id)
            .filter(models.Job.company_id == company.id)
            .all()
        ]
        if not job_ids:
            return []
        interviews = (
            db.query(models.Interview)
            .filter(models.Interview.job_id.in_(job_ids))
            .order_by(models.Interview.created_at.desc())
            .all()
        )
    elif current_user.role == models.RoleEnum.user:
        interviews = (
            db.query(models.Interview)
            .filter(models.Interview.user_id == current_user.id)
            .order_by(models.Interview.created_at.desc())
            .all()
        )
    else:
        interviews = (
            db.query(models.Interview)
            .order_by(models.Interview.created_at.desc())
            .all()
        )
    return [_enrich(i, current_user.role == models.RoleEnum.user) for i in interviews]


# ── Get interview detail ──────────────────────────────────────────────────


@router.get("/{interview_id}", response_model=schemas.InterviewOut)
def get_interview(
    interview_id: int,
    current_user: models.User = Depends(any_auth),
    db: Session = Depends(get_db),
):
    interview = (
        db.query(models.Interview)
        .filter(models.Interview.id == interview_id)
        .first()
    )
    if interview is None:
        raise HTTPException(status_code=404, detail="Interview not found")

    if current_user.role == models.RoleEnum.company:
        if not _company_can_access(db, current_user, interview.application_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have access to this interview",
            )
    elif current_user.role == models.RoleEnum.user:
        if not _candidate_can_access(db, current_user, interview.application_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have access to this interview",
            )

    return _enrich(interview, current_user.role == models.RoleEnum.user)


# ── Company/Admin: update interview ──────────────────────────────────────


@router.put("/{interview_id}", response_model=schemas.InterviewOut)
def update_interview(
    interview_id: int,
    payload: schemas.InterviewUpdate,
    current_user: models.User = Depends(RoleChecker(["company", "admin"])),
    db: Session = Depends(get_db),
    tasks: BackgroundTasks = None,
):
    interview = (
        db.query(models.Interview)
        .filter(models.Interview.id == interview_id)
        .first()
    )
    if interview is None:
        raise HTTPException(status_code=404, detail="Interview not found")

    if current_user.role != models.RoleEnum.admin:
        if not _company_can_access(db, current_user, interview.application_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to update this interview",
            )

    data = payload.model_dump(exclude_unset=True)
    owner = interview.job.company.user_id
    schedule.lock(db,owner,interview.user_id)
    db.refresh(interview.application,with_for_update=True)
    db.refresh(interview,with_for_update=True)
    before = interview.status
    policy = dict(interview.interview_preferences or settings.interview_policy(interview.job.company.user))
    version = data.pop("version",None)
    if version is not None and version!=policy.get("version",0):
        raise HTTPException(409,"Interview changed. Reopen it first.")
    if "status" in data and data["status"] is None:
        raise HTTPException(422,"Status is required")
    if before!="scheduled" and (data.get("status",before)!=before or "scheduled_at" in data):
        raise HTTPException(409,"Finished rounds cannot be reopened. Schedule a new round.")
    moved = "scheduled_at" in data and (not data["scheduled_at"] or schedule.utc(data["scheduled_at"])!=interview.scheduled_at)
    if "scheduled_at" in data and not moved:
        data.pop("scheduled_at")
    if moved:
        if not data["scheduled_at"]:
            raise HTTPException(422,"Choose a time")
        if policy.get("panel"):
            raise HTTPException(409,"Use suggested slots to change a panel interview")
        require_company_approved(interview.job.company)
        data["scheduled_at"]=schedule.utc(data["scheduled_at"])
        schedule.check(db,interview.application,owner,data["scheduled_at"],policy["duration"],
                       exclude=interview.id,manual=True)
        policy["response"]="pending"
    interview.interview_preferences=policy
    technical = data.pop("technical_rating", None)
    communication = data.pop("communication_rating", None)
    if technical is not None or communication is not None:
        if technical is None or communication is None:
            raise HTTPException(422, "Provide both ratings.")
        policy = dict(interview.interview_preferences or settings.interview_policy(interview.job.company.user))
        weight = {"Balanced": 5, "Technical Focused": 7, "Communication Focused": 3}[policy["mode"]]
        data["score"] = (technical * weight + communication * (10-weight) + 5) // 10
        interview.interview_preferences = {**policy, "technical_rating": technical,
                                           "communication_rating": communication}
    for field, value in data.items():
        setattr(interview, field, value)

    application = interview.application
    if interview.status!=before or moved:
        if interview.status=="cancelled":
            interview.interview_preferences={**interview.interview_preferences,"response":"cancelled"}
        schedule.record(db,interview,current_user.id,interview.status.value if interview.status!=before else "rescheduled")
        schedule.application_status(db,application)
        if moved and interview.status=="scheduled":
            create_notification(db,interview.user_id,type=models.NotificationType.interview,
                                title="Interview rescheduled",message="Review your new interview time.",
                                link="/dashboard/interview")

    # Notify the candidate when the interview is completed or cancelled.
    if (
        application is not None and before!=interview.status
        and interview.status
        in (models.InterviewStatusEnum.completed, models.InterviewStatusEnum.cancelled)
    ):
        job = (
            db.query(models.Job)
            .filter(models.Job.id == interview.job_id)
            .first()
        )
        create_notification(
            db,
            application.user_id,
            type=models.NotificationType.interview,
            title=(
                "Interview Completed"
                if interview.status == models.InterviewStatusEnum.completed
                else "Interview Cancelled"
            ),
            message=(
                f"Your interview for {job.title if job else 'this position'} "
                "has been completed."
                if interview.status == models.InterviewStatusEnum.completed
                else f"Your interview for {job.title if job else 'this position'} "
                "has been cancelled."
            ),
            link="/dashboard/interview",
        )

    db.commit()
    db.refresh(interview)
    return _enrich(interview, current_user.role == models.RoleEnum.user)

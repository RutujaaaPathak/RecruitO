# pyrefly: ignore [missing-import]
from app.routes import account_settings as settings
from fastapi import BackgroundTasks, APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload, selectinload

from app.deps import get_db, get_company_for_user, require_company_approved
from app.auth import get_current_user, RoleChecker
from app import models, schemas
from app.services import deadlines, job_fields, job_index
from app.services.hiring import offers, teams
from app.services.admin_console import audit, latest
from sqlalchemy import select

router = APIRouter(prefix="/jobs", tags=["jobs"])

company_scoped = RoleChecker(["company", "admin"])
any_auth = RoleChecker(["user", "company", "admin"])


def _company_of_current(db: Session, user: models.User) -> models.Company:
    company = (
        db.query(models.Company).filter(teams.mine(db, user)).first()
    )
    if company is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Create your company profile before managing jobs",
        )
    return company


# Which structured facts each older text field also describes.
_SAME = dict(type=("employment",), location=("mode",), salary=("salary_min", "salary_max", "currency", "period"),
             experience=("years_min", "years_max"))


def _details(db: Session, jobs: list[models.Job]) -> dict:
    """(entered facts, public facts) of each job. The index is used when it has the job."""
    ready = job_index.ready(db)
    ids = [j.id for j in jobs]
    given, known = (job_index.stated(db, ids), job_index.public(db, ids)) if ready else ({}, {})
    return {j.id: (given.get(j.id), known.get(j.id) or job_fields.public(job_index.facts(j, given.get(j.id)))) for j in jobs}


def _keep_details(db: Session, job: models.Job, data: dict, changed: dict):
    """Store structured facts and refresh what is derived from the listing."""
    if not job_index.ready(db):
        return
    db.flush()
    if "details" in data:
        job_index.save_details(db, job.id, data["details"] or {})
    else:
        old = job_index.stated(db, [job.id]).get(job.id)
        # New text replaces the structured facts it contradicts, so the two cannot drift apart.
        gone = [k for f, keys in _SAME.items() if f in changed for k in keys]
        if old and any(old[k] is not None for k in gone):
            job_index.save_details(db, job.id, {k: v for k, v in old.items() if k not in gone})
    job_index.refresh(db, [job.id])


def _to_job_out(job: models.Job, known: tuple, closing: dict) -> schemas.JobOut:
    return schemas.JobOut(
        id=job.id,
        company_id=job.company_id,
        title=job.title,
        department=job.department,
        location=job.location,
        type=job.type,
        experience=job.experience,
        salary=job.salary,
        skills=job.skills or [],
        vacancies=job.vacancies,
        description=job.description,
        deadline=job.deadline,
        status=job.status,
        posted_on=job.posted_on,
        company_name=job.company.name if job.company else None,
        applicant_count=len(job.applications) if job.applications else 0,
        **closing.get(job.id, {}),
        details=known[0],
        facts=known[1],
    )


@router.post("", response_model=schemas.JobOut, status_code=201)
def create_job(
    payload: schemas.JobCreate,
    current_user: models.User = Depends(RoleChecker(["company"])),
    db: Session = Depends(get_db),
    tasks: BackgroundTasks = None,
):
    """Company creates a job posting."""
    company = _company_of_current(db, current_user)
    require_company_approved(company)
    job = models.Job(
        company_id=company.id,
        title=payload.title,
        department=payload.department,
        location=payload.location,
        type=payload.type,
        experience=payload.experience,
        salary=payload.salary,
        skills=payload.skills or [],
        vacancies=payload.vacancies if payload.vacancies is not None else 1,
        description=payload.description,
        deadline=payload.deadline,
        status=payload.status,
    )
    db.add(job)
    deadlines.save(db, job, payload.deadline_timezone, "deadline_timezone" in payload.model_fields_set)
    if payload.details:
        _keep_details(db, job, {"details": payload.details.model_dump()}, {})
    if tasks:
        settings.job_matches(db, job, tasks)
    db.commit()
    db.refresh(job)
    return _to_job_out(job, _details(db, [job])[job.id], deadlines.read(db, [job]))


@router.get("", response_model=list[schemas.JobOut])
def list_jobs(
    current_user: models.User = Depends(any_auth),
    db: Session = Depends(get_db),
):
    """List jobs. Companies see their own; candidates/admin see open jobs."""
    query = db.query(models.Job).options(joinedload(models.Job.company), selectinload(models.Job.applications).load_only(models.Application.id))
    if current_user.role == models.RoleEnum.company:
        company = (
            db.query(models.Company)
            .filter(teams.mine(db, current_user))
            .first()
        )
        if company:
            query = query.filter(models.Job.company_id == company.id)
        else:
            return []
    else:
        # Candidates and admins browsing the candidate market see open jobs.
        query = query.filter(models.Job.status == models.JobStatusEnum.open)

    jobs = query.order_by(models.Job.posted_on.desc()).all()
    details, closing = _details(db, jobs), deadlines.read(db, jobs)
    return [_to_job_out(j, details[j.id], closing) for j in jobs]


@router.get("/{job_id}", response_model=schemas.JobOut)
def get_job(
    job_id: int,
    current_user: models.User = Depends(any_auth),
    db: Session = Depends(get_db),
):
    job = db.query(models.Job).filter(models.Job.id == job_id).first()
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    if current_user.role != models.RoleEnum.admin:
        company = (
            db.query(models.Company)
            .filter(teams.mine(db, current_user))
            .first()
            if current_user.role == models.RoleEnum.company
            else None
        )
        is_owner = company is not None and company.id == job.company_id
        # Non-owner/non-admin users may only view open jobs.
        if not is_owner and job.status != models.JobStatusEnum.open:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This job is not available",
            )
    return _to_job_out(job, _details(db, [job])[job.id], deadlines.read(db, [job]))


@router.put("/{job_id}", response_model=schemas.JobOut)
def update_job(
    job_id: int,
    payload: schemas.JobUpdate,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
    tasks: BackgroundTasks = None,
):
    job = db.query(models.Job).filter(models.Job.id == job_id).first()
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    if current_user.role != models.RoleEnum.admin:
        company = _company_of_current(db, current_user)
        if job.company_id != company.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to edit this job",
            )

    data = payload.model_dump(exclude_unset=True)
    if data.get("status") == models.JobStatusEnum.open:
        db.refresh(job, with_for_update=True)
        if db.scalar(select(latest("job", job.id))) == "removed":
            raise HTTPException(403, "An administrator must restore this listing first.")
    if current_user.role == models.RoleEnum.admin:
        audit(db, current_user, "job edit", job.id, "edited listing")
    zoned, zone = "deadline_timezone" in data, data.pop("deadline_timezone", None)
    structured = {"details": data.pop("details")} if "details" in data else {}
    reopened = job.status != models.JobStatusEnum.open and data.get("status") == models.JobStatusEnum.open
    changed = {k: v for k, v in data.items() if getattr(job, k) != v}
    for field, value in data.items():
        setattr(job, field, value)
    if zoned or "deadline" in changed:
        deadlines.save(db, job, zone, zoned)
    _keep_details(db, job, structured, changed)
    if reopened and tasks and job_index.ready(db):
        settings.job_matches(db, job, tasks)
    db.commit()
    db.refresh(job)
    return _to_job_out(job, _details(db, [job])[job.id], deadlines.read(db, [job]))


@router.delete("/{job_id}", status_code=204)
def delete_job(
    job_id: int,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
):
    job = db.query(models.Job).filter(models.Job.id == job_id).first()
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    if current_user.role != models.RoleEnum.admin:
        company = _company_of_current(db, current_user)
        if job.company_id != company.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to delete this job",
            )

    if current_user.role == models.RoleEnum.admin:
        audit(db, current_user, "job", job.id, "deleted listing")
    if teams.ready(db) and offers.any_for_job(db, job.id):
        raise HTTPException(409, "This job has offers, and their history must stay. Close the job instead.")
    db.delete(job)
    db.commit()
    return None

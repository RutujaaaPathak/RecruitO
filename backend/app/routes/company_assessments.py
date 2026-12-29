# pyrefly: ignore [missing-import]
import copy
from datetime import datetime, timezone

from app.routes.account_settings import visible
from app.services.simple_assessment_jobs import require_applicants
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.deps import (
    get_db,
    get_company_for_user,
    require_company_approved,
)
from app.auth import RoleChecker
from app import models, schemas
from app.services.hiring import teams
from app.services.assessment_snapshot import (
    IncompleteAssessmentError,
    build_paper_snapshot,
)
from app.services.notifications import create_notification
from app.services.simple_assessment_jobs import (
    run_simple_generation_job,
    simple_job_is_stale,
)

router = APIRouter(prefix="/assessments", tags=["company-assessments"])

company_scoped = RoleChecker(["company", "admin"])


def _assessment_window_message(assessment: models.Assessment) -> str:
    starts = assessment.starts_at
    ends = assessment.ends_at
    fmt = "%d %b %Y, %H:%M UTC"
    if starts is not None and ends is not None:
        return (
            f"Available {starts.strftime(fmt)} to {ends.strftime(fmt)}; "
            "the deadline is the end of the window."
        )
    if starts is not None:
        return f"Available from {starts.strftime(fmt)}."
    if ends is not None:
        return f"Available now; deadline {ends.strftime(fmt)}."
    return "Available now."


def _naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------------------
# Ownership guards
# ---------------------------------------------------------------------------

def _owned_assessment(
    db: Session, user: models.User, assessment_id: int
) -> models.Assessment:
    """Return the assessment only if it exists and belongs to the company.

    company_id is always derived from the authenticated user (never from the
    client). Admins may manage any company's assessment.
    """
    assessment = (
        db.query(models.Assessment)
        .filter(models.Assessment.id == assessment_id)
        .first()
    )
    if assessment is None:
        raise HTTPException(status_code=404, detail="Assessment not found")
    if user.role != models.RoleEnum.admin:
        company = (
            db.query(models.Company)
            .filter(teams.mine(db, user))
            .first()
        )
        if company is None or assessment.company_id != company.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to access this assessment",
            )
    return assessment


def _lock_assessment(
    db: Session, assessment: models.Assessment
) -> models.Assessment:
    """Re-read the assessment row ``FOR UPDATE`` and return the committed state.

    Deletion and candidate assignment both take this lock first, so the two are
    serialized on the same row and cannot interleave; the lock order is kept
    consistent (assessment row before assignment rows) to avoid deadlocks. If a
    transaction that was deleting the assessment committed while this waited,
    the row is gone here, so callers get a clean 404 instead of acting on stale
    state. Ownership was already established on the same (immutable-id) row by
    ``_owned_assessment``. On SQLite the clause is a no-op, but writes there are
    serialized at the database level anyway.
    """
    locked = (
        db.query(models.Assessment)
        .filter(models.Assessment.id == assessment.id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if locked is None:
        raise HTTPException(status_code=404, detail="Assessment not found")
    return locked


def _owned_section(
    db: Session, assessment: models.Assessment, section_id: int
) -> models.AssessmentSection:
    """Return the section only if it belongs to the (already owned) assessment."""
    section = (
        db.query(models.AssessmentSection)
        .filter(
            models.AssessmentSection.id == section_id,
            models.AssessmentSection.assessment_id == assessment.id,
        )
        .first()
    )
    if section is None:
        raise HTTPException(status_code=404, detail="Section not found")
    return section


def _ensure_publishable(db: Session, assessment: models.Assessment) -> None:
    """Enforce the minimum content needed before an assessment can go live.

    A publishable assessment needs at least one section and at least one
    question in a question-bearing section (aptitude/technical/coding). An
    assessment with no sections — or only empty/interview sections — has
    nothing for a candidate to answer and nothing to score, so publishing it
    is rejected with a clear 400.
    """
    has_section = (
        db.query(models.AssessmentSection.id)
        .filter(models.AssessmentSection.assessment_id == assessment.id)
        .first()
        is not None
    )
    if not has_section:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot publish an assessment without any sections",
        )
    has_question = (
        db.query(models.AssessmentQuestion.id)
        .join(
            models.AssessmentSection,
            models.AssessmentQuestion.section_id == models.AssessmentSection.id,
        )
        .filter(models.AssessmentSection.assessment_id == assessment.id)
        .first()
        is not None
    )
    if not has_question:
        from app.services.assessment_snapshot import interview_items
        has_question = any(interview_items(s) for s in assessment.sections)
    if not has_question:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot publish an assessment without any questions",
        )


def _check_adaptive(settings, kind):
    if "adaptive_v1" in (settings or {}):
        from app.services.adaptive_irt import Policy
        if kind not in ("aptitude", "technical"):
            raise HTTPException(422, "Adaptive mode requires aptitude or technical MCQs")
        try:
            Policy.model_validate(settings["adaptive_v1"])
        except ValueError:
            raise HTTPException(422, "Check adaptive topic count, question limit, difficulty range and precision")


def _section_settings(payload):
    settings = payload.settings
    _check_adaptive(settings, payload.section_type)
    if "voice_round_v1" in (settings or {}):
        raise HTTPException(422, "Interview rubrics are server managed")
    if payload.section_type in ("hr", "technical_interview") and (settings or {}).get("generate_voice"):
        return _voice_settings(payload.section_type, payload.title, payload.title, 5)
    return settings


def _voice_settings(section_type, title, focus, count):
    from types import SimpleNamespace
    from app.services.mock_interview import round_questions
    kind = "hr" if section_type == "hr" else "technical"
    ctx = SimpleNamespace(profile_skills=[], matched_skills=[], resume_text="",
                          job_skills=[focus] if focus else [], job_title=title)
    questions = round_questions(ctx, kind, count)
    return {"voice_round_v1": [
        dict(item, category=str(category), kind=kind) for category, item in questions
    ]}


def _section_orders(
    db: Session, assessment_id: int
) -> list[int]:
    """The section orders currently used by an assessment."""
    return [
        s.section_order
        for s in (
            db.query(models.AssessmentSection)
            .filter(models.AssessmentSection.assessment_id == assessment_id)
            .all()
        )
    ]


def _assignment_statuses(
    db: Session, assessment_id: int
) -> set[models.AssessmentAssignmentStatusEnum]:
    """The distinct statuses of the assessment's candidate assignments.

    An empty set means nobody has been assigned yet, so nothing depends on the
    current content or window.

    The rows are read ``FOR UPDATE`` (a no-op on SQLite, whose writes are
    serialized): a candidate start is an atomic update on the assignment row,
    so locking the rows makes a start wait for the caller's transaction. A
    start that committed first is then observed as ``in_progress`` and the edit
    is rejected, instead of the start and the edit interleaving and freezing
    nothing.
    """
    return {
        row[0]
        for row in (
            db.query(models.AssessmentAssignment.status)
            .filter(models.AssessmentAssignment.assessment_id == assessment_id)
            .order_by(models.AssessmentAssignment.id)
            .with_for_update()
            .all()
        )
    }


def _ensure_paper_editable(db: Session, assessment: models.Assessment) -> None:
    """Freeze the paper (sections + questions) once any candidate has started
    or submitted an attempt.

    The paper is the exam candidates see while attempting and the source from
    which results are derived on read. Editing it after the first start would
    change the in-flight exam; editing it after a submission would silently
    rewrite stored results. Drafts, unpublished or published-but-unassigned
    assessments, and assessments whose candidates have only been assigned (not
    started yet) stay fully editable — nobody has taken the exam, so nothing
    depends on the content.
    """
    statuses = _assignment_statuses(db, assessment.id)
    if (
        models.AssessmentAssignmentStatusEnum.in_progress in statuses
        or models.AssessmentAssignmentStatusEnum.submitted in statuses
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Cannot change assessment content once candidates have started "
                "or submitted the assessment"
            ),
        )


def _ensure_window_editable(db: Session, assessment: models.Assessment) -> None:
    """Freeze the duration / availability window while an attempt is active.

    The attempt deadline is derived live from ``duration_minutes`` and
    ``ends_at`` (deadline = min(start + duration, window end)); changing either
    mid-attempt would retroactively shrink or stretch a candidate's deadline.
    """
    statuses = _assignment_statuses(db, assessment.id)
    if models.AssessmentAssignmentStatusEnum.in_progress in statuses:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Cannot change the assessment duration or window while an "
                "attempt is in progress"
            ),
        )


def _ensure_deletable(db: Session, assessment: models.Assessment) -> None:
    """Reject deletion while any candidate attempt is in progress or submitted.

    Deleting the assessment cascades (ORM ``delete-orphan``) to its sections,
    questions, assignments and answers, so it would destroy an in-flight exam
    or already-recorded answers/results. Only assignments that are still merely
    ``assigned`` may be swept away — nobody has started, so no answer or result
    exists to lose (this mirrors ``remove_assignment``, which already permits
    removing a not-started assignment).

    The assignment rows are selected ``FOR UPDATE`` (a no-op on SQLite, whose
    writes are serialized) in the same transaction as the delete, so a
    concurrent start/submit cannot slip between this check and the cascade:
    that transition waits for this lock and then finds the rows gone. Whichever
    transaction commits first wins — submit-then-delete is rejected here,
    delete-then-submit finds no assignment (404) rather than silently losing a
    result.
    """
    statuses = {
        row[0]
        for row in (
            db.query(models.AssessmentAssignment.status)
            .filter(models.AssessmentAssignment.assessment_id == assessment.id)
            .with_for_update()
            .all()
        )
    }
    if (
        models.AssessmentAssignmentStatusEnum.in_progress in statuses
        or models.AssessmentAssignmentStatusEnum.submitted in statuses
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Cannot delete an assessment once a candidate has started or "
                "submitted it"
            ),
        )


# ---------------------------------------------------------------------------
# Serialization helpers
# ---------------------------------------------------------------------------

def _out(assessment: models.Assessment) -> schemas.AssessmentOut:
    return schemas.AssessmentOut(
        id=assessment.id,
        company_id=assessment.company_id,
        title=assessment.title,
        description=assessment.description,
        instructions=assessment.instructions,
        assessment_type=getattr(assessment, "assessment_type", None),
        status=assessment.status,
        duration_minutes=assessment.duration_minutes,
        starts_at=assessment.starts_at,
        ends_at=assessment.ends_at,
        created_at=assessment.created_at,
        updated_at=assessment.updated_at,
    )


def _detail_out(
    db: Session, assessment: models.Assessment
) -> schemas.AssessmentDetailOut:
    sections = (
        db.query(models.AssessmentSection)
        .filter(models.AssessmentSection.assessment_id == assessment.id)
        .order_by(models.AssessmentSection.section_order)
        .all()
    )
    assignments = (
        db.query(models.AssessmentAssignment)
        .filter(models.AssessmentAssignment.assessment_id == assessment.id)
        .order_by(models.AssessmentAssignment.id)
        .all()
    )
    return schemas.AssessmentDetailOut(
        **_out(assessment).model_dump(),
        sections=[schemas.AssessmentSectionOut.model_validate(s) for s in sections],
        assignments=[
            schemas.AssessmentAssignmentOut.model_validate(a) for a in assignments
        ],
    )


# ---------------------------------------------------------------------------
# Assessment CRUD
# ---------------------------------------------------------------------------

@router.post("", response_model=schemas.AssessmentOut, status_code=201)
def create_assessment(
    payload: schemas.AssessmentCreate,
    current_user: models.User = Depends(RoleChecker(["company"])),
    db: Session = Depends(get_db),
):
    """Company creates an assessment (draft by default)."""
    company = get_company_for_user(db, current_user)
    require_company_approved(company)
    assessment_status = (
        payload.status or models.CompanyAssessmentStatusEnum.draft
    )
    # A brand-new assessment has no sections yet, so it can never satisfy the
    # publish requirement; require it to be saved as a draft first.
    if assessment_status == models.CompanyAssessmentStatusEnum.published:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Cannot publish an assessment without sections and questions; "
                "save it as a draft first"
            ),
        )
    assessment = models.Assessment(
        company_id=company.id,
        title=payload.title,
        description=payload.description,
        instructions=payload.instructions,
        assessment_type=payload.assessment_type,
        status=assessment_status,
        duration_minutes=payload.duration_minutes,
        starts_at=_naive_utc(payload.starts_at) if payload.starts_at else None,
        ends_at=_naive_utc(payload.ends_at) if payload.ends_at else None,
    )
    if payload.initial_section:
        focus = (payload.requirement or "").strip()
        settings = {"requirement": focus, "target_percent": payload.target_percent}
        if payload.initial_section in ("hr", "technical_interview"):
            settings.update(_voice_settings(payload.initial_section, payload.title, focus, payload.interview_count))
        assessment.sections.append(models.AssessmentSection(
            title=focus or payload.initial_section.value.replace("_", " ").title(),
            section_type=payload.initial_section, section_order=1, settings=settings))
    db.add(assessment)
    db.commit()
    db.refresh(assessment)
    return _out(assessment)


@router.post(
    "/simple",
    response_model=schemas.AssessmentGenerationJobOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def create_simple_assessment(
    payload: schemas.SimpleAssessmentCreate,
    background_tasks: BackgroundTasks = None,
    current_user: models.User = Depends(RoleChecker(["company"])),
    db: Session = Depends(get_db),
):
    """Queue a simple assessment. Generation and assignment run in the background."""
    company = get_company_for_user(db, current_user)
    require_company_approved(company)

    section_type = (
        models.AssessmentSectionTypeEnum.aptitude
        if payload.assessment_type == models.AssessmentTypeEnum.aptitude
        else models.AssessmentSectionTypeEnum.technical
    )
    candidates = _validated_candidates(db, payload.candidate_ids)
    require_applicants(db, company.id, payload.candidate_ids)
    starts_at = _naive_utc(payload.starts_at)
    duration_minutes = max(10, payload.question_count)

    generation_config = schemas.AssessmentGenerationConfig(
        question_count=payload.question_count,
        topics=[],
        marks_per_question=1,
        auto_approve=False,
    )
    job = models.AssessmentGenerationJob(
        company_id=company.id,
        created_by=current_user.id,
        status=models.AssessmentGenerationJobStatusEnum.queued,
        stage="requested",
        request={
            "generation": generation_config.model_dump(),
            "simple": {
                "title": payload.title,
                "assessment_type": payload.assessment_type.value,
                "section_type": section_type.value,
                "question_count": payload.question_count,
                "starts_at": starts_at.isoformat(),
                "duration_minutes": duration_minutes,
                "candidate_ids": payload.candidate_ids,
            },
        },
        result_summary={
            "flow": "simple",
            "requested_count": payload.question_count,
            "candidate_count": len(candidates),
        },
        attempts=1,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    if background_tasks is not None:
        background_tasks.add_task(run_simple_generation_job, job.id)
    return job


def _owned_simple_job(
    db: Session, user: models.User, job_id: int
) -> models.AssessmentGenerationJob:
    job = db.get(models.AssessmentGenerationJob, job_id)
    if (
        job is None
        or not isinstance(job.request, dict)
        or "simple" not in job.request
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Simple assessment job not found",
        )
    company = get_company_for_user(db, user)
    if job.company_id != company.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this job",
        )
    return job


@router.get(
    "/simple/jobs/{job_id}",
    response_model=schemas.AssessmentGenerationJobOut,
)
def get_simple_assessment_job(
    job_id: int,
    current_user: models.User = Depends(RoleChecker(["company"])),
    db: Session = Depends(get_db),
):
    """Persistent status endpoint used by the generation progress screen."""
    return _owned_simple_job(db, current_user, job_id)


@router.post(
    "/simple/jobs/{job_id}/resume",
    response_model=schemas.AssessmentGenerationJobOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def resume_simple_assessment_job(
    job_id: int,
    background_tasks: BackgroundTasks = None,
    current_user: models.User = Depends(RoleChecker(["company"])),
    db: Session = Depends(get_db),
):
    """Retry a failed job or recover one whose worker has gone quiet.

    Terminal successes are a no-op. A still-active job is only recovered after
    a long silence; every run first atomically claims the queued state, so two
    resumptions cannot generate or assign twice.
    """
    job = _owned_simple_job(db, current_user, job_id)
    if job.status == models.AssessmentGenerationJobStatusEnum.succeeded:
        return job
    if (
        job.status == models.AssessmentGenerationJobStatusEnum.running
        and not simple_job_is_stale(job)
    ):
        return job

    job.status = models.AssessmentGenerationJobStatusEnum.queued
    job.stage = "requested"
    job.error = None
    job.finished_at = None
    job.attempts = (job.attempts or 0) + 1
    job.result_summary = {
        **(job.result_summary or {}),
        "flow": "simple",
        "retried": True,
    }
    db.commit()
    db.refresh(job)

    if background_tasks is not None:
        background_tasks.add_task(run_simple_generation_job, job.id)
    return job


@router.get("", response_model=list[schemas.AssessmentOut])
def list_assessments(
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
):
    """List the authenticated company's assessments (admins see all)."""
    query = db.query(models.Assessment)
    if current_user.role != models.RoleEnum.admin:
        company = (
            db.query(models.Company)
            .filter(teams.mine(db, current_user))
            .first()
        )
        if company is None:
            return []
        query = query.filter(models.Assessment.company_id == company.id)
    assessments = query.order_by(models.Assessment.created_at.desc()).all()
    return [_out(a) for a in assessments]


@router.get("/{assessment_id}", response_model=schemas.AssessmentDetailOut)
def get_assessment(
    assessment_id: int,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
):
    """Get one of the company's assessments including its ordered sections."""
    assessment = _owned_assessment(db, current_user, assessment_id)
    return _detail_out(db, assessment)


@router.put("/{assessment_id}", response_model=schemas.AssessmentOut)
def update_assessment(
    assessment_id: int,
    payload: schemas.AssessmentUpdate,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
):
    """Update an assessment the company owns."""
    assessment = _owned_assessment(db, current_user, assessment_id)
    data = payload.model_dump(exclude_unset=True)

    # A partial update must be validated against the stored window, not just
    # against the fields present in this request (the schema can only see the
    # pair when both are sent together).
    for key in ("starts_at", "ends_at"):
        if data.get(key):
            data[key] = _naive_utc(data[key])
    merged_starts_at = data.get("starts_at", assessment.starts_at)
    merged_ends_at = data.get("ends_at", assessment.ends_at)
    if (
        merged_starts_at is not None
        and merged_ends_at is not None
        and merged_ends_at < merged_starts_at
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="ends_at must be on or after starts_at",
        )

    # The attempt deadline is derived live from the duration and window, so
    # once an attempt is in progress those fields must not move: shrinking the
    # duration or pulling ends_at forward would expire an active attempt early,
    # and stretching them would retroactively grant extra time.
    window_changed = any(
        field in data and data[field] != getattr(assessment, field)
        for field in ("duration_minutes", "starts_at", "ends_at")
    )
    if window_changed:
        # Lock the assessment row first (same order as delete/assign) before the
        # window guard locks the assignment rows, so the two lock paths can never
        # cross and deadlock.
        assessment = _lock_assessment(db, assessment)
        _ensure_window_editable(db, assessment)

    # Enforce the minimum content only when the update actually publishes the
    # assessment; editing an already-published or still-draft one is untouched.
    new_status = data.get("status", assessment.status)
    if (
        new_status == models.CompanyAssessmentStatusEnum.published
        and assessment.status != models.CompanyAssessmentStatusEnum.published
    ):
        _ensure_publishable(db, assessment)

    for field, value in data.items():
        setattr(assessment, field, value)
    db.commit()
    db.refresh(assessment)
    return _out(assessment)


@router.delete("/{assessment_id}", status_code=204)
def delete_assessment(
    assessment_id: int,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
):
    """Delete an assessment the company owns (sections/assignments cascade).

    Rejected with 409 once any candidate has started or submitted an attempt,
    so an active exam or recorded result can never be destroyed.
    """
    assessment = _owned_assessment(db, current_user, assessment_id)
    # Take the assessment row lock first (same order as assign_candidates) so a
    # concurrent assignment cannot slip an INSERT in between the check and the
    # cascade delete; a row deleted while we waited is gone -> 404.
    assessment = _lock_assessment(db, assessment)
    _ensure_deletable(db, assessment)
    db.delete(assessment)
    db.commit()
    return None


# ---------------------------------------------------------------------------
# Section management
# ---------------------------------------------------------------------------

@router.post(
    "/{assessment_id}/sections",
    response_model=schemas.AssessmentSectionOut,
    status_code=201,
)
def add_section(
    assessment_id: int,
    payload: schemas.AssessmentSectionCreate,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
):
    """Add a section to an assessment, preventing duplicate section ordering."""
    assessment = _owned_assessment(db, current_user, assessment_id)
    _ensure_paper_editable(db, assessment)
    orders = _section_orders(db, assessment.id)
    section_order = payload.section_order if payload.section_order is not None else (
        (max(orders) + 1) if orders else 1
    )
    if section_order in orders:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A section with this section_order already exists",
        )
    section = models.AssessmentSection(
        assessment_id=assessment.id,
        section_type=payload.section_type,
        title=payload.title,
        section_order=section_order,
        marks=payload.marks,
        settings=_section_settings(payload),
    )
    db.add(section)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A section with this section_order already exists",
        )
    db.refresh(section)
    return schemas.AssessmentSectionOut.model_validate(section)


# Declared before "/sections/{section_id}" so the literal "reorder" suffix
# matches reliably.
@router.put(
    "/{assessment_id}/sections/reorder",
    response_model=list[schemas.AssessmentSectionOut],
)
def reorder_sections(
    assessment_id: int,
    payload: schemas.AssessmentSectionReorderIn,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
):
    """Reorder an assessment's sections (each section exactly once)."""
    assessment = _owned_assessment(db, current_user, assessment_id)
    _ensure_paper_editable(db, assessment)
    sections = (
        db.query(models.AssessmentSection)
        .filter(models.AssessmentSection.assessment_id == assessment.id)
        .all()
    )
    by_id = {s.id: s for s in sections}
    if set(by_id) != set(payload.ordered_section_ids):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Reorder must include exactly the sections of this assessment, once each",
        )
    ordered = [by_id[section_id] for section_id in payload.ordered_section_ids]
    # Two-phase reassignment: move every section to a unique temporary
    # (negative) order first, then to its final slot. With a single batched
    # flush the swap would run into the (assessment_id, section_order) unique
    # constraint mid-permutation; the temporary step guarantees every
    # intermediate state is conflict-free.
    for index, section in enumerate(ordered):
        section.section_order = -(index + 1)
    db.flush()
    for index, section in enumerate(ordered):
        section.section_order = index + 1
    db.commit()
    return [schemas.AssessmentSectionOut.model_validate(s) for s in ordered]


@router.put(
    "/{assessment_id}/sections/{section_id}",
    response_model=schemas.AssessmentSectionOut,
)
def update_section(
    assessment_id: int,
    section_id: int,
    payload: schemas.AssessmentSectionUpdate,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
):
    """Update a section, preventing collisions on section_order."""
    assessment = _owned_assessment(db, current_user, assessment_id)
    _ensure_paper_editable(db, assessment)
    section = _owned_section(db, assessment, section_id)
    data = payload.model_dump(exclude_unset=True)
    _check_adaptive(data.get("settings", section.settings), data.get("section_type",section.section_type))
    if "voice_round_v1" in (data.get("settings") or {}):
        raise HTTPException(422, "Interview rubrics are server managed")
    if (section.settings or {}).get("voice_round_v1") and (
        "settings" in data or data.get("section_type", section.section_type) != section.section_type
    ):
        raise HTTPException(409, "Create a new section to replace this interview")
    new_order = data.get("section_order")
    if (
        new_order is not None
        and section.section_order != new_order
        and new_order in _section_orders(db, assessment.id)
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A section with this section_order already exists",
        )
    for field, value in data.items():
        setattr(section, field, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A section with this section_order already exists",
        )
    db.refresh(section)
    return schemas.AssessmentSectionOut.model_validate(section)


@router.delete("/{assessment_id}/sections/{section_id}", status_code=204)
def remove_section(
    assessment_id: int,
    section_id: int,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
):
    """Remove a section from an assessment."""
    assessment = _owned_assessment(db, current_user, assessment_id)
    _ensure_paper_editable(db, assessment)
    section = _owned_section(db, assessment, section_id)
    db.delete(section)
    db.commit()
    return None


# ---------------------------------------------------------------------------
# Candidate assignment management
# ---------------------------------------------------------------------------

def _validated_candidates(
    db: Session, candidate_ids: list[int]
) -> list[models.User]:
    """Return the candidate users for an assignment request.

    Every id must resolve to an existing, active candidate (``user`` role)
    account. Any missing / wrong-role / suspended id fails the whole request
    before anything is written.
    """
    users = (
        db.query(models.User)
        .filter(models.User.id.in_(candidate_ids))
        .all()
    )
    if len(users) != len(candidate_ids):
        raise HTTPException(
            status_code=404, detail="One or more candidate users were not found"
        )
    by_id = {u.id: u for u in users}
    for candidate_id in candidate_ids:
        user = by_id[candidate_id]
        if user.role != models.RoleEnum.user:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only candidate (user) accounts can be assigned",
            )
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot assign a suspended candidate",
            )
    return users


def _owned_assignment(
    db: Session, assessment: models.Assessment, assignment_id: int
) -> models.AssessmentAssignment:
    """Return the assignment only if it belongs to the (already owned) assessment."""
    assignment = (
        db.query(models.AssessmentAssignment)
        .filter(
            models.AssessmentAssignment.id == assignment_id,
            models.AssessmentAssignment.assessment_id == assessment.id,
        )
        .first()
    )
    if assignment is None:
        raise HTTPException(status_code=404, detail="Assignment not found")
    return assignment


def _assignment_out(
    assignment: models.AssessmentAssignment,
    assessment: models.Assessment,
    users_by_id: dict[int, models.User],
) -> schemas.AssessmentAssignmentDetailOut:
    candidate = users_by_id.get(assignment.candidate_id)
    return schemas.AssessmentAssignmentDetailOut(
        id=assignment.id,
        assessment_id=assignment.assessment_id,
        candidate_id=assignment.candidate_id,
        status=assignment.status,
        assigned_at=assignment.assigned_at,
        started_at=assignment.started_at,
        submitted_at=assignment.submitted_at,
        created_at=assignment.created_at,
        updated_at=assignment.updated_at,
        candidate_name=candidate.name if candidate else None,
        candidate_email=candidate.email if candidate and visible(candidate) else None,
        assessment_title=assessment.title if assessment else None,
    )


def _assignment_outs(
    db: Session,
    assessment: models.Assessment,
    assignments: list[models.AssessmentAssignment],
) -> list[schemas.AssessmentAssignmentDetailOut]:
    if not assignments:
        return []
    candidate_ids = {a.candidate_id for a in assignments}
    users = (
        db.query(models.User).filter(models.User.id.in_(candidate_ids)).all()
    )
    users_by_id = {u.id: u for u in users}
    return [
        _assignment_out(a, assessment, users_by_id) for a in assignments
    ]


@router.post(
    "/{assessment_id}/assignments",
    response_model=list[schemas.AssessmentAssignmentDetailOut],
    status_code=201,
)
def assign_candidates(
    assessment_id: int,
    payload: schemas.AssessmentAssignIn,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
):
    """Assign one or more candidates to the company's assessment.

    Applied atomically: every id is validated (exists / candidate role /
    active) and checked against existing assignments before anything is
    written, so an invalid or already-assigned candidate never leaves a
    partially applied set.
    """
    assessment = _owned_assessment(db, current_user, assessment_id)
    # Serialize against a concurrent deletion of the same assessment: take the
    # assessment row lock, then re-check the live state below. If the delete
    # committed first, the lock finds no row and this returns a clean 404.
    assessment = _lock_assessment(db, assessment)

    # Candidates may only be assigned to a live assessment: a draft/closed
    # assessment is not available to candidates, and one whose window has
    # already ended can no longer be started.
    if assessment.status != models.CompanyAssessmentStatusEnum.published:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot assign candidates to an assessment that is not published",
        )
    if assessment.ends_at is not None and models.utc_now_naive() > assessment.ends_at:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot assign candidates to an assessment whose window has ended",
        )

    candidates = _validated_candidates(db, payload.candidate_ids)
    require_applicants(db, assessment.company_id, payload.candidate_ids)

    existing = (
        db.query(models.AssessmentAssignment)
        .filter(
            models.AssessmentAssignment.assessment_id == assessment.id,
            models.AssessmentAssignment.candidate_id.in_(payload.candidate_ids),
        )
        .all()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Candidate(s) already assigned to this assessment",
        )

    try:
        paper_snapshot = build_paper_snapshot(db, assessment)
    except IncompleteAssessmentError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        )

    assignments = [
        models.AssessmentAssignment(
            assessment_id=assessment.id,
            candidate_id=candidate.id,
            paper_snapshot=copy.deepcopy(paper_snapshot),
            paper_version=paper_snapshot["version"],
        )
        for candidate in candidates
    ]
    db.add_all(assignments)

    # Notify each newly assigned candidate, atomically with the assignments:
    # a failed or duplicate request rolls everything back, so a notification
    # can never be persisted without its assignment or duplicated by a retry.
    for candidate in candidates:
        create_notification(
            db,
            candidate.id,
            type=models.NotificationType.assessment,
            title="Assessment Assigned",
            message=(
                f"You've been assigned '{assessment.title}' by "
                f"{assessment.company.name}. {_assessment_window_message(assessment)}"
            ),
            link="/dashboard/company-assessments",
        )

    try:
        db.commit()
    except IntegrityError:
        # A concurrent request duplicated an assignment between our check and
        # the commit; roll back so no partial set remains.
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Candidate(s) already assigned to this assessment",
        )
    for assignment in assignments:
        db.refresh(assignment)
    users_by_id = {u.id: u for u in candidates}
    return [
        _assignment_out(a, assessment, users_by_id) for a in assignments
    ]


@router.get(
    "/{assessment_id}/assignments",
    response_model=list[schemas.AssessmentAssignmentDetailOut],
)
def list_assignments(
    assessment_id: int,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
):
    """List the candidates assigned to the company's assessment."""
    assessment = _owned_assessment(db, current_user, assessment_id)
    assignments = (
        db.query(models.AssessmentAssignment)
        .filter(models.AssessmentAssignment.assessment_id == assessment.id)
        .order_by(models.AssessmentAssignment.assigned_at.desc())
        .all()
    )
    return _assignment_outs(db, assessment, assignments)


@router.get(
    "/{assessment_id}/assignments/{assignment_id}",
    response_model=schemas.AssessmentAssignmentDetailOut,
)
def get_assignment(
    assessment_id: int,
    assignment_id: int,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
):
    """Get one assignment/status detail of the company's assessment."""
    assessment = _owned_assessment(db, current_user, assessment_id)
    assignment = _owned_assignment(db, assessment, assignment_id)
    return _assignment_outs(db, assessment, [assignment])[0]


@router.delete(
    "/{assessment_id}/assignments/{assignment_id}", status_code=204
)
def remove_assignment(
    assessment_id: int,
    assignment_id: int,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
):
    """Remove an assignment only before the candidate has started it.

    The status is re-read under a ``FOR UPDATE`` row lock before the delete,
    because a candidate start is an atomic ``assigned -> in_progress`` update on
    this same row. Checking the status without the lock left a race: a start
    committing between the check and the delete let the DELETE cascade away an
    already-active attempt. Holding the lock makes a concurrent start wait;
    whichever commits first wins (start first -> 409 here, remove first -> the
    start's conditional update matches no row and returns 404).
    """
    assessment = _owned_assessment(db, current_user, assessment_id)
    assignment = _owned_assignment(db, assessment, assignment_id)
    locked = (
        db.query(models.AssessmentAssignment)
        .filter(models.AssessmentAssignment.id == assignment.id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if locked is None:
        raise HTTPException(status_code=404, detail="Assignment not found")
    if locked.status != models.AssessmentAssignmentStatusEnum.assigned:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot remove an assignment once the candidate has started it",
        )
    db.delete(locked)
    db.commit()
    return None
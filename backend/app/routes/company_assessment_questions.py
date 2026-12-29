from datetime import datetime
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.execution import jobs, requests, runtime
from app.rate_limit import check_cost
from app.deps import (
    get_db,
    get_company_for_user,
    require_company_approved,
    get_ai_provider,
)
from app import models, schemas
from app.routes.company_assessments import (
    _ensure_paper_editable,
    _owned_assessment,
    _owned_section,
    company_scoped,
)
from app.services.coding_tests import SUPPORTED_LANGUAGES, time_limit_seconds
from app.services.ai.generation import generate_section_mcqs
from app.services.ai.coding_generation import generate_coding, RunnerOffline
from app.services.ai.provider import (
    AIProvider,
    AIUnavailableError,
    AIRequestError,
    AIResponseError,
    build_company_provider,
)
from app.services.ai.fingerprint import (
    compute_question_fingerprint,
    compute_text_hash,
    is_duplicate_question,
    normalize_question_text,
    normalize_option_text,
)
from app.services.ai.validation import validate_generated_mcq

router = APIRouter(prefix="/assessments", tags=["company-assessment-questions"])


def _finish_generation_job(job, response, requested_count: int) -> None:
    job.provider = response.provider
    job.model = response.model
    job.prompt_version = response.prompt_version
    job.finished_at = datetime.utcnow()
    job.attempts = response.attempts
    generated_count = len(response.questions)
    job.result_summary = {
        "requested_count": requested_count,
        "generated_count": generated_count,
        "rejected_count": len(response.rejected),
        "valid_count": response.total_valid,
        "attempts": response.attempts,
    }
    if generated_count >= requested_count:
        job.status = models.AssessmentGenerationJobStatusEnum.succeeded
    elif generated_count > 0:
        job.status = models.AssessmentGenerationJobStatusEnum.partial
    else:
        job.status = models.AssessmentGenerationJobStatusEnum.failed
        job.error = "No valid questions could be generated satisfying criteria"


def _fail_generation_job(job_id: int, db: Session, error: str) -> None:
    db.rollback()
    job = db.get(models.AssessmentGenerationJob, job_id)
    if job is None:
        return
    job.status = models.AssessmentGenerationJobStatusEnum.failed
    job.error = error
    job.finished_at = datetime.utcnow()
    db.commit()


def _run_generation_job(
    job_id: int,
    section_id: int,
    config: schemas.AssessmentGenerationConfig,
) -> None:
    db = SessionLocal()
    provider = build_company_provider()
    try:
        job = db.get(models.AssessmentGenerationJob, job_id)
        section = db.get(models.AssessmentSection, section_id)
        if job is None or section is None or job.status in (
            models.AssessmentGenerationJobStatusEnum.succeeded,
            models.AssessmentGenerationJobStatusEnum.failed,
            models.AssessmentGenerationJobStatusEnum.cancelled,
        ):
            return
        job.status = models.AssessmentGenerationJobStatusEnum.running
        job.started_at = datetime.utcnow()
        db.commit()
        generate = generate_coding if section.section_type == "coding" else generate_section_mcqs
        response = generate(
            db=db,
            section=section,
            config=config,
            job_id=job_id,
            provider=provider,
        )
        job = db.get(models.AssessmentGenerationJob, job_id)
        _finish_generation_job(job, response, config.question_count)
        db.commit()
    except RunnerOffline:
        _fail_generation_job(job_id, db, "Docker runner unavailable. Start Docker and retry.")
    except AIUnavailableError as exc:
        _fail_generation_job(job_id, db, "Coding provider unavailable. Retry shortly." if config.coding else f"AI service unavailable: {exc}")
    except (AIRequestError, AIResponseError) as exc:
        _fail_generation_job(job_id, db, "Coding provider request failed. Check configuration and quota." if config.coding else f"AI generation failed: {exc}")
    except Exception as exc:
        _fail_generation_job(job_id, db, "Coding validation failed. Retry generation." if config.coding else "Question generation failed. Retry later.")
    finally:
        provider.close()
        db.close()


# ---------------------------------------------------------------------------
# Section -> allowed question type mapping
# ---------------------------------------------------------------------------

def _allowed_question_type(
    section: models.AssessmentSection,
) -> models.AssessmentQuestionTypeEnum | None:
    """The single question type a section can hold, or None for sections with
    no question bank (hr / technical_interview are interview-based)."""
    if section.section_type == models.AssessmentSectionTypeEnum.coding:
        return models.AssessmentQuestionTypeEnum.coding
    if section.section_type in (
        models.AssessmentSectionTypeEnum.aptitude,
        models.AssessmentSectionTypeEnum.technical,
    ):
        return models.AssessmentQuestionTypeEnum.mcq
    return None


# ---------------------------------------------------------------------------
# Ownership guards
# ---------------------------------------------------------------------------

def _question_orders(db: Session, section_id: int) -> list[int]:
    """The question orders currently used by a section."""
    return [
        q.question_order
        for q in (
            db.query(models.AssessmentQuestion)
            .filter(models.AssessmentQuestion.section_id == section_id)
            .all()
        )
    ]


def _owned_question(
    db: Session, section: models.AssessmentSection, question_id: int
) -> models.AssessmentQuestion:
    """Return the question only if it belongs to the (already owned) section."""
    question = (
        db.query(models.AssessmentQuestion)
        .filter(
            models.AssessmentQuestion.id == question_id,
            models.AssessmentQuestion.section_id == section.id,
        )
        .first()
    )
    if question is None:
        raise HTTPException(status_code=404, detail="Question not found")
    return question


def _validate_or_400(question: models.AssessmentQuestion) -> None:
    """Re-validate a row against its question type (final-state guard for
    updates, where the pydantic schema cannot see the stored fields)."""
    try:
        schemas.validate_question_contract(
            question.question_type,
            options=question.options,
            correct_index=question.correct_index,
            hidden_cases=question.hidden_cases,
            sample_cases=question.sample_cases,
            time_limit_seconds=question.time_limit_seconds,
            supported_languages=question.supported_languages,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        )


# ---------------------------------------------------------------------------
# AI Question Generation & Jobs
# ---------------------------------------------------------------------------

@router.post(
    "/{assessment_id}/sections/{section_id}/generate",
    response_model=schemas.AssessmentGenerationJobOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def generate_questions(
    assessment_id: int,
    section_id: int,
    payload: Optional[schemas.AssessmentGenerationConfig] = None,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
    ai_provider: Optional[AIProvider] = Depends(get_ai_provider),
    background_tasks: BackgroundTasks = None,
):
    """Generate AI questions for an assessment section, validate them, detect duplicates,
    and persist them as draft questions."""
    check_cost("ai", current_user.id)
    if payload is None:
        payload = schemas.AssessmentGenerationConfig()

    assessment = _owned_assessment(db, current_user, assessment_id)
    _ensure_paper_editable(db, assessment)
    section = _owned_section(db, assessment, section_id)

    if current_user.role == models.RoleEnum.company:
        company = get_company_for_user(db, current_user)
        require_company_approved(company)

    if section.section_type == models.AssessmentSectionTypeEnum.coding:
        if "question_count" not in payload.model_fields_set:
            payload.question_count = 1
        if "marks_per_question" not in payload.model_fields_set:
            payload.marks_per_question = 10
        if not payload.coding:
            payload.coding = schemas.AssessmentGenerationCodingConfig(languages=["python", "java", "cpp"])
        if payload.question_count > 3 or payload.marks_per_question < 1:
            raise HTTPException(400, "Generate 1-3 coding problems with positive marks per batch")
        if len(payload.topics) > 10 or any(len(topic) > 120 for topic in payload.topics):
            raise HTTPException(400, "Use up to ten short coding topics")

    if section.section_type not in (
        models.AssessmentSectionTypeEnum.coding,
        models.AssessmentSectionTypeEnum.aptitude,
        models.AssessmentSectionTypeEnum.technical,
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This section type does not support AI question generation.",
        )

    if payload.question_count < 1 or payload.question_count > 20:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="question_count must be between 1 and 20",
        )

    now = datetime.utcnow()
    background = background_tasks is not None
    job = models.AssessmentGenerationJob(
        company_id=assessment.company_id,
        assessment_id=assessment.id,
        section_id=section.id,
        created_by=current_user.id,
        status=(
            models.AssessmentGenerationJobStatusEnum.queued
            if background
            else models.AssessmentGenerationJobStatusEnum.running
        ),
        request=payload.model_dump(),
        attempts=1,
        started_at=None if background else now,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    if background_tasks is not None and runtime.accepting(db):
        # A stored job survives a restart, unlike a task of this request.
        jobs.accept(db, "ai_generation", current_user.id, scope=f"generation:{job.id}", generation=job.id,
                    company=assessment.company_id, correlation=requests.number())
        db.commit()
        return schemas.AssessmentGenerationJobOut.model_validate(job)
    if background_tasks is not None:
        background_tasks.add_task(_run_generation_job, job.id, section.id, payload)
        return schemas.AssessmentGenerationJobOut.model_validate(job)

    try:
        generate = generate_coding if section.section_type == "coding" else generate_section_mcqs
        response = generate(
            db=db,
            section=section,
            config=payload,
            job_id=job.id,
            provider=ai_provider,
        )
    except RunnerOffline:
        _fail_generation_job(job.id, db, "Docker runner unavailable")
        raise HTTPException(503, "Docker runner unavailable") from None
    except AIUnavailableError as exc:
        if payload.coding:
            _fail_generation_job(job.id, db, "Coding provider unavailable")
            raise HTTPException(503, "Coding provider unavailable") from None
        db.rollback()
        failed_job = db.get(models.AssessmentGenerationJob, job.id)
        if failed_job:
            failed_job.status = models.AssessmentGenerationJobStatusEnum.failed
            failed_job.error = f"AI service unavailable: {exc}"
            failed_job.finished_at = datetime.utcnow()
            db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"AI service unavailable: {exc}",
        )
    except (AIRequestError, AIResponseError) as exc:
        if payload.coding:
            _fail_generation_job(job.id, db, "Coding provider request failed")
            raise HTTPException(502, "Coding provider request failed") from None
        db.rollback()
        failed_job = db.get(models.AssessmentGenerationJob, job.id)
        if failed_job:
            failed_job.status = models.AssessmentGenerationJobStatusEnum.failed
            failed_job.error = f"AI generation failed: {exc}"
            failed_job.finished_at = datetime.utcnow()
            db.commit()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"AI generation failed: {exc}",
        )
    except Exception as exc:
        db.rollback()
        if payload.coding:
            _fail_generation_job(job.id, db, "Coding generation failed")
            raise HTTPException(500, "Coding generation failed") from None
        failed_job = db.get(models.AssessmentGenerationJob, job.id)
        if failed_job:
            failed_job.status = models.AssessmentGenerationJobStatusEnum.failed
            failed_job.error = "Question generation failed. Retry later."
            failed_job.finished_at = datetime.utcnow()
            db.commit()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Question generation failed. Retry later.",
        )

    job = db.get(models.AssessmentGenerationJob, job.id)
    job.provider = response.provider
    job.model = response.model
    job.prompt_version = response.prompt_version
    job.finished_at = datetime.utcnow()
    job.attempts = response.attempts

    generated_count = len(response.questions)
    rejected_count = len(response.rejected)
    job.result_summary = {
        "requested_count": payload.question_count,
        "generated_count": generated_count,
        "rejected_count": rejected_count,
        "valid_count": response.total_valid,
        "attempts": response.attempts,
    }

    if generated_count >= payload.question_count:
        job.status = models.AssessmentGenerationJobStatusEnum.succeeded
    elif generated_count > 0:
        job.status = models.AssessmentGenerationJobStatusEnum.partial
    else:
        job.status = models.AssessmentGenerationJobStatusEnum.failed
        job.error = "No valid questions could be generated satisfying criteria"

    db.commit()
    db.refresh(job)
    return schemas.AssessmentGenerationJobOut.model_validate(job)


@router.get(
    "/{assessment_id}/sections/{section_id}/generation-jobs",
    response_model=list[schemas.AssessmentGenerationJobOut],
)
def list_generation_jobs(
    assessment_id: int,
    section_id: int,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
):
    """List generation jobs for the specified section."""
    assessment = _owned_assessment(db, current_user, assessment_id)
    section = _owned_section(db, assessment, section_id)
    jobs = (
        db.query(models.AssessmentGenerationJob)
        .filter(
            models.AssessmentGenerationJob.assessment_id == assessment.id,
            models.AssessmentGenerationJob.section_id == section.id,
        )
        .order_by(models.AssessmentGenerationJob.created_at.desc())
        .all()
    )
    return [schemas.AssessmentGenerationJobOut.model_validate(j) for j in jobs]


@router.get(
    "/{assessment_id}/sections/{section_id}/generation-jobs/{job_id}",
    response_model=schemas.AssessmentGenerationJobOut,
)
def get_generation_job(
    assessment_id: int,
    section_id: int,
    job_id: int,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
):
    """Get details for a single generation job."""
    assessment = _owned_assessment(db, current_user, assessment_id)
    section = _owned_section(db, assessment, section_id)
    job = (
        db.query(models.AssessmentGenerationJob)
        .filter(
            models.AssessmentGenerationJob.id == job_id,
            models.AssessmentGenerationJob.assessment_id == assessment.id,
            models.AssessmentGenerationJob.section_id == section.id,
        )
        .first()
    )
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Generation job not found",
        )
    return schemas.AssessmentGenerationJobOut.model_validate(job)


# ---------------------------------------------------------------------------
# Question CRUD
# ---------------------------------------------------------------------------

@router.post(
    "/{assessment_id}/sections/{section_id}/questions",
    response_model=schemas.AssessmentQuestionOut,
    status_code=201,
)
def add_question(
    assessment_id: int,
    section_id: int,
    payload: schemas.AssessmentQuestionCreate,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
):
    """Add a question to one of the company's assessment sections, preventing
    duplicate question ordering."""
    assessment = _owned_assessment(db, current_user, assessment_id)
    _ensure_paper_editable(db, assessment)
    section = _owned_section(db, assessment, section_id)
    allowed = _allowed_question_type(section)
    if allowed is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This section type does not support question bank entries",
        )
    if payload.question_type != allowed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Question type '{payload.question_type.value}' does not match "
                f"the '{section.section_type.value}' section type"
            ),
        )

    orders = _question_orders(db, section.id)
    question_order = (
        payload.question_order
        if payload.question_order is not None
        else ((max(orders) + 1) if orders else 1)
    )
    if question_order in orders:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A question with this question_order already exists",
        )

    question = models.AssessmentQuestion(
        section_id=section.id,
        question_type=payload.question_type,
        question_text=payload.question_text,
        question_order=question_order,
        options=payload.options,
        correct_index=payload.correct_index,
        marks=payload.marks,
        explanation=payload.explanation,
        title=payload.title,
        category=payload.category,
        difficulty=payload.difficulty,
        input_format=payload.input_format,
        output_format=payload.output_format,
        constraints=payload.constraints,
        sample_cases=payload.sample_cases,
        hidden_cases=payload.hidden_cases,
        time_limit_seconds=payload.time_limit_seconds,
        supported_languages=payload.supported_languages,
    )
    if payload.question_type == models.AssessmentQuestionTypeEnum.coding:
        if question.time_limit_seconds is None:
            question.time_limit_seconds = time_limit_seconds()
        if question.supported_languages is None:
            question.supported_languages = list(SUPPORTED_LANGUAGES)
    _validate_or_400(question)

    db.add(question)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A question with this question_order already exists",
        )
    db.refresh(question)
    return schemas.AssessmentQuestionOut.model_validate(question)


@router.get(
    "/{assessment_id}/sections/{section_id}/questions",
    response_model=list[schemas.AssessmentQuestionOut],
)
def list_questions(
    assessment_id: int,
    section_id: int,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
    review_status: Optional[models.AssessmentQuestionReviewStatusEnum] = None,
):
    """List the questions of one of the company's assessment sections, in
    their configured order, optionally filtered by review_status."""
    assessment = _owned_assessment(db, current_user, assessment_id)
    section = _owned_section(db, assessment, section_id)
    query = db.query(models.AssessmentQuestion).filter(
        models.AssessmentQuestion.section_id == section.id
    )
    if review_status is not None:
        query = query.filter(models.AssessmentQuestion.review_status == review_status)
    questions = query.order_by(models.AssessmentQuestion.question_order).all()
    return [schemas.AssessmentQuestionOut.model_validate(q) for q in questions]


# Declared before "/questions/{question_id}" so the literal "reorder" suffix
# matches reliably.
@router.put(
    "/{assessment_id}/sections/{section_id}/questions/reorder",
    response_model=list[schemas.AssessmentQuestionOut],
)
def reorder_questions(
    assessment_id: int,
    section_id: int,
    payload: schemas.AssessmentQuestionReorderIn,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
):
    """Reorder a section's questions (each question exactly once)."""
    assessment = _owned_assessment(db, current_user, assessment_id)
    _ensure_paper_editable(db, assessment)
    section = _owned_section(db, assessment, section_id)
    questions = (
        db.query(models.AssessmentQuestion)
        .filter(models.AssessmentQuestion.section_id == section.id)
        .all()
    )
    by_id = {q.id: q for q in questions}
    if set(by_id) != set(payload.ordered_question_ids):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Reorder must include exactly the questions of this section, once each",
        )
    ordered = [by_id[question_id] for question_id in payload.ordered_question_ids]
    # Two-phase reassignment: move every question to a unique temporary
    # (negative) order first, then to its final slot. A single batched flush
    # would hit the (section_id, question_order) unique constraint mid-
    # permutation; the temporary step guarantees every intermediate state is
    # conflict-free.
    for index, question in enumerate(ordered):
        question.question_order = -(index + 1)
    db.flush()
    for index, question in enumerate(ordered):
        question.question_order = index + 1
    db.commit()
    return [schemas.AssessmentQuestionOut.model_validate(q) for q in ordered]


@router.post(
    "/{assessment_id}/sections/{section_id}/questions/review-batch",
    response_model=list[schemas.AssessmentQuestionOut],
)
def review_questions_batch(
    assessment_id: int,
    section_id: int,
    payload: schemas.QuestionReviewBatchIn,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
):
    """Batch approve or reject questions in a section transactionally."""
    assessment = _owned_assessment(db, current_user, assessment_id)
    _ensure_paper_editable(db, assessment)
    section = _owned_section(db, assessment, section_id)

    # Fetch all questions in question_ids
    questions = (
        db.query(models.AssessmentQuestion)
        .filter(
            models.AssessmentQuestion.section_id == section.id,
            models.AssessmentQuestion.id.in_(payload.question_ids),
        )
        .all()
    )
    found_ids = {q.id for q in questions}
    missing_ids = [qid for qid in payload.question_ids if qid not in found_ids]
    if missing_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Questions not found in this section: {missing_ids}",
        )

    # If approving, verify all questions have validation_status 'valid'
    if payload.review_status == models.AssessmentQuestionReviewStatusEnum.approved:
        invalid_ids = [
            q.id
            for q in questions
            if q.validation_status != models.AssessmentQuestionValidationStatusEnum.valid
        ]
        if invalid_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot approve questions with invalid validation_status: {invalid_ids}",
            )

    now = datetime.utcnow()
    for q in questions:
        q.review_status = payload.review_status
        if payload.review_status == models.AssessmentQuestionReviewStatusEnum.approved:
            q.reviewed_by = current_user.id
            q.reviewed_at = now
        else:
            q.reviewed_by = None
            q.reviewed_at = None

    db.commit()
    for q in questions:
        db.refresh(q)

    by_id = {q.id: q for q in questions}
    ordered = [by_id[qid] for qid in payload.question_ids]
    return [schemas.AssessmentQuestionOut.model_validate(q) for q in ordered]


@router.get(
    "/{assessment_id}/sections/{section_id}/questions/{question_id}",
    response_model=schemas.AssessmentQuestionOut,
)
def get_question(
    assessment_id: int,
    section_id: int,
    question_id: int,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
):
    """Get one question of the company's assessment section."""
    assessment = _owned_assessment(db, current_user, assessment_id)
    section = _owned_section(db, assessment, section_id)
    question = _owned_question(db, section, question_id)
    return schemas.AssessmentQuestionOut.model_validate(question)


@router.patch(
    "/{assessment_id}/sections/{section_id}/questions/{question_id}/review",
    response_model=schemas.AssessmentQuestionOut,
)
def review_question(
    assessment_id: int,
    section_id: int,
    question_id: int,
    payload: schemas.QuestionReviewUpdate,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
):
    """Review an individual question: draft, approved, or rejected."""
    assessment = _owned_assessment(db, current_user, assessment_id)
    _ensure_paper_editable(db, assessment)
    section = _owned_section(db, assessment, section_id)
    question = _owned_question(db, section, question_id)

    if payload.review_status == models.AssessmentQuestionReviewStatusEnum.approved:
        if question.validation_status != models.AssessmentQuestionValidationStatusEnum.valid:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only questions with validation_status 'valid' can be approved",
            )
        question.reviewed_by = current_user.id
        question.reviewed_at = datetime.utcnow()
    else:
        question.reviewed_by = None
        question.reviewed_at = None

    question.review_status = payload.review_status
    db.commit()
    db.refresh(question)
    return schemas.AssessmentQuestionOut.model_validate(question)


@router.put(
    "/{assessment_id}/sections/{section_id}/questions/{question_id}",
    response_model=schemas.AssessmentQuestionOut,
)
def update_question(
    assessment_id: int,
    section_id: int,
    question_id: int,
    payload: schemas.AssessmentQuestionUpdate,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
):
    """Update a question, preventing collisions on question_order, keeping
    the row valid for its question type, and re-validating edited questions."""
    assessment = _owned_assessment(db, current_user, assessment_id)
    _ensure_paper_editable(db, assessment)
    section = _owned_section(db, assessment, section_id)
    question = _owned_question(db, section, question_id)

    data = payload.model_dump(exclude_unset=True)
    new_type = data.get("question_type")
    if new_type is not None and new_type != _allowed_question_type(section):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Question type '{new_type.value}' does not match "
                f"the '{section.section_type.value}' section type"
            ),
        )
    new_order = data.get("question_order")
    if (
        new_order is not None
        and question.question_order != new_order
        and new_order in _question_orders(db, section.id)
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A question with this question_order already exists",
        )

    for field, value in data.items():
        setattr(question, field, value)
    _validate_or_400(question)

    now = datetime.utcnow()
    if question.question_type == models.AssessmentQuestionTypeEnum.mcq:
        other_questions = (
            db.query(models.AssessmentQuestion)
            .filter(
                models.AssessmentQuestion.section_id == section.id,
                models.AssessmentQuestion.id != question.id,
            )
            .all()
        )
        existing_fps = {
            q.content_hash or compute_question_fingerprint(q.question_text, q.options)
            for q in other_questions
        }
        existing_ths = {compute_text_hash(q.question_text) for q in other_questions}
        existing_norm_texts = [
            normalize_question_text(q.question_text)
            for q in other_questions
            if normalize_question_text(q.question_text)
        ]
        existing_records = [
            (
                normalize_question_text(q.question_text),
                [normalize_option_text(o) for o in (q.options or []) if o],
            )
            for q in other_questions
            if normalize_question_text(q.question_text)
        ]

        # Duplicate check against other questions in the section
        dup_check = is_duplicate_question(
            question.question_text,
            question.options or [],
            existing_fingerprints=existing_fps,
            existing_text_hashes=existing_ths,
            existing_normalized_texts=existing_norm_texts,
            existing_question_records=existing_records,
        )
        if dup_check.is_duplicate:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Question update creates a duplicate: {dup_check.reason}",
            )

        # Recalculate content_hash
        question.content_hash = compute_question_fingerprint(
            question.question_text, question.options
        )

        # Revalidate question (math verification + explanation consistency)
        val_res = validate_generated_mcq(
            {
                "question_text": question.question_text,
                "options": question.options,
                "correct_index": question.correct_index,
                "explanation": question.explanation or "Detailed explanation for question.",
                "difficulty": question.difficulty or "medium",
                "topic": question.category or "general",
            },
            verify_math=True,
            existing_fingerprints=existing_fps,
            existing_text_hashes=existing_ths,
            existing_normalized_texts=existing_norm_texts,
            existing_question_records=existing_records,
        )

        if val_res.is_valid:
            question.validation_status = models.AssessmentQuestionValidationStatusEnum.valid
            notes = {"revalidated_at": now.isoformat()}
            if val_res.math_details:
                notes["math"] = val_res.math_details
            question.validation_notes = notes
        else:
            question.validation_status = models.AssessmentQuestionValidationStatusEnum.invalid
            question.validation_notes = {
                "errors": val_res.errors,
                "math": val_res.math_details,
                "revalidated_at": now.isoformat(),
            }

        question.review_status = models.AssessmentQuestionReviewStatusEnum.draft
        question.reviewed_by = None
        question.reviewed_at = None
    else:
        question.content_hash = compute_question_fingerprint(question.question_text)
        if question.source == "ai":
            question.validation_notes = {"edited": True, "review": "Recheck cases after editing."}
        question.review_status = models.AssessmentQuestionReviewStatusEnum.draft
        question.reviewed_by = None
        question.reviewed_at = None

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A question with this question_order already exists",
        )
    db.refresh(question)
    return schemas.AssessmentQuestionOut.model_validate(question)


@router.delete(
    "/{assessment_id}/sections/{section_id}/questions/{question_id}",
    status_code=204,
)
def delete_question(
    assessment_id: int,
    section_id: int,
    question_id: int,
    current_user: models.User = Depends(company_scoped),
    db: Session = Depends(get_db),
):
    """Remove a question from a section."""
    assessment = _owned_assessment(db, current_user, assessment_id)
    _ensure_paper_editable(db, assessment)
    section = _owned_section(db, assessment, section_id)
    question = _owned_question(db, section, question_id)
    db.delete(question)
    db.commit()
    return None
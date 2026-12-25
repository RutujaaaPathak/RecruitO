"""Background execution for one-click simple assessment creation.

The HTTP handler only persists a durable job. All Ollama work, validation and
candidate-visible writes happen here so a slow model never blocks the request.
"""

from __future__ import annotations

import copy
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Optional, Sequence

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import SessionLocal
from app.services.ai.generation import AssessmentMCQGenerator
from app.services.ai.provider import AIProvider, build_company_provider
from app.services.assessment_snapshot import (
    IncompleteAssessmentError,
    build_paper_snapshot,
)
from app.services.notifications import create_notification


SIMPLE_JOB_STAGES = (
    "requested",
    "generating",
    "validating",
    "assigning",
    "completed",
    "failed",
)


class _TimedProvider:
    """Delegate to a provider while accumulating raw model-call time."""

    def __init__(self, provider: AIProvider) -> None:
        self._provider = provider
        self.ollama_seconds = 0.0

    @property
    def provider_name(self) -> str:
        return self._provider.provider_name

    @property
    def model(self) -> str:
        return self._provider.model

    def generate_json(
        self,
        messages: Sequence[Mapping[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        started = time.perf_counter()
        try:
            return self._provider.generate_json(
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
        finally:
            self.ollama_seconds += time.perf_counter() - started

    def __getattr__(self, name: str) -> Any:
        return getattr(self._provider, name)


def _naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _window_message(assessment: models.Assessment) -> str:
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


def require_applicants(db: Session, company_id: int, candidate_ids: list[int]) -> None:
    applicants = (db.query(models.Application.user_id)
                  .join(models.Job, models.Job.id == models.Application.job_id)
                  .filter(models.Job.company_id == company_id,
                          models.Application.user_id.in_(candidate_ids)).distinct().all())
    if {row[0] for row in applicants} != set(candidate_ids):
        raise HTTPException(404, "Select applicants of this company only")


def _validated_candidates(
    db: Session, candidate_ids: list[int]
) -> list[models.User]:
    users = (
        db.query(models.User).filter(models.User.id.in_(candidate_ids)).all()
    )
    if len(users) != len(candidate_ids):
        raise HTTPException(
            status_code=404, detail="One or more candidate users were not found"
        )
    by_id = {user.id: user for user in users}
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


def _parse_simple_request(
    job: models.AssessmentGenerationJob,
) -> tuple[schemas.AssessmentGenerationConfig, dict[str, Any]]:
    request = job.request or {}
    if not isinstance(request.get("generation"), dict) or not isinstance(
        request.get("simple"), dict
    ):
        raise ValueError("Persisted simple assessment job request is invalid")
    config = schemas.AssessmentGenerationConfig.model_validate(
        request["generation"]
    )
    return config, request["simple"]


def _update_job(
    db: Session,
    job_id: int,
    **changes: Any,
) -> None:
    db.query(models.AssessmentGenerationJob).filter(
        models.AssessmentGenerationJob.id == job_id
    ).update(changes, synchronize_session=False)
    db.commit()


def _fail_job(
    db: Session,
    job_id: int,
    error: str,
    timings: dict[str, float],
    requested_count: int | None = None,
) -> None:
    db.rollback()
    summary: dict[str, Any] = {"flow": "simple", "timings": timings}
    if requested_count is not None:
        summary["requested_count"] = requested_count
    _update_job(
        db,
        job_id,
        status=models.AssessmentGenerationJobStatusEnum.failed,
        stage="failed",
        error=error,
        finished_at=datetime.utcnow(),
        result_summary=summary,
    )


def run_simple_generation_job(
    job_id: int,
    *,
    provider: AIProvider | None = None,
    db: Session | None = None,
) -> None:
    """Execute a persisted simple job. Safe to call more than once.

    Only a worker that atomically claims the queued job can perform the work.
    Candidate-visible rows are created in one transaction only after validated
    generation succeeds, so a failed job leaves no partial records.
    """
    owns_db = db is None
    session = db or SessionLocal()
    owns_provider = provider is None
    base_provider = provider or build_company_provider()
    timed_provider = _TimedProvider(base_provider)

    job = session.get(models.AssessmentGenerationJob, job_id)
    if (
        job is None
        or not isinstance(job.request, dict)
        or "simple" not in job.request
        or job.status != models.AssessmentGenerationJobStatusEnum.queued
    ):
        if owns_provider:
            _close_provider(base_provider)
        if owns_db:
            session.close()
        return

    claimed = (
        session.query(models.AssessmentGenerationJob)
        .filter(
            models.AssessmentGenerationJob.id == job_id,
            models.AssessmentGenerationJob.status
            == models.AssessmentGenerationJobStatusEnum.queued,
        )
        .update(
            {
                "status": models.AssessmentGenerationJobStatusEnum.running,
                "stage": "generating",
                "started_at": datetime.utcnow(),
                "error": None,
            },
            synchronize_session=False,
        )
    )
    session.commit()
    if not claimed:
        if owns_provider:
            _close_provider(base_provider)
        if owns_db:
            session.close()
        return

    started_at = time.perf_counter()
    current_stage = "generating"
    requested_count: int | None = None
    timings: dict[str, float] = {}

    def current_timings() -> dict[str, float]:
        total = time.perf_counter() - started_at
        ollama = timed_provider.ollama_seconds
        return {
            "ollama_generation_seconds": round(ollama, 3),
            "validation_seconds": round(max(0.0, total - ollama), 3),
            "assignment_seconds": 0.0,
            "total_seconds": round(total, 3),
        }

    def set_stage(stage: str) -> None:
        nonlocal current_stage
        if stage == current_stage:
            return
        current_stage = stage
        _update_job(session, job_id, stage=stage)

    try:
        job = session.get(models.AssessmentGenerationJob, job_id)
        config, simple = _parse_simple_request(job)
        requested_count = config.question_count
        candidate_ids = [int(value) for value in simple["candidate_ids"]]
        section_type = models.AssessmentSectionTypeEnum(simple["section_type"])
        assessment_type = models.AssessmentTypeEnum(simple["assessment_type"])
        starts_at = _naive_utc(datetime.fromisoformat(simple["starts_at"]))
        duration_minutes = int(simple["duration_minutes"])

        generator = AssessmentMCQGenerator(provider=timed_provider)
        generation_started = time.perf_counter()
        response = generator.generate_mcqs(
            section_type=section_type.value,
            count=config.question_count,
            topics=config.topics,
            difficulty_mix=config.difficulty_mix,
            progress_callback=set_stage,
        )
        generation_seconds = time.perf_counter() - generation_started
        validation_seconds = max(0.0, generation_seconds - timed_provider.ollama_seconds)

        if len(response.questions) != config.question_count:
            raise IncompleteAssessmentError(
                response.failure_reason
                or (
                    f"AI generated {len(response.questions)} valid questions; "
                    f"{config.question_count} were required."
                )
            )

        set_stage("validating")
        set_stage("assigning")
        assignment_started = time.perf_counter()
        require_applicants(session, job.company_id, candidate_ids)
        candidates = _validated_candidates(session, candidate_ids)
        company = session.get(models.Company, job.company_id)
        if company is None:
            raise ValueError("Company no longer exists")

        section_title = (
            "Aptitude" if section_type == models.AssessmentSectionTypeEnum.aptitude else "Technical"
        )
        assessment = models.Assessment(
            company_id=company.id,
            title=simple["title"],
            description=None,
            instructions=None,
            assessment_type=assessment_type,
            status=models.CompanyAssessmentStatusEnum.draft,
            duration_minutes=duration_minutes,
            starts_at=starts_at,
            ends_at=None,
        )
        session.add(assessment)
        session.flush()
        section = models.AssessmentSection(
            assessment_id=assessment.id,
            section_type=section_type,
            title=section_title,
            section_order=1,
            marks=config.question_count,
            settings={"generation": config.model_dump()},
        )
        session.add(section)
        session.flush()

        generator.persist_questions_as_drafts(
            db=session,
            section_id=section.id,
            questions=response.questions,
            marks_per_question=config.marks_per_question,
            job_id=job_id,
            model=response.model,
            prompt_version=response.prompt_version,
        )
        questions = (
            session.query(models.AssessmentQuestion)
            .filter(models.AssessmentQuestion.section_id == section.id)
            .all()
        )
        if len(questions) != config.question_count:
            raise ValueError("Generated question bank is incomplete")

        reviewed_at = datetime.utcnow()
        for question in questions:
            question.review_status = models.AssessmentQuestionReviewStatusEnum.approved
            question.reviewed_by = job.created_by
            question.reviewed_at = reviewed_at

        assessment.status = models.CompanyAssessmentStatusEnum.published
        paper_snapshot = build_paper_snapshot(session, assessment)

        for candidate in candidates:
            session.add(
                models.AssessmentAssignment(
                    assessment_id=assessment.id,
                    candidate_id=candidate.id,
                    paper_snapshot=copy.deepcopy(paper_snapshot),
                    paper_version=paper_snapshot["version"],
                )
            )
            create_notification(
                session,
                candidate.id,
                type=models.NotificationType.assessment,
                title="Assessment Assigned",
                message=(
                    f"You've been assigned '{assessment.title}' by "
                    f"{company.name}. {_window_message(assessment)}"
                ),
                link="/dashboard/company-assessments",
            )

        assignment_seconds = time.perf_counter() - assignment_started
        timings = {
            "ollama_generation_seconds": round(timed_provider.ollama_seconds, 3),
            "validation_seconds": round(validation_seconds, 3),
            "assignment_seconds": round(assignment_seconds, 3),
            "total_seconds": round(time.perf_counter() - started_at, 3),
        }
        finished_job = session.get(models.AssessmentGenerationJob, job_id)
        finished_job.provider = response.provider
        finished_job.model = response.model
        finished_job.prompt_version = response.prompt_version
        finished_job.attempts = max(finished_job.attempts or 1, response.attempts)
        finished_job.assessment_id = assessment.id
        finished_job.section_id = section.id
        finished_job.status = models.AssessmentGenerationJobStatusEnum.succeeded
        finished_job.stage = "completed"
        finished_job.finished_at = datetime.utcnow()
        finished_job.result_summary = {
            "flow": "simple",
            "requested_count": config.question_count,
            "generated_count": len(response.questions),
            "rejected_count": len(response.rejected),
            "valid_count": response.total_valid,
            "attempts": response.attempts,
            "candidate_count": len(candidates),
            "timings": timings,
        }
        session.commit()
    except HTTPException as exc:
        _fail_job(
            session, job_id, str(exc.detail), current_timings(), requested_count
        )
    except IncompleteAssessmentError as exc:
        _fail_job(session, job_id, str(exc), current_timings(), requested_count)
    except IntegrityError:
        _fail_job(
            session,
            job_id,
            "One or more candidates were already assigned",
            current_timings(),
            requested_count,
        )
    except Exception:
        _fail_job(session, job_id, "Generation failed. No assessment was created. Retry later.", current_timings(), requested_count)
    finally:
        if owns_provider:
            _close_provider(base_provider)
        if owns_db:
            session.close()


def _close_provider(provider: AIProvider) -> None:
    close = getattr(provider, "close", None)
    if callable(close):
        close()


def simple_job_is_stale(job: models.AssessmentGenerationJob) -> bool:
    """A running job is recoverable only after a long silence from its worker."""
    if job.status != models.AssessmentGenerationJobStatusEnum.running:
        return False
    reference = job.updated_at or job.started_at or job.created_at
    return reference is None or datetime.utcnow() - reference > timedelta(minutes=10)

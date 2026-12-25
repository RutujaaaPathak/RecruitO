"""Model/schema tests for Phase 2 AI assessment generation persistence."""

from datetime import datetime
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import models, schemas


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _record):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    tables = [
        models.User.__table__,
        models.Company.__table__,
        models.Assessment.__table__,
        models.AssessmentSection.__table__,
        models.AssessmentGenerationJob.__table__,
        models.AssessmentQuestion.__table__,
        models.AssessmentAssignment.__table__,
        models.CandidateTopicPerformance.__table__,
    ]
    models.Base.metadata.create_all(engine, tables=tables)
    session = Session(engine)
    yield session
    session.close()
    engine.dispose()


def _seed(db):
    user = models.User(
        id=1,
        name="Recruiter",
        email="recruiter@example.com",
        password="hashed",
        role=models.RoleEnum.company,
    )
    db.add(user)
    db.flush()
    company = models.Company(id=1, user_id=user.id, name="Acme")
    db.add(company)
    db.flush()
    assessment = models.Assessment(
        id=1, company_id=company.id, title="Backend Screening"
    )
    db.add(assessment)
    db.flush()
    section = models.AssessmentSection(
        id=1,
        assessment_id=assessment.id,
        section_type=models.AssessmentSectionTypeEnum.technical,
        title="Technical",
        section_order=1,
    )
    db.add(section)
    db.flush()
    return user, company, assessment, section


def test_generation_job_defaults_and_request_roundtrip(db):
    user, company, assessment, section = _seed(db)
    job = models.AssessmentGenerationJob(
        company_id=company.id,
        assessment_id=assessment.id,
        section_id=section.id,
        created_by=user.id,
        request={"question_count": 5, "topics": ["python"]},
        provider="ollama",
        model="qwen2.5:7b",
        prompt_version="v1",
    )
    db.add(job)
    db.flush()

    assert job.status == models.AssessmentGenerationJobStatusEnum.queued
    assert job.attempts == 0
    assert job.max_attempts == 3
    assert job.cancel_requested is False
    assert job.started_at is None
    assert job.finished_at is None
    assert job.created_at is not None
    assert job.updated_at is not None
    assert job.request == {"question_count": 5, "topics": ["python"]}


def test_manual_question_defaults_to_valid_approved(db):
    _, _, _, section = _seed(db)
    question = models.AssessmentQuestion(
        section_id=section.id,
        question_type=models.AssessmentQuestionTypeEnum.mcq,
        question_text="What is 2 + 2?",
        question_order=1,
        options=["3", "4", "5", "6"],
        correct_index=1,
        marks=1,
    )
    db.add(question)
    db.flush()

    assert question.source == models.AssessmentQuestionSourceEnum.manual
    assert (
        question.validation_status
        == models.AssessmentQuestionValidationStatusEnum.valid
    )
    assert (
        question.review_status
        == models.AssessmentQuestionReviewStatusEnum.approved
    )
    assert question.content_hash is None
    assert question.generation_job_id is None
    assert question.reviewed_by is None
    assert question.reviewed_at is None
    assert question.model_used is None
    assert question.prompt_version is None
    assert question.generated_at is None


def test_generated_question_provenance_roundtrip(db):
    user, company, assessment, section = _seed(db)
    job = models.AssessmentGenerationJob(
        company_id=company.id,
        assessment_id=assessment.id,
        section_id=section.id,
        created_by=user.id,
    )
    db.add(job)
    db.flush()
    question = models.AssessmentQuestion(
        section_id=section.id,
        question_type=models.AssessmentQuestionTypeEnum.mcq,
        question_text="Which HTTP status means Not Found?",
        question_order=1,
        options=["200", "301", "404", "500"],
        correct_index=2,
        source=models.AssessmentQuestionSourceEnum.ai,
        generation_job_id=job.id,
        content_hash="a" * 64,
        validation_status=models.AssessmentQuestionValidationStatusEnum.needs_review,
        validation_notes={"reason": "independent check mismatch"},
        review_status=models.AssessmentQuestionReviewStatusEnum.draft,
        reviewed_by=user.id,
        reviewed_at=datetime(2026, 1, 2, 3, 4, 5),
        model_used="qwen2.5:7b",
        prompt_version="v1",
        generated_at=datetime(2026, 1, 2, 3, 4, 5),
    )
    db.add(question)
    db.flush()
    db.expire_all()

    loaded = db.get(models.AssessmentQuestion, question.id)
    assert loaded.source == models.AssessmentQuestionSourceEnum.ai
    assert loaded.generation_job_id == job.id
    assert loaded.content_hash == "a" * 64
    assert (
        loaded.validation_status
        == models.AssessmentQuestionValidationStatusEnum.needs_review
    )
    assert loaded.validation_notes == {"reason": "independent check mismatch"}
    assert (
        loaded.review_status
        == models.AssessmentQuestionReviewStatusEnum.draft
    )
    assert loaded.reviewed_by == user.id
    assert loaded.reviewed_at == datetime(2026, 1, 2, 3, 4, 5)
    assert loaded.model_used == "qwen2.5:7b"
    assert loaded.prompt_version == "v1"
    assert loaded.generated_at == datetime(2026, 1, 2, 3, 4, 5)


def test_assignment_paper_snapshot_roundtrip(db):
    user, _, assessment, _ = _seed(db)
    assignment = models.AssessmentAssignment(
        assessment_id=assessment.id, candidate_id=user.id
    )
    db.add(assignment)
    db.flush()
    assert assignment.paper_version == 1
    assert assignment.paper_snapshot is None

    assignment.paper_snapshot = {
        "version": 1,
        "sections": [{"section_id": 1, "questions": [{"question_id": 1}]}],
    }
    db.flush()
    db.expire_all()

    loaded = db.get(models.AssessmentAssignment, assignment.id)
    assert loaded.paper_version == 1
    assert loaded.paper_snapshot == {
        "version": 1,
        "sections": [{"section_id": 1, "questions": [{"question_id": 1}]}],
    }


def test_candidate_topic_performance_defaults_and_unique_constraint(db):
    user, _, _, _ = _seed(db)
    row = models.CandidateTopicPerformance(
        user_id=user.id,
        topic="python",
        section_type=models.AssessmentSectionTypeEnum.technical,
    )
    db.add(row)
    db.flush()

    assert row.attempts == 0
    assert row.correct == 0
    assert row.incorrect == 0
    assert row.total_score == 0
    assert row.maximum_score == 0
    assert row.last_attempt_at is None
    assert row.updated_at is not None

    with pytest.raises(IntegrityError):
        with db.begin_nested():
            db.add(
                models.CandidateTopicPerformance(
                    user_id=user.id,
                    topic="python",
                    section_type=models.AssessmentSectionTypeEnum.technical,
                )
            )
            db.flush()


def test_existing_constraints_and_indexes_are_preserved(db):
    question_constraints = {
        c.name for c in models.AssessmentQuestion.__table__.constraints
    }
    assignment_constraints = {
        c.name for c in models.AssessmentAssignment.__table__.constraints
    }
    question_indexes = {
        i.name for i in models.AssessmentQuestion.__table__.indexes
    }

    assert "uq_assessment_question_order" in question_constraints
    assert "uq_assessment_assignment_candidate" in assignment_constraints
    assert "ix_assessment_questions_section_order" in question_indexes

    _, _, _, section = _seed(db)
    db.add(
        models.AssessmentQuestion(
            section_id=section.id,
            question_type=models.AssessmentQuestionTypeEnum.mcq,
            question_text="Q1",
            question_order=1,
            options=["a", "b"],
            correct_index=0,
        )
    )
    db.flush()
    with pytest.raises(IntegrityError):
        with db.begin_nested():
            db.add(
                models.AssessmentQuestion(
                    section_id=section.id,
                    question_type=models.AssessmentQuestionTypeEnum.mcq,
                    question_text="Q1 duplicate order",
                    question_order=1,
                    options=["a", "b"],
                    correct_index=0,
                )
            )
            db.flush()


def test_generation_schema_defaults_and_validation():
    config = schemas.AssessmentGenerationConfig()
    assert config.enabled is True
    assert config.question_count == 10
    assert config.difficulty_mix == {"easy": 0.3, "medium": 0.5, "hard": 0.2}
    assert config.coding is None

    coding = schemas.AssessmentGenerationCodingConfig()
    assert coding.languages == ["python"]
    assert coding.time_limit_seconds == 5
    assert coding.hidden_case_count == 5

    with pytest.raises(ValidationError):
        schemas.AssessmentGenerationConfig(
            difficulty_mix={"easy": 0.5, "medium": 0.5, "hard": 0.5}
        )
    with pytest.raises(ValidationError):
        schemas.AssessmentGenerationConfig(
            difficulty_mix={"easy": 0.5, "unknown": 0.5}
        )
    with pytest.raises(ValidationError):
        schemas.AssessmentGenerationConfig(topics=["python", "python"])
    with pytest.raises(ValidationError):
        schemas.AssessmentGenerationCodingConfig(languages=["ruby"])


def test_job_out_exposes_model_and_question_out_exposes_provenance():
    now = datetime(2026, 1, 2, 3, 4, 5)
    job = SimpleNamespace(
        id=1,
        company_id=1,
        assessment_id=1,
        section_id=None,
        created_by=1,
        status=models.AssessmentGenerationJobStatusEnum.queued,
        request={"question_count": 5},
        result_summary=None,
        error=None,
        provider="ollama",
        model="qwen2.5:7b",
        prompt_version="v1",
        attempts=0,
        max_attempts=3,
        cancel_requested=False,
        started_at=None,
        finished_at=None,
        created_at=now,
        updated_at=now,
    )
    out = schemas.AssessmentGenerationJobOut.model_validate(job)
    assert out.model == "qwen2.5:7b"
    assert out.status == models.AssessmentGenerationJobStatusEnum.queued

    assert "source" in schemas.AssessmentQuestionOut.model_fields
    assert "validation_status" in schemas.AssessmentQuestionOut.model_fields
    assert "review_status" in schemas.AssessmentQuestionOut.model_fields
    assert "source" not in schemas.CandidateAssessmentQuestionOut.model_fields
    assert (
        "validation_status"
        not in schemas.CandidateAssessmentQuestionOut.model_fields
    )

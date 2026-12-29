"""Comprehensive tests for Phase 4.1: Backend AI Assessment Generation & Review APIs.

Verifies:
1. AI question generation endpoint (POST /assessments/{id}/sections/{sid}/generate)
   - Aptitude MCQ generation
   - Technical MCQ generation
   - Coding sections rejected with HTTP 400
   - Ollama / AI unavailable handling (503)
   - AI request / timeout handling (502)
   - Malformed response handling (502)
   - Partial generation
   - Duplicate question rejection
   - Saved strictly as drafts
   - Job status and result summary tracking
2. Generation job history and detail endpoints
   - Section job history (GET /assessments/{id}/sections/{sid}/generation-jobs)
   - Single job details (GET /assessments/{id}/sections/{sid}/generation-jobs/{job_id})
   - Safe payload audit (no secrets leaked)
3. RBAC & company isolation
   - Candidate role access rejected (403)
   - Unapproved company rejected (403)
   - Cross-company assessment/question access rejected (403/404)
   - Section/assessment mismatch rejected (404)
   - Published assessment uneditable (400)
   - Admin access allowed
4. Individual question review (PATCH /assessments/{id}/sections/{sid}/questions/{qid}/review)
   - Approve valid question (sets reviewer & timestamp)
   - Reject question (clears reviewer metadata)
   - Revert to draft (clears reviewer metadata)
   - Invalid question approval rejected (400)
5. Batch question review (POST /assessments/{id}/sections/{sid}/questions/review-batch)
   - Batch approval
   - Batch rejection
   - Missing/invalid question ID rolls back entire batch (404)
   - Invalid question in batch blocks approval (400)
6. Editing questions with mandatory revalidation (PUT /assessments/{id}/sections/{sid}/questions/{qid})
   - Question edit re-computes content_hash
   - Math & contract revalidation runs
   - Duplicate edit rejected with HTTP 409
   - Review status resets to draft and clears reviewer metadata
   - Candidate secrecy preserved
"""

from datetime import datetime, timedelta
from typing import Any, Mapping, Optional, Sequence
import pytest
from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import models, schemas
from app.services.ai import (
    AIProvider,
    AIRequestError,
    AIResponseError,
    AIUnavailableError,
    compute_question_fingerprint,
)
from app.routes.company_assessment_questions import (
    add_question,
    generate_questions,
    get_generation_job,
    get_question,
    list_generation_jobs,
    list_questions,
    review_question,
    review_questions_batch,
    update_question,
)
from app.routes.company_assessments import (
    add_section,
    create_assessment,
    create_simple_assessment,
    get_assessment,
    get_simple_assessment_job,
    resume_simple_assessment_job,
)
from app.services.simple_assessment_jobs import run_simple_generation_job
from app.routes.candidate_assessments import (
    get_my_assessment,
    list_my_assessments,
)


# ---------------------------------------------------------------------------
# In-memory hermetic DB fixture
# ---------------------------------------------------------------------------

@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _record):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    m = models
    tables = [
        m.User.__table__,
        m.Company.__table__,
        m.Job.__table__,
        m.Application.__table__,
        m.Assessment.__table__,
        m.AssessmentSection.__table__,
        m.AssessmentAssignment.__table__,
        m.AssessmentQuestion.__table__,
        m.AssessmentAnswer.__table__,
        m.AssessmentGenerationJob.__table__,
        m.CandidateTopicPerformance.__table__,
        m.Notification.__table__,
    ]
    m.Base.metadata.create_all(engine, tables=tables)
    s = Session(engine)
    yield s
    s.close()
    engine.dispose()


# ---------------------------------------------------------------------------
# Mock AI Provider
# ---------------------------------------------------------------------------

class ScriptedMockAIProvider(AIProvider):
    """Hermetic scriptable AI provider returning canned responses or raising errors."""

    def __init__(
        self,
        responses: Sequence[dict[str, Any] | Exception] | None = None,
        model_name: str = "qwen2.5:7b",
    ) -> None:
        self._responses = list(responses or [])
        self._model_name = model_name
        self._last_exception: Optional[Exception] = None
        self.call_count = 0
        self.captured_messages: list[Sequence[Mapping[str, str]]] = []

    @property
    def provider_name(self) -> str:
        return "mock_ollama"

    @property
    def model(self) -> str:
        return self._model_name

    def generate_json(
        self,
        messages: Sequence[Mapping[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        self.captured_messages.append(messages)
        self.call_count += 1
        if not self._responses:
            if self._last_exception:
                raise self._last_exception
            raise AIResponseError("No mock responses remaining")
        resp = self._responses.pop(0)
        if isinstance(resp, Exception):
            self._last_exception = resp
            raise resp
        return resp

    def generate_text(
        self,
        messages: Sequence[Mapping[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> str:
        raise NotImplementedError("Text generation not used in question generation")

    def health(self) -> Any:
        return None


# ---------------------------------------------------------------------------
# DB Helpers
# ---------------------------------------------------------------------------

def _user(db, uid, role=models.RoleEnum.company, name=None, active=True):
    u = models.User(
        id=uid,
        name=name or f"User {uid}",
        email=f"user{uid}@example.com",
        password="hashed_pw",
        role=role,
        is_active=active,
    )
    db.add(u)
    db.commit()
    if role == models.RoleEnum.user:
        company = db.query(models.Company).order_by(models.Company.id).first()
        if company:
            job = models.Job(company_id=company.id, title="Synthetic role")
            db.add(job)
            db.flush()
            db.add(models.Application(user_id=u.id, job_id=job.id))
            db.flush()
    return u


def _company(db, user, approved=True):
    c = models.Company(
        id=user.id,
        user_id=user.id,
        name=f"Company {user.id}",
        approved=approved,
    )
    db.add(c)
    db.commit()
    return c


def _assessment(db, company, title="Test Assessment", status=models.CompanyAssessmentStatusEnum.draft):
    a = models.Assessment(
        company_id=company.id,
        title=title,
        description="Assessment Description",
        status=status,
    )
    db.add(a)
    db.commit()
    db.refresh(a)
    return a


def _section(db, assessment, stype=models.AssessmentSectionTypeEnum.aptitude, title=None, order=1):
    sec = models.AssessmentSection(
        assessment_id=assessment.id,
        section_type=stype,
        title=title or f"{stype.value.capitalize()} Section",
        section_order=order,
    )
    db.add(sec)
    db.commit()
    db.refresh(sec)
    return sec


# ---------------------------------------------------------------------------
# Group 1: Generation Endpoint
# ---------------------------------------------------------------------------

def test_generate_aptitude_success(db):
    owner = _user(db, 1)
    company = _company(db, owner)
    assessment = _assessment(db, company)
    section = _section(db, assessment, models.AssessmentSectionTypeEnum.aptitude)

    mock_resp = {
        "questions": [
            {
                "question_text": "What is 15 percent of 200?",
                "options": ["20", "30", "40", "50"],
                "correct_index": 1,
                "explanation": "15% of 200 = 0.15 * 200 = 30. Therefore option B is correct.",
                "difficulty": "easy",
                "topic": "percentages",
            },
            {
                "question_text": "A train travels at 72 km/h. What is its speed in meters per second?",
                "options": ["15 m/s", "20 m/s", "25 m/s", "30 m/s"],
                "correct_index": 1,
                "explanation": "72 * (5/18) = 20 m/s. Therefore the speed is 20 m/s.",
                "difficulty": "medium",
                "topic": "speed_distance_time",
            },
        ]
    }
    provider = ScriptedMockAIProvider([mock_resp])

    config = schemas.AssessmentGenerationConfig(
        question_count=2,
        topics=["percentages", "speed_distance_time"],
        marks_per_question=2,
    )

    job_out = generate_questions(
        assessment.id,
        section.id,
        config,
        current_user=owner,
        db=db,
        ai_provider=provider,
    )

    assert job_out.status == models.AssessmentGenerationJobStatusEnum.succeeded
    assert job_out.assessment_id == assessment.id
    assert job_out.section_id == section.id
    assert job_out.result_summary["requested_count"] == 2
    assert job_out.result_summary["generated_count"] == 2
    assert job_out.result_summary["rejected_count"] == 0

    # Verify questions persisted in DB
    questions = (
        db.query(models.AssessmentQuestion)
        .filter(models.AssessmentQuestion.section_id == section.id)
        .order_by(models.AssessmentQuestion.question_order)
        .all()
    )
    assert len(questions) == 2
    for q in questions:
        assert q.source == models.AssessmentQuestionSourceEnum.ai
        assert q.review_status == models.AssessmentQuestionReviewStatusEnum.draft
        assert q.validation_status == models.AssessmentQuestionValidationStatusEnum.valid
        assert q.generation_job_id == job_out.id
        assert q.marks == 2
        assert q.content_hash is not None
        assert len(q.content_hash) == 64
        assert q.reviewed_by is None
        assert q.reviewed_at is None


def test_generate_technical_success(db):
    owner = _user(db, 2)
    company = _company(db, owner)
    assessment = _assessment(db, company)
    section = _section(db, assessment, models.AssessmentSectionTypeEnum.technical)

    mock_resp = {
        "questions": [
            {
                "question_text": "Which of the following data structures operates on a FIFO basis?",
                "options": ["Stack", "Queue", "Binary Tree", "Max Heap"],
                "correct_index": 1,
                "explanation": "A Queue operates on First-In-First-Out (FIFO) ordering. Therefore option B is correct.",
                "difficulty": "easy",
                "topic": "data_structures",
            }
        ]
    }
    provider = ScriptedMockAIProvider([mock_resp])

    config = schemas.AssessmentGenerationConfig(
        question_count=1,
        topics=["data_structures"],
    )

    job_out = generate_questions(
        assessment.id,
        section.id,
        config,
        current_user=owner,
        db=db,
        ai_provider=provider,
    )

    assert job_out.status == models.AssessmentGenerationJobStatusEnum.succeeded
    assert job_out.result_summary["generated_count"] == 1


def test_generate_coding_section_validates_and_retries(db, monkeypatch):
    from app.services.ai import coding_generation as cg
    from app.services.code_executor import ExecutionResult, TestCaseResult
    owner = _user(db, 3)
    company = _company(db, owner)
    assessment = _assessment(db, company)
    section = _section(db, assessment, models.AssessmentSectionTypeEnum.coding)
    task = dict(
        title="Double a number", question_text="Read one number and output twice its value.",
        input_format="One integer", output_format="One integer", constraints="0 <= n <= 10",
        sample_cases=[dict(input="2", expected="4"), dict(input="3", expected="6")],
        hidden_cases=[dict(input="5", expected="11")],
        oracle_python="x=int(input());print(x+x)", solutions={"python": "print(2*int(input()))"})
    provider = ScriptedMockAIProvider([dict(task, solutions={"python": "print(0)"}), task])
    monkeypatch.setattr(cg, "prepare_code_runner", lambda: None)

    def execute(language, code, cases, time_limit):
        result = ExecutionResult()
        for index, case in enumerate(cases):
            actual = "0" if code == "print(0)" else str(int(case["input"]) * 2)
            passed = actual == case["expected"]
            result.test_results.append(TestCaseResult(
                index, passed, "passed" if passed else "wrong_answer", stdout=actual))
        return result

    monkeypatch.setattr(cg, "execute_code", execute)
    job = generate_questions(
        assessment.id, section.id,
        schemas.AssessmentGenerationConfig(question_count=1, coding={"hidden_case_count": 1}),
        current_user=owner, db=db, ai_provider=provider)
    assert job.status == "succeeded" and provider.call_count == 2
    assert job.result_summary["rejected_count"] == 1
    question = db.query(models.AssessmentQuestion).one()
    assert question.review_status == "draft" and question.source == "ai"
    assert question.hidden_cases == [{"input": "5", "expected": "10"}]
    assert "print(" not in str(question.__dict__)
    assert "print(" not in job.model_dump_json()

    duplicate = dict(task, hidden_cases=[dict(input="2", expected="4")])
    with pytest.raises(ValueError, match="Repeated inputs"):
        cg.verify(cg.Problem.model_validate(duplicate), schemas.AssessmentGenerationCodingConfig(hidden_case_count=1))


def test_generate_coding_batch_limit(db):
    owner = _user(db, 3)
    company = _company(db, owner)
    assessment = _assessment(db, company)
    coding_section = _section(db, assessment, models.AssessmentSectionTypeEnum.coding)

    with pytest.raises(HTTPException) as exc:
        generate_questions(
            assessment.id,
            coding_section.id,
            schemas.AssessmentGenerationConfig(question_count=4),
            current_user=owner,
            db=db,
        )
    assert exc.value.status_code == 400
    assert "1-3 coding problems" in exc.value.detail


def test_generate_unsupported_section_rejected_400(db):
    owner = _user(db, 4)
    company = _company(db, owner)
    assessment = _assessment(db, company)
    hr_section = _section(db, assessment, models.AssessmentSectionTypeEnum.hr)

    with pytest.raises(HTTPException) as exc:
        generate_questions(
            assessment.id,
            hr_section.id,
            schemas.AssessmentGenerationConfig(question_count=1),
            current_user=owner,
            db=db,
        )
    assert exc.value.status_code == 400
    assert "does not support AI question generation" in exc.value.detail


def test_generate_ollama_unavailable_503(db):
    owner = _user(db, 5)
    company = _company(db, owner)
    assessment = _assessment(db, company)
    section = _section(db, assessment, models.AssessmentSectionTypeEnum.aptitude)

    provider = ScriptedMockAIProvider([AIUnavailableError("Connection refused on 11434")])

    with pytest.raises(HTTPException) as exc:
        generate_questions(
            assessment.id,
            section.id,
            schemas.AssessmentGenerationConfig(question_count=1),
            current_user=owner,
            db=db,
            ai_provider=provider,
        )
    assert exc.value.status_code == 503
    assert "AI service unavailable" in exc.value.detail

    # Verify job record updated to failed
    job = (
        db.query(models.AssessmentGenerationJob)
        .filter(models.AssessmentGenerationJob.section_id == section.id)
        .first()
    )
    assert job is not None
    assert job.status == models.AssessmentGenerationJobStatusEnum.failed
    assert "Connection refused" in job.error
    assert job.finished_at is not None


def test_generate_ollama_timeout_502(db):
    owner = _user(db, 6)
    company = _company(db, owner)
    assessment = _assessment(db, company)
    section = _section(db, assessment, models.AssessmentSectionTypeEnum.technical)

    provider = ScriptedMockAIProvider([AIRequestError("Request timed out after 45s")])

    with pytest.raises(HTTPException) as exc:
        generate_questions(
            assessment.id,
            section.id,
            schemas.AssessmentGenerationConfig(question_count=1),
            current_user=owner,
            db=db,
            ai_provider=provider,
        )
    assert exc.value.status_code == 502
    assert "AI generation failed" in exc.value.detail

    job = (
        db.query(models.AssessmentGenerationJob)
        .filter(models.AssessmentGenerationJob.section_id == section.id)
        .first()
    )
    assert job.status == models.AssessmentGenerationJobStatusEnum.failed


def test_generate_malformed_json_502(db):
    owner = _user(db, 7)
    company = _company(db, owner)
    assessment = _assessment(db, company)
    section = _section(db, assessment, models.AssessmentSectionTypeEnum.aptitude)

    provider = ScriptedMockAIProvider([AIResponseError("Model returned invalid JSON syntax")])

    with pytest.raises(HTTPException) as exc:
        generate_questions(
            assessment.id,
            section.id,
            schemas.AssessmentGenerationConfig(question_count=1),
            current_user=owner,
            db=db,
            ai_provider=provider,
        )
    assert exc.value.status_code == 502

    job = (
        db.query(models.AssessmentGenerationJob)
        .filter(models.AssessmentGenerationJob.section_id == section.id)
        .first()
    )
    assert job.status == models.AssessmentGenerationJobStatusEnum.failed


def test_generate_partial_and_duplicate_rejection(db):
    owner = _user(db, 8)
    company = _company(db, owner)
    assessment = _assessment(db, company)
    section = _section(db, assessment, models.AssessmentSectionTypeEnum.aptitude)

    # 1 valid question, 1 duplicate question in response
    mock_resp = {
        "questions": [
            {
                "question_text": "What is 20 percent of 500?",
                "options": ["50", "100", "150", "200"],
                "correct_index": 1,
                "explanation": "20% of 500 is 100. Therefore option B is correct.",
                "difficulty": "easy",
                "topic": "percentages",
            },
            {
                "question_text": "What is 20 percent of 500?",  # Duplicate!
                "options": ["50", "100", "150", "200"],
                "correct_index": 1,
                "explanation": "20% of 500 is 100.",
                "difficulty": "easy",
                "topic": "percentages",
            },
        ]
    }
    provider = ScriptedMockAIProvider([mock_resp])

    job_out = generate_questions(
        assessment.id,
        section.id,
        schemas.AssessmentGenerationConfig(question_count=2, topics=["percentages"]),
        current_user=owner,
        db=db,
        ai_provider=provider,
    )

    # Status should be partial because requested=2 but valid=1
    assert job_out.status == models.AssessmentGenerationJobStatusEnum.partial
    assert job_out.result_summary["requested_count"] == 2
    assert job_out.result_summary["generated_count"] == 1
    assert job_out.result_summary["rejected_count"] == 1

    # Only 1 question was persisted
    questions = (
        db.query(models.AssessmentQuestion)
        .filter(models.AssessmentQuestion.section_id == section.id)
        .all()
    )
    assert len(questions) == 1


def test_generate_auto_approve_always_saved_as_draft(db):
    owner = _user(db, 9)
    company = _company(db, owner)
    assessment = _assessment(db, company)
    section = _section(db, assessment, models.AssessmentSectionTypeEnum.aptitude)

    mock_resp = {
        "questions": [
            {
                "question_text": "What is 10 percent of 100?",
                "options": ["5", "10", "15", "20"],
                "correct_index": 1,
                "explanation": "10% of 100 is 10. Therefore option B is correct.",
                "difficulty": "easy",
                "topic": "percentages",
            }
        ]
    }
    provider = ScriptedMockAIProvider([mock_resp])

    # auto_approve = True in config
    config = schemas.AssessmentGenerationConfig(
        question_count=1,
        auto_approve=True,
    )

    job_out = generate_questions(
        assessment.id,
        section.id,
        config,
        current_user=owner,
        db=db,
        ai_provider=provider,
    )

    # Question MUST still be draft (never auto-approved)
    q = (
        db.query(models.AssessmentQuestion)
        .filter(models.AssessmentQuestion.section_id == section.id)
        .first()
    )
    assert q.review_status == models.AssessmentQuestionReviewStatusEnum.draft
    assert q.reviewed_by is None


def test_generate_question_count_upper_bound(db):
    owner = _user(db, 10)
    company = _company(db, owner)
    assessment = _assessment(db, company)
    section = _section(db, assessment, models.AssessmentSectionTypeEnum.aptitude)

    # question_count > 20 raises ValidationError in Pydantic schema
    with pytest.raises(Exception):
        schemas.AssessmentGenerationConfig(question_count=25)


# ---------------------------------------------------------------------------
# Group 2: Generation Job History & Details
# ---------------------------------------------------------------------------

def test_generation_job_history_and_details(db):
    owner = _user(db, 11)
    company = _company(db, owner)
    assessment = _assessment(db, company)
    sec_a = _section(db, assessment, models.AssessmentSectionTypeEnum.aptitude, "Sec A", 1)
    sec_b = _section(db, assessment, models.AssessmentSectionTypeEnum.aptitude, "Sec B", 2)

    now = datetime.utcnow()
    job1 = models.AssessmentGenerationJob(
        company_id=company.id,
        assessment_id=assessment.id,
        section_id=sec_a.id,
        created_by=owner.id,
        status=models.AssessmentGenerationJobStatusEnum.succeeded,
        request={"question_count": 5},
        result_summary={"requested_count": 5, "generated_count": 5, "rejected_count": 0},
        provider="mock_ollama",
        model="qwen2.5:7b",
        created_at=now,
    )
    job2 = models.AssessmentGenerationJob(
        company_id=company.id,
        assessment_id=assessment.id,
        section_id=sec_b.id,
        created_by=owner.id,
        status=models.AssessmentGenerationJobStatusEnum.failed,
        request={"question_count": 2},
        error="AI failed",
        provider="mock_ollama",
        model="qwen2.5:7b",
        created_at=now,
    )
    db.add_all([job1, job2])
    db.commit()

    # List sec_a jobs
    jobs = list_generation_jobs(assessment.id, sec_a.id, current_user=owner, db=db)
    assert len(jobs) == 1
    assert jobs[0].id == job1.id
    assert jobs[0].status == models.AssessmentGenerationJobStatusEnum.succeeded
    assert jobs[0].result_summary["generated_count"] == 5

    # Get single job
    detail = get_generation_job(assessment.id, sec_a.id, job1.id, current_user=owner, db=db)
    assert detail.id == job1.id
    assert detail.provider == "mock_ollama"
    assert detail.model == "qwen2.5:7b"

    # Mismatched section returns 404
    with pytest.raises(HTTPException) as exc:
        get_generation_job(assessment.id, sec_a.id, job2.id, current_user=owner, db=db)
    assert exc.value.status_code == 404

    # Nonexistent job returns 404
    with pytest.raises(HTTPException) as exc:
        get_generation_job(assessment.id, sec_a.id, 99999, current_user=owner, db=db)
    assert exc.value.status_code == 404


# ---------------------------------------------------------------------------
# Group 3: Authorization & RBAC
# ---------------------------------------------------------------------------

def test_candidate_cannot_generate_or_review(db):
    owner = _user(db, 20)
    company = _company(db, owner)
    assessment = _assessment(db, company)
    section = _section(db, assessment)

    candidate = _user(db, 21, role=models.RoleEnum.user)

    # Candidate blocked from generate
    with pytest.raises(HTTPException) as exc:
        generate_questions(
            assessment.id,
            section.id,
            schemas.AssessmentGenerationConfig(),
            current_user=candidate,
            db=db,
        )
    assert exc.value.status_code == 403

    # Candidate blocked from list generation jobs
    with pytest.raises(HTTPException) as exc:
        list_generation_jobs(assessment.id, section.id, current_user=candidate, db=db)
    assert exc.value.status_code == 403


def test_unapproved_company_cannot_generate(db):
    owner = _user(db, 22)
    unapproved_co = _company(db, owner, approved=False)
    assessment = _assessment(db, unapproved_co)
    section = _section(db, assessment)

    with pytest.raises(HTTPException) as exc:
        generate_questions(
            assessment.id,
            section.id,
            schemas.AssessmentGenerationConfig(),
            current_user=owner,
            db=db,
        )
    assert exc.value.status_code == 403
    assert "pending approval" in exc.value.detail


def test_cross_company_isolation(db):
    owner1 = _user(db, 30)
    co1 = _company(db, owner1)
    a1 = _assessment(db, co1)
    sec1 = _section(db, a1)

    owner2 = _user(db, 31)
    co2 = _company(db, owner2)

    # Company 2 cannot generate on Company 1's assessment
    with pytest.raises(HTTPException) as exc:
        generate_questions(
            a1.id,
            sec1.id,
            schemas.AssessmentGenerationConfig(),
            current_user=owner2,
            db=db,
        )
    assert exc.value.status_code == 403

    # Company 2 cannot view Company 1's generation jobs
    with pytest.raises(HTTPException) as exc:
        list_generation_jobs(a1.id, sec1.id, current_user=owner2, db=db)
    assert exc.value.status_code == 403


def test_admin_can_generate_and_review(db):
    owner = _user(db, 40)
    co = _company(db, owner)
    assessment = _assessment(db, co)
    section = _section(db, assessment)

    admin = _user(db, 41, role=models.RoleEnum.admin)

    mock_resp = {
        "questions": [
            {
                "question_text": "What is 50 percent of 100?",
                "options": ["25", "50", "75", "100"],
                "correct_index": 1,
                "explanation": "50% of 100 is 50. Therefore option B is correct.",
                "difficulty": "easy",
                "topic": "percentages",
            }
        ]
    }
    provider = ScriptedMockAIProvider([mock_resp])

    # Admin successfully generates
    job = generate_questions(
        assessment.id,
        section.id,
        schemas.AssessmentGenerationConfig(question_count=1),
        current_user=admin,
        db=db,
        ai_provider=provider,
    )
    assert job.status == models.AssessmentGenerationJobStatusEnum.succeeded


# ---------------------------------------------------------------------------
# Group 4: Individual & Batch Question Review
# ---------------------------------------------------------------------------

def test_individual_question_review_lifecycle(db):
    owner = _user(db, 50)
    company = _company(db, owner)
    assessment = _assessment(db, company)
    section = _section(db, assessment)

    # Create a draft question
    q = models.AssessmentQuestion(
        section_id=section.id,
        question_type=models.AssessmentQuestionTypeEnum.mcq,
        question_text="What is 10 + 10?",
        question_order=1,
        options=["15", "20", "25", "30"],
        correct_index=1,
        explanation="10 + 10 = 20. Therefore option B is correct.",
        source=models.AssessmentQuestionSourceEnum.ai,
        validation_status=models.AssessmentQuestionValidationStatusEnum.valid,
        review_status=models.AssessmentQuestionReviewStatusEnum.draft,
    )
    db.add(q)
    db.commit()
    db.refresh(q)

    # 1. Approve
    approved = review_question(
        assessment.id,
        section.id,
        q.id,
        schemas.QuestionReviewUpdate(review_status=schemas.AssessmentQuestionReviewStatusEnum.approved),
        current_user=owner,
        db=db,
    )
    assert approved.review_status == schemas.AssessmentQuestionReviewStatusEnum.approved
    assert approved.reviewed_by == owner.id
    assert approved.reviewed_at is not None

    # 2. Reject
    rejected = review_question(
        assessment.id,
        section.id,
        q.id,
        schemas.QuestionReviewUpdate(review_status=schemas.AssessmentQuestionReviewStatusEnum.rejected),
        current_user=owner,
        db=db,
    )
    assert rejected.review_status == schemas.AssessmentQuestionReviewStatusEnum.rejected
    assert rejected.reviewed_by is None
    assert rejected.reviewed_at is None

    # 3. Revert to draft
    draft = review_question(
        assessment.id,
        section.id,
        q.id,
        schemas.QuestionReviewUpdate(review_status=schemas.AssessmentQuestionReviewStatusEnum.draft),
        current_user=owner,
        db=db,
    )
    assert draft.review_status == schemas.AssessmentQuestionReviewStatusEnum.draft
    assert draft.reviewed_by is None
    assert draft.reviewed_at is None


def test_cannot_approve_invalid_question(db):
    owner = _user(db, 51)
    company = _company(db, owner)
    assessment = _assessment(db, company)
    section = _section(db, assessment)

    # Question with validation_status = invalid
    q = models.AssessmentQuestion(
        section_id=section.id,
        question_type=models.AssessmentQuestionTypeEnum.mcq,
        question_text="What is 5 + 5?",
        question_order=1,
        options=["5", "10", "15", "20"],
        correct_index=0,  # Wrong answer!
        explanation="5 + 5 = 10.",
        validation_status=models.AssessmentQuestionValidationStatusEnum.invalid,
        review_status=models.AssessmentQuestionReviewStatusEnum.draft,
    )
    db.add(q)
    db.commit()

    with pytest.raises(HTTPException) as exc:
        review_question(
            assessment.id,
            section.id,
            q.id,
            schemas.QuestionReviewUpdate(review_status=schemas.AssessmentQuestionReviewStatusEnum.approved),
            current_user=owner,
            db=db,
        )
    assert exc.value.status_code == 400
    assert "Only questions with validation_status 'valid' can be approved" in exc.value.detail


def test_batch_review_approval_and_rejection(db):
    owner = _user(db, 52)
    company = _company(db, owner)
    assessment = _assessment(db, company)
    section = _section(db, assessment)

    q1 = models.AssessmentQuestion(
        section_id=section.id,
        question_type=models.AssessmentQuestionTypeEnum.mcq,
        question_text="Question one text here?",
        question_order=1,
        options=["A", "B", "C", "D"],
        correct_index=0,
        validation_status=models.AssessmentQuestionValidationStatusEnum.valid,
        review_status=models.AssessmentQuestionReviewStatusEnum.draft,
    )
    q2 = models.AssessmentQuestion(
        section_id=section.id,
        question_type=models.AssessmentQuestionTypeEnum.mcq,
        question_text="Question two text here?",
        question_order=2,
        options=["A", "B", "C", "D"],
        correct_index=1,
        validation_status=models.AssessmentQuestionValidationStatusEnum.valid,
        review_status=models.AssessmentQuestionReviewStatusEnum.draft,
    )
    db.add_all([q1, q2])
    db.commit()

    # Batch approve
    res = review_questions_batch(
        assessment.id,
        section.id,
        schemas.QuestionReviewBatchIn(
            question_ids=[q1.id, q2.id],
            review_status=schemas.AssessmentQuestionReviewStatusEnum.approved,
        ),
        current_user=owner,
        db=db,
    )
    assert len(res) == 2
    assert all(q.review_status == schemas.AssessmentQuestionReviewStatusEnum.approved for q in res)
    assert all(q.reviewed_by == owner.id for q in res)

    # Batch reject
    res_rej = review_questions_batch(
        assessment.id,
        section.id,
        schemas.QuestionReviewBatchIn(
            question_ids=[q1.id, q2.id],
            review_status=schemas.AssessmentQuestionReviewStatusEnum.rejected,
        ),
        current_user=owner,
        db=db,
    )
    assert all(q.review_status == schemas.AssessmentQuestionReviewStatusEnum.rejected for q in res_rej)
    assert all(q.reviewed_by is None for q in res_rej)


def test_batch_review_invalid_id_rolls_back_entire_batch(db):
    owner = _user(db, 53)
    company = _company(db, owner)
    assessment = _assessment(db, company)
    section = _section(db, assessment)

    q1 = models.AssessmentQuestion(
        section_id=section.id,
        question_type=models.AssessmentQuestionTypeEnum.mcq,
        question_text="Sample valid question text?",
        question_order=1,
        options=["A", "B", "C", "D"],
        correct_index=0,
        validation_status=models.AssessmentQuestionValidationStatusEnum.valid,
        review_status=models.AssessmentQuestionReviewStatusEnum.draft,
    )
    db.add(q1)
    db.commit()

    with pytest.raises(HTTPException) as exc:
        review_questions_batch(
            assessment.id,
            section.id,
            schemas.QuestionReviewBatchIn(
                question_ids=[q1.id, 99999],  # 99999 doesn't exist
                review_status=schemas.AssessmentQuestionReviewStatusEnum.approved,
            ),
            current_user=owner,
            db=db,
        )
    assert exc.value.status_code == 404

    # q1 remains draft (no partial approval)
    db.refresh(q1)
    assert q1.review_status == models.AssessmentQuestionReviewStatusEnum.draft


def test_batch_review_invalid_validation_status_blocks_entire_batch(db):
    owner = _user(db, 54)
    company = _company(db, owner)
    assessment = _assessment(db, company)
    section = _section(db, assessment)

    q_valid = models.AssessmentQuestion(
        section_id=section.id,
        question_type=models.AssessmentQuestionTypeEnum.mcq,
        question_text="Valid question text here?",
        question_order=1,
        options=["A", "B", "C", "D"],
        correct_index=0,
        validation_status=models.AssessmentQuestionValidationStatusEnum.valid,
        review_status=models.AssessmentQuestionReviewStatusEnum.draft,
    )
    q_invalid = models.AssessmentQuestion(
        section_id=section.id,
        question_type=models.AssessmentQuestionTypeEnum.mcq,
        question_text="Invalid question text here?",
        question_order=2,
        options=["A", "B", "C", "D"],
        correct_index=0,
        validation_status=models.AssessmentQuestionValidationStatusEnum.invalid,
        review_status=models.AssessmentQuestionReviewStatusEnum.draft,
    )
    db.add_all([q_valid, q_invalid])
    db.commit()

    with pytest.raises(HTTPException) as exc:
        review_questions_batch(
            assessment.id,
            section.id,
            schemas.QuestionReviewBatchIn(
                question_ids=[q_valid.id, q_invalid.id],
                review_status=schemas.AssessmentQuestionReviewStatusEnum.approved,
            ),
            current_user=owner,
            db=db,
        )
    assert exc.value.status_code == 400
    assert "Cannot approve questions with invalid validation_status" in exc.value.detail

    # Both remain draft
    db.refresh(q_valid)
    assert q_valid.review_status == models.AssessmentQuestionReviewStatusEnum.draft


def test_list_questions_review_status_filter(db):
    owner = _user(db, 55)
    company = _company(db, owner)
    assessment = _assessment(db, company)
    section = _section(db, assessment)

    q1 = models.AssessmentQuestion(
        section_id=section.id,
        question_type=models.AssessmentQuestionTypeEnum.mcq,
        question_text="Question one text?",
        question_order=1,
        options=["A", "B", "C", "D"],
        correct_index=0,
        review_status=models.AssessmentQuestionReviewStatusEnum.draft,
    )
    q2 = models.AssessmentQuestion(
        section_id=section.id,
        question_type=models.AssessmentQuestionTypeEnum.mcq,
        question_text="Question two text?",
        question_order=2,
        options=["A", "B", "C", "D"],
        correct_index=1,
        review_status=models.AssessmentQuestionReviewStatusEnum.approved,
    )
    db.add_all([q1, q2])
    db.commit()

    drafts = list_questions(
        assessment.id,
        section.id,
        current_user=owner,
        db=db,
        review_status=models.AssessmentQuestionReviewStatusEnum.draft,
    )
    assert len(drafts) == 1
    assert drafts[0].id == q1.id

    approved = list_questions(
        assessment.id,
        section.id,
        current_user=owner,
        db=db,
        review_status=models.AssessmentQuestionReviewStatusEnum.approved,
    )
    assert len(approved) == 1
    assert approved[0].id == q2.id


# ---------------------------------------------------------------------------
# Group 5: Editing Generated Questions & Revalidation
# ---------------------------------------------------------------------------

def test_edit_question_revalidation_and_approval_invalidation(db):
    owner = _user(db, 60)
    company = _company(db, owner)
    assessment = _assessment(db, company)
    section = _section(db, assessment)

    # Previously approved question
    orig_q = models.AssessmentQuestion(
        section_id=section.id,
        question_type=models.AssessmentQuestionTypeEnum.mcq,
        question_text="What is 10 plus 10?",
        question_order=1,
        options=["10", "20", "30", "40"],
        correct_index=1,
        explanation="10 + 10 = 20. Therefore option B is correct.",
        source=models.AssessmentQuestionSourceEnum.ai,
        validation_status=models.AssessmentQuestionValidationStatusEnum.valid,
        review_status=models.AssessmentQuestionReviewStatusEnum.approved,
        reviewed_by=owner.id,
        reviewed_at=datetime.utcnow(),
    )
    db.add(orig_q)
    db.commit()
    db.refresh(orig_q)

    # Edit question statement and options
    payload = schemas.AssessmentQuestionUpdate(
        question_text="What is 25 percent of 400?",
        options=["50", "100", "150", "200"],
        correct_index=1,
        explanation="25% of 400 = 0.25 * 400 = 100. Therefore option B is correct.",
    )

    updated = update_question(
        assessment.id,
        section.id,
        orig_q.id,
        payload,
        current_user=owner,
        db=db,
    )

    # 1. Fingerprint recalculated
    expected_fp = compute_question_fingerprint(
        "What is 25 percent of 400?", ["50", "100", "150", "200"]
    )
    assert updated.content_hash == expected_fp

    # 2. Revalidation succeeded
    assert updated.validation_status == models.AssessmentQuestionValidationStatusEnum.valid
    assert "revalidated_at" in updated.validation_notes

    # 3. Previous approval invalidated -> reset to draft
    assert updated.review_status == models.AssessmentQuestionReviewStatusEnum.draft
    assert updated.reviewed_by is None
    assert updated.reviewed_at is None


def test_edit_question_duplicate_rejected_409(db):
    owner = _user(db, 61)
    company = _company(db, owner)
    assessment = _assessment(db, company)
    section = _section(db, assessment)

    q1 = models.AssessmentQuestion(
        section_id=section.id,
        question_type=models.AssessmentQuestionTypeEnum.mcq,
        question_text="What is the speed of light in vacuum?",
        question_order=1,
        options=["3x10^8 m/s", "2x10^8 m/s", "1x10^8 m/s", "4x10^8 m/s"],
        correct_index=0,
        explanation="Speed of light is approximately 3x10^8 m/s in vacuum.",
    )
    q2 = models.AssessmentQuestion(
        section_id=section.id,
        question_type=models.AssessmentQuestionTypeEnum.mcq,
        question_text="What is the acceleration due to gravity?",
        question_order=2,
        options=["9.8 m/s^2", "8.9 m/s^2", "10.5 m/s^2", "7.5 m/s^2"],
        correct_index=0,
        explanation="Acceleration due to gravity is 9.8 m/s^2.",
    )
    db.add_all([q1, q2])
    db.commit()

    # Attempt to edit q2 so it duplicates q1
    payload = schemas.AssessmentQuestionUpdate(
        question_text="What is the speed of light in vacuum?",
        options=["3x10^8 m/s", "2x10^8 m/s", "1x10^8 m/s", "4x10^8 m/s"],
        correct_index=0,
    )

    with pytest.raises(HTTPException) as exc:
        update_question(
            assessment.id,
            section.id,
            q2.id,
            payload,
            current_user=owner,
            db=db,
        )
    assert exc.value.status_code == 409
    assert "creates a duplicate" in exc.value.detail


def test_edit_question_invalid_math_updates_validation_status_invalid(db):
    owner = _user(db, 62)
    company = _company(db, owner)
    assessment = _assessment(db, company)
    section = _section(db, assessment)

    q = models.AssessmentQuestion(
        section_id=section.id,
        question_type=models.AssessmentQuestionTypeEnum.mcq,
        question_text="What is 10 plus 10?",
        question_order=1,
        options=["10", "20", "30", "40"],
        correct_index=1,
        explanation="10 + 10 = 20. Therefore option B is correct.",
    )
    db.add(q)
    db.commit()

    # Recruiter edits question text to 10 + 20, but leaves correct_index pointing to "20"
    payload = schemas.AssessmentQuestionUpdate(
        question_text="What is 10 + 20?",
        options=["10", "20", "30", "40"],
        correct_index=1,  # 20 is wrong for 10 + 20! (correct is 30)
        explanation="10 + 20 = 20.",
    )

    updated = update_question(
        assessment.id,
        section.id,
        q.id,
        payload,
        current_user=owner,
        db=db,
    )

    # Validation status becomes invalid!
    assert updated.validation_status == models.AssessmentQuestionValidationStatusEnum.invalid
    assert "Mathematical verification failed" in str(updated.validation_notes)
    assert updated.review_status == models.AssessmentQuestionReviewStatusEnum.draft

    # Approving this invalid question is strictly blocked!
    with pytest.raises(HTTPException) as exc:
        review_question(
            assessment.id,
            section.id,
            q.id,
            schemas.QuestionReviewUpdate(review_status=schemas.AssessmentQuestionReviewStatusEnum.approved),
            current_user=owner,
            db=db,
        )
    assert exc.value.status_code == 400


def test_candidate_contract_never_exposes_internal_generation_metadata(db):
    owner = _user(db, 70)
    company = _company(db, owner)
    candidate = _user(db, 71, role=models.RoleEnum.user)
    assessment = _assessment(db, company)
    section = _section(db, assessment)

    # Add question with generation metadata
    q = models.AssessmentQuestion(
        section_id=section.id,
        question_type=models.AssessmentQuestionTypeEnum.mcq,
        question_text="What is 100 divided by 2?",
        question_order=1,
        options=["25", "50", "75", "100"],
        correct_index=1,
        explanation="100 / 2 = 50. Therefore option B is correct.",
        source=models.AssessmentQuestionSourceEnum.ai,
        content_hash="a" * 64,
        validation_status=models.AssessmentQuestionValidationStatusEnum.valid,
        validation_notes={"math": "exact", "internal": "secret"},
        review_status=models.AssessmentQuestionReviewStatusEnum.approved,
        model_used="qwen2.5:7b",
    )
    db.add(q)
    db.commit()

    # Assign candidate
    assignment = models.AssessmentAssignment(
        assessment_id=assessment.id,
        candidate_id=candidate.id,
    )
    db.add(assignment)
    db.commit()

    detail = get_my_assessment(assessment.id, candidate, db)
    detail_dict = detail.model_dump()

    # Candidate view must never expose internal generation metadata
    for forbidden in (
        "correct_index",
        "explanation",
        "validation_notes",
        "content_hash",
        "model_used",
        "review_status",
    ):
        assert forbidden not in detail_dict
        for sec in detail.sections:
            assert forbidden not in sec.model_dump()


def _simple_questions():
    return {
        "questions": [
            {
                "question_text": "What is 15 percent of 200?",
                "options": ["20", "30", "40", "50"],
                "correct_index": 1,
                "explanation": "15% of 200 = 0.15 * 200 = 30. Therefore option B is correct.",
                "difficulty": "easy",
                "topic": "percentages",
            },
            {
                "question_text": "A train travels at 72 km/h. What is its speed in meters per second?",
                "options": ["15 m/s", "20 m/s", "25 m/s", "30 m/s"],
                "correct_index": 1,
                "explanation": "72 * (5/18) = 20 m/s. Therefore the speed is 20 m/s.",
                "difficulty": "medium",
                "topic": "speed_distance_time",
            },
        ]
    }


def _exact_count_questions(count: int):
    concepts = (
        "closures",
        "decorators",
        "generators",
        "comprehensions",
        "iterators",
        "inheritance",
        "polymorphism",
        "encapsulation",
        "abstraction",
        "interfaces",
        "indexing",
        "transactions",
        "normalization",
        "concurrency",
        "synchronization",
        "caching",
        "load balancing",
        "message queues",
        "hashing",
        "sorting",
    )
    questions = []
    for index in range(count):
        concept = concepts[index % len(concepts)]
        questions.append(
            {
                "question_text": f"Which software engineering concept best describes the role of {concept} in application design?",
                "options": [
                    f"It defines a standard approach for {concept}",
                    f"It permanently disables {concept}",
                    f"It removes all need for {concept}",
                    f"It randomizes the outcome of {concept}",
                ],
                "correct_index": 0,
                "explanation": f"Option A is correct because it describes the standard purpose of {concept} in application design.",
                "difficulty": ("easy", "medium", "hard")[index % 3],
                "topic": concept,
            }
        )
    return {"questions": questions}


def _queue_simple(payload, owner, db):
    job = create_simple_assessment(payload, current_user=owner, db=db)
    assert job.status == models.AssessmentGenerationJobStatusEnum.queued
    assert job.stage == "requested"
    assert job.assessment_id is None
    return job


def _finish_simple(job_id, provider, db):
    run_simple_generation_job(job_id, provider=provider, db=db)
    db.expire_all()
    return db.get(models.AssessmentGenerationJob, job_id)


@pytest.mark.parametrize("count", [5, 10, 20])
def test_simple_create_generates_exact_requested_count(db, count):
    owner = _user(db, 1)
    _company(db, owner)
    candidate = _user(db, 10, role=models.RoleEnum.user)
    provider = ScriptedMockAIProvider([_exact_count_questions(count)])
    payload = schemas.SimpleAssessmentCreate(
        title="Exact Count Screening",
        assessment_type=models.AssessmentTypeEnum.technical_mcq,
        question_count=count,
        starts_at=datetime.utcnow() + timedelta(days=1),
        candidate_ids=[candidate.id],
    )

    job = _queue_simple(payload, owner, db)
    assert provider.call_count == 0
    assert db.query(models.Assessment).count() == 0

    job = _finish_simple(job.id, provider, db)

    assessment = db.get(models.Assessment, job.assessment_id)
    assert job.status == models.AssessmentGenerationJobStatusEnum.succeeded
    assert job.stage == "completed"
    assert assessment.status == models.CompanyAssessmentStatusEnum.published
    assert provider.call_count == 1
    questions = (
        db.query(models.AssessmentQuestion)
        .filter(models.AssessmentQuestion.section_id == job.section_id)
        .all()
    )
    assert len(questions) == count
    assert all(
        q.review_status == models.AssessmentQuestionReviewStatusEnum.approved
        for q in questions
    )
    assignment = db.query(models.AssessmentAssignment).one()
    assert len(assignment.paper_snapshot["sections"][0]["questions"]) == count


@pytest.mark.parametrize(
    "assessment_type, section_type",
    [
        (models.AssessmentTypeEnum.aptitude, models.AssessmentSectionTypeEnum.aptitude),
        (
            models.AssessmentTypeEnum.technical_mcq,
            models.AssessmentSectionTypeEnum.technical,
        ),
    ],
)
def test_simple_create_publishes_assigns_and_notifies(
    db, assessment_type, section_type
):
    owner = _user(db, 1)
    _company(db, owner)
    candidate = _user(db, 10, role=models.RoleEnum.user)
    provider = ScriptedMockAIProvider([_simple_questions()])
    payload = schemas.SimpleAssessmentCreate(
        title="  Simple Screening  ",
        assessment_type=assessment_type,
        question_count=2,
        starts_at=datetime.utcnow() + timedelta(days=1),
        candidate_ids=[candidate.id],
    )

    job = _queue_simple(payload, owner, db)
    job = _finish_simple(job.id, provider, db)
    result = db.get(models.Assessment, job.assessment_id)

    assert result.title == "Simple Screening"
    assert result.status == models.CompanyAssessmentStatusEnum.published
    assert result.assessment_type == assessment_type
    sections = (
        db.query(models.AssessmentSection)
        .filter(models.AssessmentSection.assessment_id == result.id)
        .all()
    )
    assignments = (
        db.query(models.AssessmentAssignment)
        .filter(models.AssessmentAssignment.assessment_id == result.id)
        .all()
    )
    assert len(sections) == 1
    assert sections[0].section_type == section_type
    assert len(assignments) == 1
    assert assignments[0].candidate_id == candidate.id

    questions = (
        db.query(models.AssessmentQuestion)
        .filter(models.AssessmentQuestion.section_id == sections[0].id)
        .all()
    )
    assert len(questions) == 2
    assert all(
        q.review_status == models.AssessmentQuestionReviewStatusEnum.approved
        for q in questions
    )
    assert all(q.reviewed_by == owner.id for q in questions)

    assignment = db.query(models.AssessmentAssignment).one()
    assert assignment.paper_snapshot is not None
    assert len(assignment.paper_snapshot["sections"][0]["questions"]) == 2

    notifications = db.query(models.Notification).all()
    assert len(notifications) == 1
    assert notifications[0].user_id == candidate.id
    assert notifications[0].title == "Assessment Assigned"
    assert "Simple Screening" in notifications[0].message

    visible = list_my_assessments(candidate, db)
    assert len(visible) == 1
    assert visible[0].id == result.id


def test_simple_create_rejects_partial_generation_without_persisting(db):
    owner = _user(db, 1)
    _company(db, owner)
    candidate = _user(db, 10, role=models.RoleEnum.user)
    partial = _simple_questions()
    partial["questions"] = partial["questions"][:1]
    provider = ScriptedMockAIProvider([partial])
    payload = schemas.SimpleAssessmentCreate(
        title="Partial Screening",
        assessment_type=models.AssessmentTypeEnum.aptitude,
        question_count=2,
        starts_at=datetime.utcnow() + timedelta(days=1),
        candidate_ids=[candidate.id],
    )

    job = _queue_simple(payload, owner, db)
    job = _finish_simple(job.id, provider, db)

    assert job.status == models.AssessmentGenerationJobStatusEnum.failed
    assert job.stage == "failed"
    assert "No assessment was created" in job.error
    assert db.query(models.Assessment).count() == 0
    assert db.query(models.AssessmentSection).count() == 0
    assert db.query(models.AssessmentQuestion).count() == 0
    assert db.query(models.AssessmentAssignment).count() == 0
    assert db.query(models.Notification).count() == 0


def test_simple_create_assigns_multiple_candidates_and_notifies_each(db):
    owner = _user(db, 1)
    _company(db, owner)
    candidates = [
        _user(db, 10, role=models.RoleEnum.user),
        _user(db, 11, role=models.RoleEnum.user),
    ]
    provider = ScriptedMockAIProvider([_simple_questions()])
    payload = schemas.SimpleAssessmentCreate(
        title="Batch Screening",
        assessment_type=models.AssessmentTypeEnum.aptitude,
        question_count=2,
        starts_at=datetime.utcnow() + timedelta(days=1),
        candidate_ids=[candidate.id for candidate in candidates],
    )

    job = _queue_simple(payload, owner, db)
    job = _finish_simple(job.id, provider, db)

    assignments = (
        db.query(models.AssessmentAssignment)
        .filter(models.AssessmentAssignment.assessment_id == job.assessment_id)
        .all()
    )
    assert sorted(assignment.candidate_id for assignment in assignments) == [
        candidate.id for candidate in candidates
    ]
    assignments = db.query(models.AssessmentAssignment).all()
    assert len(assignments) == 2
    assert all(assignment.paper_snapshot is not None for assignment in assignments)
    notifications = db.query(models.Notification).all()
    assert len(notifications) == 2
    assert {notification.user_id for notification in notifications} == {
        candidate.id for candidate in candidates
    }
    for candidate in candidates:
        assert len(list_my_assessments(candidate, db)) == 1


def test_simple_create_rejects_unauthorized_candidate_ids_without_writes(db):
    owner = _user(db, 1)
    _company(db, owner)
    wrong_role = _user(db, 2)
    provider = ScriptedMockAIProvider([_simple_questions()])

    for candidate_ids, expected_status in (
        ([wrong_role.id], status.HTTP_400_BAD_REQUEST),
        ([999], status.HTTP_404_NOT_FOUND),
    ):
        payload = schemas.SimpleAssessmentCreate(
            title="Invalid Candidates",
            assessment_type=models.AssessmentTypeEnum.aptitude,
            question_count=2,
            starts_at=datetime.utcnow() + timedelta(days=1),
            candidate_ids=candidate_ids,
        )
        with pytest.raises(HTTPException) as exc:
            create_simple_assessment(
                payload, current_user=owner, db=db
            )
        assert exc.value.status_code == expected_status
        assert db.query(models.Assessment).count() == 0
        assert db.query(models.AssessmentAssignment).count() == 0
        assert db.query(models.Notification).count() == 0
    assert provider.call_count == 0


def test_simple_create_retry_after_partial_failure_succeeds_without_duplicates(db):
    owner = _user(db, 1)
    _company(db, owner)
    candidate = _user(db, 10, role=models.RoleEnum.user)
    partial = _simple_questions()
    partial["questions"] = partial["questions"][:1]
    payload = schemas.SimpleAssessmentCreate(
        title="Retry Screening",
        assessment_type=models.AssessmentTypeEnum.aptitude,
        question_count=2,
        starts_at=datetime.utcnow() + timedelta(days=1),
        candidate_ids=[candidate.id],
    )

    job = _queue_simple(payload, owner, db)
    job = _finish_simple(job.id, ScriptedMockAIProvider([partial]), db)

    assert job.status == models.AssessmentGenerationJobStatusEnum.failed
    assert db.query(models.Assessment).count() == 0

    resumed = resume_simple_assessment_job(
        job.id, current_user=owner, db=db
    )
    assert resumed.status == models.AssessmentGenerationJobStatusEnum.queued
    assert resumed.attempts == 2

    job = _finish_simple(job.id, ScriptedMockAIProvider([_simple_questions()]), db)
    result = db.get(models.Assessment, job.assessment_id)

    assert result.status == models.CompanyAssessmentStatusEnum.published
    assert db.query(models.AssessmentAssignment).count() == 1
    assert db.query(models.Notification).count() == 1

    no_op = resume_simple_assessment_job(
        job.id, current_user=owner, db=db
    )
    assert no_op.status == models.AssessmentGenerationJobStatusEnum.succeeded
    assert no_op.attempts == 2


def test_simple_create_rejects_duplicate_candidate_ids_without_writes(db):
    owner = _user(db, 1)
    _company(db, owner)
    candidate = _user(db, 10, role=models.RoleEnum.user)

    with pytest.raises(ValidationError):
        schemas.SimpleAssessmentCreate(
            title="Duplicate Candidates",
            assessment_type=models.AssessmentTypeEnum.aptitude,
            question_count=2,
            starts_at=datetime.utcnow() + timedelta(days=1),
            candidate_ids=[candidate.id, candidate.id],
        )

    assert db.query(models.Assessment).count() == 0
    assert db.query(models.AssessmentAssignment).count() == 0
    assert db.query(models.Notification).count() == 0


def test_simple_job_status_endpoint_tracks_progress(db):
    owner = _user(db, 1)
    _company(db, owner)
    candidate = _user(db, 10, role=models.RoleEnum.user)
    payload = schemas.SimpleAssessmentCreate(
        title="Progress Screening",
        assessment_type=models.AssessmentTypeEnum.aptitude,
        question_count=2,
        starts_at=datetime.utcnow() + timedelta(days=1),
        candidate_ids=[candidate.id],
    )

    job = _queue_simple(payload, owner, db)
    assert get_simple_assessment_job(job.id, current_user=owner, db=db).stage == "requested"

    job = _finish_simple(job.id, ScriptedMockAIProvider([_simple_questions()]), db)
    status_job = get_simple_assessment_job(job.id, current_user=owner, db=db)
    assert status_job.status == models.AssessmentGenerationJobStatusEnum.succeeded
    assert status_job.stage == "completed"
    assert status_job.assessment_id == job.assessment_id
    timings = status_job.result_summary["timings"]
    assert set(timings) >= {
        "ollama_generation_seconds",
        "validation_seconds",
        "assignment_seconds",
        "total_seconds",
    }


def test_simple_job_duplicate_worker_run_makes_no_duplicate_assignments(db):
    owner = _user(db, 1)
    _company(db, owner)
    candidate = _user(db, 10, role=models.RoleEnum.user)
    payload = schemas.SimpleAssessmentCreate(
        title="Idempotent Screening",
        assessment_type=models.AssessmentTypeEnum.aptitude,
        question_count=2,
        starts_at=datetime.utcnow() + timedelta(days=1),
        candidate_ids=[candidate.id],
    )

    job = _queue_simple(payload, owner, db)
    first_provider = ScriptedMockAIProvider([_simple_questions()])
    second_provider = ScriptedMockAIProvider([_simple_questions()])
    _finish_simple(job.id, first_provider, db)
    _finish_simple(job.id, second_provider, db)

    assert first_provider.call_count == 1
    assert second_provider.call_count == 0
    assert db.query(models.Assessment).count() == 1
    assert db.query(models.AssessmentAssignment).count() == 1
    assert db.query(models.Notification).count() == 1

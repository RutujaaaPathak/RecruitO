"""Immutable assessment paper snapshot tests (Phase 4.2).

Exercises assignment-time snapshot capture, approved/valid eligibility, section
completeness, per-candidate isolation, snapshot serving/grading after live bank
edits, and the legacy NULL-snapshot fallback against an in-memory SQLite engine
with ``foreign_keys=ON``. No network, no external DB, no Docker execution.
"""
from datetime import datetime, timedelta
import json

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import models, schemas
from app.routes import candidate_assessment_answer as answer_routes
from app.routes.candidate_assessment_answer import (
    get_my_attempt,
    save_assessment_answer,
    submit_assessment,
)
from app.routes.candidate_assessment_start import start_my_assessment
from app.routes.candidate_assessments import (
    get_my_assessment,
    list_my_assessments,
)
from app.routes.company_assessment_results import get_result
from app.routes.company_assessments import assign_candidates
from app.services.code_executor import (
    ExecutionResult,
    TestCaseResult as _TestCase,
)


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _record):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    from app import models as m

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
        m.Notification.__table__,
    ]
    m.Base.metadata.create_all(engine, tables=tables)
    s = Session(engine)
    yield s
    s.close()
    engine.dispose()


def _user(db, id, role=models.RoleEnum.user, name=None):
    u = models.User(
        id=id,
        name=name or f"User {id}",
        email=f"user{id}@recruito.com",
        password="hashed",
        role=role,
        is_active=True,
    )
    db.add(u)
    db.flush()
    if role == models.RoleEnum.user:
        company = db.query(models.Company).order_by(models.Company.id).first()
        if company:
            job = models.Job(company_id=company.id, title="Synthetic role")
            db.add(job)
            db.flush()
            db.add(models.Application(user_id=u.id, job_id=job.id))
            db.flush()
    return u


def _company_user(db, id, name="Recruiter"):
    return _user(db, id, role=models.RoleEnum.company, name=name)


def _company(db, user, name="Acme Recruiting"):
    c = models.Company(user_id=user.id, name=name, approved=True)
    db.add(c)
    db.flush()
    return c


def _assessment(db, company, title="Backend Screening", **kw):
    kw.setdefault("status", models.CompanyAssessmentStatusEnum.published)
    kw.setdefault("duration_minutes", 60)
    kw.setdefault("description", "Original description")
    kw.setdefault("instructions", "Original instructions")
    now = datetime.utcnow()
    kw.setdefault("starts_at", now - timedelta(days=1))
    kw.setdefault("ends_at", now + timedelta(days=30))
    a = models.Assessment(company_id=company.id, title=title, **kw)
    db.add(a)
    db.flush()
    return a


def _section(db, assessment, order, section_type, title=None):
    s = models.AssessmentSection(
        assessment_id=assessment.id,
        section_type=section_type,
        title=title or section_type.value.title(),
        section_order=order,
        marks=10,
    )
    db.add(s)
    db.flush()
    return s


def _mcq(
    db,
    section,
    order,
    text="Stable sort?",
    correct_index=0,
    review_status=models.AssessmentQuestionReviewStatusEnum.approved,
    validation_status=models.AssessmentQuestionValidationStatusEnum.valid,
):
    q = models.AssessmentQuestion(
        section_id=section.id,
        question_type=models.AssessmentQuestionTypeEnum.mcq,
        question_text=text,
        question_order=order,
        options=["Merge sort", "Quick sort", "Heap sort", "Selection sort"],
        correct_index=correct_index,
        marks=5,
        explanation="Merge sort is stable.",
        review_status=review_status,
        validation_status=validation_status,
    )
    db.add(q)
    db.flush()
    return q


def _coding(db, section, order):
    q = models.AssessmentQuestion(
        section_id=section.id,
        question_type=models.AssessmentQuestionTypeEnum.coding,
        question_text="Return indices summing to target.",
        question_order=order,
        title="Two Sum",
        category="arrays",
        difficulty="easy",
        input_format="Line 1: N",
        output_format="Two indices",
        constraints="2 <= N <= 1000",
        sample_cases=[{"input": "4\n2 7 11 15\n9", "expected": "0 1"}],
        hidden_cases=[{"input": "2\n3 3\n6", "expected": "0 1"}],
        time_limit_seconds=5,
        supported_languages=["python", "java"],
        marks=5,
    )
    db.add(q)
    db.flush()
    return q


def _assign(db, assessment, owner, candidate_ids):
    return assign_candidates(
        assessment.id,
        schemas.AssessmentAssignIn(candidate_ids=candidate_ids),
        owner,
        db,
    )


def _reload_assignment(db, assignment):
    db.expire_all()
    return db.get(models.AssessmentAssignment, assignment.id)




@pytest.mark.parametrize("kind", ["hr", "technical_interview"])
def test_spoken_paper_and_private_coaching(db, monkeypatch, kind):
    from app.routes.company_assessments import create_assessment, update_assessment
    from app.services import video_interview
    from io import BytesIO
    from fastapi import UploadFile

    monkeypatch.setenv("GEMINI_API_KEY", "")
    owner = _company_user(db, 1)
    _company(db, owner)
    candidate = _user(db, 10)
    stranger = _user(db, 11)
    test = create_assessment(schemas.AssessmentCreate(
        initial_section=kind, title="Developer", requirement="Python",
        duration_minutes=15, interview_count=2, target_percent=60,
    ), owner, db)
    update_assessment(test.id, schemas.AssessmentUpdate(status="published"), owner, db)
    _assign(db, test, owner, [candidate.id])
    assignment = db.query(models.AssessmentAssignment).one()
    section = db.query(models.AssessmentSection).one()
    section.settings = {}
    db.commit()
    paper = start_my_assessment(test.id, candidate, db)
    assert len(paper.sections[0].questions) == 2
    assert "rubric" not in paper.model_dump_json()
    assert "reference_points" not in paper.model_dump_json()
    with pytest.raises(HTTPException):
        answer_routes.candidate_feedback(test.id, candidate, db)
    monkeypatch.setattr(video_interview, "transcribe_audio", lambda data:
        "In my work experience I used a Python function because it improved results for my team.")
    q = paper.sections[0].questions[0]
    transcript = answer_routes.transcribe_turn(test.id, q.id, UploadFile(BytesIO(b"audio")),
                                                False, candidate, db)
    payload = schemas.SpokenAssessmentAnswer(question_id=q.id, answer_text=transcript["text"],
                                             proof=transcript["proof"])
    with pytest.raises(HTTPException):
        answer_routes.save_turn(test.id, payload.model_copy(update={"answer_text": "changed"}), candidate, db)
    answer_routes.save_turn(test.id, payload, candidate, db)
    submit_assessment(test.id, candidate, db)
    db.expire_all()
    result = get_result(test.id, assignment.id, owner, db)
    assert result.answered_questions == 1 and 0 < result.percentage <= 50
    assert "60%" in result.evaluation_summary
    feedback = answer_routes.candidate_feedback(test.id, candidate, db)
    assert set(feedback) == {"strengths", "practice", "readiness"}
    assert feedback["practice"]
    with pytest.raises(HTTPException):
        answer_routes.candidate_feedback(test.id, stranger, db)


def test_other_company_cannot_assign_applicant(db):
    owner = _company_user(db, 1)
    _company(db, owner)
    candidate = _user(db, 10)
    other = _company_user(db, 2)
    assessment = _assessment(db, _company(db, other, name="Other"))
    section = _section(db, assessment, 1, models.AssessmentSectionTypeEnum.technical)
    _mcq(db, section, 1)
    with pytest.raises(HTTPException) as exc:
        _assign(db, assessment, other, [candidate.id])
    assert exc.value.status_code == 404
    assert not db.query(models.AssessmentAssignment).count()


def test_assignment_snapshot_contains_only_approved_valid_questions(db):
    owner = _company_user(db, 1)
    company = _company(db, owner)
    candidate = _user(db, 10)
    assessment = _assessment(db, company)
    aptitude = _section(
        db, assessment, 1, models.AssessmentSectionTypeEnum.aptitude, "Aptitude"
    )
    technical = _section(
        db, assessment, 2, models.AssessmentSectionTypeEnum.technical, "Technical"
    )
    approve = _mcq(db, aptitude, 1, text="Approved")
    _mcq(
        db,
        aptitude,
        2,
        text="Draft",
        review_status=models.AssessmentQuestionReviewStatusEnum.draft,
    )
    _mcq(
        db,
        aptitude,
        3,
        text="Rejected",
        review_status=models.AssessmentQuestionReviewStatusEnum.rejected,
    )
    _mcq(
        db,
        aptitude,
        4,
        text="Invalid",
        validation_status=models.AssessmentQuestionValidationStatusEnum.invalid,
    )
    technical_ok = _mcq(db, technical, 1, text="Approved technical", correct_index=1)

    _assign(db, assessment, owner, [candidate.id])
    assignment = _reload_assignment(
        db,
        db.query(models.AssessmentAssignment).one(),
    )

    snapshot = assignment.paper_snapshot
    json.dumps(snapshot)
    assert snapshot["version"] == 1
    assert snapshot["assessment_id"] == assessment.id
    assert snapshot["assessment"]["title"] == "Backend Screening"
    assert snapshot["assessment"]["status"] == "published"
    assert assignment.paper_version == 1
    assert [s["title"] for s in snapshot["sections"]] == ["Aptitude", "Technical"]
    assert [q["id"] for q in snapshot["sections"][0]["questions"]] == [approve.id]
    assert [q["id"] for q in snapshot["sections"][1]["questions"]] == [
        technical_ok.id
    ]


def test_assignment_rejects_question_section_with_no_eligible_question(db):
    owner = _company_user(db, 1)
    company = _company(db, owner)
    candidate = _user(db, 10)
    assessment = _assessment(db, company)
    aptitude = _section(
        db, assessment, 1, models.AssessmentSectionTypeEnum.aptitude, "Aptitude"
    )
    technical = _section(
        db, assessment, 2, models.AssessmentSectionTypeEnum.technical, "Technical"
    )
    _mcq(db, aptitude, 1)
    _mcq(
        db,
        technical,
        1,
        review_status=models.AssessmentQuestionReviewStatusEnum.draft,
    )

    with pytest.raises(HTTPException) as exc:
        _assign(db, assessment, owner, [candidate.id])

    assert exc.value.status_code == 400
    assert "Technical" in exc.value.detail
    assert db.query(models.AssessmentAssignment).count() == 0


def test_assignment_rejects_assessment_without_sections(db):
    owner = _company_user(db, 1)
    company = _company(db, owner)
    candidate = _user(db, 10)
    assessment = _assessment(db, company)

    with pytest.raises(HTTPException) as exc:
        _assign(db, assessment, owner, [candidate.id])

    assert exc.value.status_code == 400
    assert db.query(models.AssessmentAssignment).count() == 0


def test_hr_and_interview_sections_do_not_require_questions(db):
    owner = _company_user(db, 1)
    company = _company(db, owner)
    candidate = _user(db, 10)
    assessment = _assessment(db, company)
    aptitude = _section(
        db, assessment, 1, models.AssessmentSectionTypeEnum.aptitude, "Aptitude"
    )
    _section(db, assessment, 2, models.AssessmentSectionTypeEnum.hr, "HR")
    _section(
        db,
        assessment,
        3,
        models.AssessmentSectionTypeEnum.technical_interview,
        "Technical Interview",
    )
    question = _mcq(db, aptitude, 1)

    _assign(db, assessment, owner, [candidate.id])
    assignment = db.query(models.AssessmentAssignment).one()

    sections = assignment.paper_snapshot["sections"]
    assert [s["title"] for s in sections] == ["Aptitude", "HR", "Technical Interview"]
    assert [q["id"] for q in sections[0]["questions"]] == [question.id]
    assert sections[1]["questions"] == []
    assert sections[2]["questions"] == []


def test_each_assigned_candidate_gets_an_independent_snapshot(db):
    owner = _company_user(db, 1)
    company = _company(db, owner)
    first = _user(db, 10)
    second = _user(db, 11)
    assessment = _assessment(db, company)
    section = _section(
        db, assessment, 1, models.AssessmentSectionTypeEnum.aptitude, "Aptitude"
    )
    _mcq(db, section, 1)

    _assign(db, assessment, owner, [first.id, second.id])
    rows = db.query(models.AssessmentAssignment).order_by(
        models.AssessmentAssignment.candidate_id
    ).all()

    first_snapshot = rows[0].paper_snapshot
    second_snapshot = rows[1].paper_snapshot
    assert first_snapshot is not second_snapshot
    assert first_snapshot["sections"] is not second_snapshot["sections"]

    first_snapshot["sections"][0]["questions"][0]["question_text"] = "Hacked"

    assert (
        second_snapshot["sections"][0]["questions"][0]["question_text"]
        == "Stable sort?"
    )


def test_start_and_detail_use_snapshot_after_live_paper_edits_and_deletion(db):
    owner = _company_user(db, 1)
    company = _company(db, owner)
    candidate = _user(db, 10)
    assessment = _assessment(db, company)
    section = _section(
        db, assessment, 1, models.AssessmentSectionTypeEnum.aptitude, "Aptitude"
    )
    question = _mcq(db, section, 1)
    _assign(db, assessment, owner, [candidate.id])
    assignment = db.query(models.AssessmentAssignment).one()

    assessment.title = "Changed live title"
    assessment.description = "Changed live description"
    assessment.duration_minutes = 5
    assessment.status = models.CompanyAssessmentStatusEnum.closed
    question.question_text = "Changed live question"
    question.options = ["Changed A", "Changed B"]
    db.delete(question)
    db.delete(section)
    db.commit()

    out = start_my_assessment(assessment.id, candidate, db)

    assert out.title == "Backend Screening"
    assert out.description == "Original description"
    assert out.duration_minutes == 60
    assert out.sections[0].title == "Aptitude"
    assert out.sections[0].questions[0].question_text == "Stable sort?"
    assert out.sections[0].questions[0].options[0] == "Merge sort"

    detail = get_my_assessment(assessment.id, candidate, db)
    listed = list_my_assessments(candidate, db)
    assert detail.title == "Backend Screening"
    assert detail.description == "Original description"
    assert detail.duration_minutes == 60
    assert detail.unavailable_reason is None
    assert listed[0].title == "Backend Screening"
    assert listed[0].duration_minutes == 60


def test_answer_snapshot_question_after_live_question_deletion(db):
    owner = _company_user(db, 1)
    company = _company(db, owner)
    candidate = _user(db, 10)
    assessment = _assessment(db, company)
    section = _section(
        db, assessment, 1, models.AssessmentSectionTypeEnum.aptitude, "Aptitude"
    )
    question = _mcq(db, section, 1)
    question_id = question.id
    _assign(db, assessment, owner, [candidate.id])
    assignment = db.query(models.AssessmentAssignment).one()

    db.delete(question)
    db.commit()

    start_my_assessment(assessment.id, candidate, db)
    saved = save_assessment_answer(
        assessment.id,
        schemas.AssessmentAnswerSaveIn(
            question_id=question_id, selected_option=0
        ),
        candidate,
        db,
    )

    assert saved.question_id == question_id
    assert saved.selected_option == 0
    answer = db.query(models.AssessmentAnswer).one()
    assert answer.question_id == question_id
    assert answer.is_correct is True

    attempt = get_my_attempt(assessment.id, candidate, db)
    assert [item.question_id for item in attempt.answers] == [question_id]

    submit_assessment(assessment.id, candidate, db)
    result = get_result(assessment.id, assignment.id, owner, db)
    assert result.total_questions == 1
    assert result.answered_questions == 1
    assert result.total_score == result.maximum_score == 5


def test_mcq_grading_uses_snapshot_after_live_answer_key_changes(db):
    owner = _company_user(db, 1)
    company = _company(db, owner)
    candidate = _user(db, 10)
    assessment = _assessment(db, company)
    section = _section(
        db, assessment, 1, models.AssessmentSectionTypeEnum.aptitude, "Aptitude"
    )
    question = _mcq(db, section, 1, correct_index=0)
    _assign(db, assessment, owner, [candidate.id])
    start_my_assessment(assessment.id, candidate, db)

    question.correct_index = 2
    db.commit()

    first = save_assessment_answer(
        assessment.id,
        schemas.AssessmentAnswerSaveIn(
            question_id=question.id, selected_option=0
        ),
        candidate,
        db,
    )
    second = save_assessment_answer(
        assessment.id,
        schemas.AssessmentAnswerSaveIn(
            question_id=question.id, selected_option=2
        ),
        candidate,
        db,
    )

    answer = db.query(models.AssessmentAnswer).one()
    assert first.selected_option == 0
    assert second.selected_option == 2
    assert answer.is_correct is False


def test_coding_grading_uses_snapshot_after_live_hidden_cases_change(
    db, monkeypatch
):
    owner = _company_user(db, 1)
    company = _company(db, owner)
    candidate = _user(db, 10)
    assessment = _assessment(db, company)
    section = _section(
        db, assessment, 1, models.AssessmentSectionTypeEnum.coding, "Coding"
    )
    question = _coding(db, section, 1)
    _assign(db, assessment, owner, [candidate.id])
    start_my_assessment(assessment.id, candidate, db)

    question.hidden_cases = [{"input": "changed", "expected": "changed"}]
    question.time_limit_seconds = 99
    db.commit()

    captured = {}

    def fake_execute(language, code, cases, time_limit):
        captured["language"] = language
        captured["code"] = code
        captured["cases"] = cases
        captured["time_limit"] = time_limit
        result = ExecutionResult()
        result.test_results = [
            _TestCase(
                case_index=0, passed=True, status="passed", time_ms=3
            )
        ]
        result.total_time_ms = 3
        return result

    monkeypatch.setattr(answer_routes, "execute_code", fake_execute)

    out = save_assessment_answer(
        assessment.id,
        schemas.AssessmentAnswerSaveIn(
            question_id=question.id, language="python", code="print(1)"
        ),
        candidate,
        db,
    )

    assert captured["cases"] == [{"input": "2\n3 3\n6", "expected": "0 1"}]
    assert captured["time_limit"] == 5
    assert "status" not in out.model_dump()
    assert db.query(models.AssessmentAnswer).one().status == "passed"


def test_attempt_and_results_use_snapshot_after_live_marks_and_text_edits(db):
    owner = _company_user(db, 1)
    company = _company(db, owner)
    candidate = _user(db, 10, name="Ada Lovelace")
    assessment = _assessment(db, company)
    section = _section(
        db, assessment, 1, models.AssessmentSectionTypeEnum.aptitude, "Aptitude"
    )
    question = _mcq(db, section, 1, correct_index=0)
    _assign(db, assessment, owner, [candidate.id])
    start_my_assessment(assessment.id, candidate, db)
    save_assessment_answer(
        assessment.id,
        schemas.AssessmentAnswerSaveIn(
            question_id=question.id, selected_option=0
        ),
        candidate,
        db,
    )

    question.question_text = "Changed live question"
    question.marks = 99
    assessment.title = "Changed live title"
    db.commit()

    attempt = get_my_attempt(assessment.id, candidate, db)
    assert attempt.title == "Backend Screening"
    assert attempt.sections[0].questions[0].question_text == "Stable sort?"
    assert attempt.answers[0].selected_option == 0

    result = get_result(assessment.id, db.query(models.AssessmentAssignment).one().id, owner, db)
    assert result.assessment_title == "Backend Screening"
    assert result.total_questions == 1
    assert result.answered_questions == 1
    assert result.total_score == 5
    assert result.maximum_score == 5
    assert result.questions[0].question_text == "Stable sort?"


def test_snapshot_serving_does_not_expose_private_question_data(db):
    owner = _company_user(db, 1)
    company = _company(db, owner)
    candidate = _user(db, 10)
    assessment = _assessment(db, company)
    aptitude = _section(
        db, assessment, 1, models.AssessmentSectionTypeEnum.aptitude, "Aptitude"
    )
    coding = _section(
        db, assessment, 2, models.AssessmentSectionTypeEnum.coding, "Coding"
    )
    _mcq(db, aptitude, 1)
    _coding(db, coding, 1)
    _assign(db, assessment, owner, [candidate.id])

    out = start_my_assessment(assessment.id, candidate, db)
    dumped = out.model_dump()

    assert "correct_index" not in dumped["sections"][0]["questions"][0]
    assert "hidden_cases" not in dumped["sections"][1]["questions"][0]
    assert "explanation" not in dumped["sections"][0]["questions"][0]
    assert "marks" not in dumped["sections"][0]["questions"][0]
    assert out.sections[1].questions[0].sample_cases == [
        {"input": "4\n2 7 11 15\n9", "expected": "0 1"}
    ]


def test_legacy_assignment_without_snapshot_keeps_live_fallback(db):
    owner = _company_user(db, 1)
    company = _company(db, owner)
    candidate = _user(db, 10)
    assessment = _assessment(db, company)
    section = _section(
        db, assessment, 1, models.AssessmentSectionTypeEnum.aptitude, "Aptitude"
    )
    question = _mcq(db, section, 1)
    assignment = models.AssessmentAssignment(
        assessment_id=assessment.id,
        candidate_id=candidate.id,
        paper_snapshot=None,
    )
    db.add(assignment)
    db.commit()

    out = start_my_assessment(assessment.id, candidate, db)
    assert out.sections[0].questions[0].question_text == "Stable sort?"

    save_assessment_answer(
        assessment.id,
        schemas.AssessmentAnswerSaveIn(
            question_id=question.id, selected_option=0
        ),
        candidate,
        db,
    )
    assert db.query(models.AssessmentAnswer).one().is_correct is True

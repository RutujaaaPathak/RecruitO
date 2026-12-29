# pyrefly: ignore [missing-import]

import logging
import time
from types import SimpleNamespace
from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile
from app.services import voice_interview, mock_interview
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.deps import get_db
from app.services import adaptive_irt
from app import models, schemas
from app.routes.candidate_assessments import _my_assignment, candidate_only
from app.routes.candidate_assessment_start import (
    _deadline_at,
    _paper_settings,
    _sections_out,
)
from app.services.assessment_snapshot import find_snapshot_question
from app.services.code_executor import execute_code, validate_code
from app.services.coding_tests import SUPPORTED_LANGUAGES, time_limit_seconds
from app.execution import jobs, requests, runtime
from app.services import attempts
from app.services.grading import verdict

router = APIRouter(
    prefix="/me/assessments", tags=["candidate-assessment-answers"]
)


# ---------------------------------------------------------------------------
# Guards
# ---------------------------------------------------------------------------

def _owned_question(
    db: Session,
    assignment: models.AssessmentAssignment,
    question_id: int,
) -> models.AssessmentQuestion | object:
    """Return the question only if it belongs to the assessment being tried.

    A snapshot assignment is answered strictly from its frozen paper: a
    question from another assessment, an unknown id, or a question that was not
    on the paper is rejected. Legacy assignments with no snapshot keep using the
    live question bank.
    """
    if assignment.paper_snapshot:
        question = find_snapshot_question(assignment.paper_snapshot, question_id)
        if question is None:
            raise HTTPException(
                status_code=400,
                detail="Question does not belong to this assessment",
            )
        return question

    question = (
        db.query(models.AssessmentQuestion)
        .join(
            models.AssessmentSection,
            models.AssessmentQuestion.section_id == models.AssessmentSection.id,
        )
        .filter(
            models.AssessmentQuestion.id == question_id,
            models.AssessmentSection.assessment_id
            == assignment.assessment_id,
        )
        .first()
    )
    if question is None:
        raise HTTPException(
            status_code=400,
            detail="Question does not belong to this assessment",
        )
    return question


def _finalize_if_expired(
    db: Session, assignment: models.AssessmentAssignment
) -> bool:
    """Auto-submit an in-progress attempt whose deadline has passed.

    Returns ``True`` only when this call performed the auto-submit transition
    (the attempt was still in progress and its deadline elapsed). The
    transition is atomic (conditional update) so concurrent requests cannot
    double-finalize. ``submitted_at`` records the actual deadline, not the
    moment the check happened.
    """
    if assignment.status != models.AssessmentAssignmentStatusEnum.in_progress:
        return False
    if assignment.started_at is None:
        return False
    deadline = _deadline_at(_paper_settings(assignment), assignment.started_at)
    if deadline is None or models.utc_now_naive() <= deadline:
        return False
    result = db.execute(
        update(models.AssessmentAssignment)
        .where(
            models.AssessmentAssignment.id == assignment.id,
            models.AssessmentAssignment.status
            == models.AssessmentAssignmentStatusEnum.in_progress,
        )
        .values(
            status=models.AssessmentAssignmentStatusEnum.submitted,
            submitted_at=deadline,
        )
        .execution_options(synchronize_session=False)
    )
    if result.rowcount == 0:
        # A concurrent explicit submit or auto-submit already won the atomic
        # in_progress → submitted transition. Only the winner may notify, so
        # this loser must not: discard its (no-op) work and re-read the final
        # state so callers observe that the attempt is already submitted.
        db.rollback()
        db.refresh(assignment)
        return False
    # The atomic transition above can win exactly once, so the company-facing
    # auto-submit notification is created exactly once too (retries never
    # duplicate it). Built and committed with the transition itself, or later
    # when the last accepted answer is graded.
    _finish(db, assignment, deadline, auto=True)
    db.commit()
    db.refresh(assignment)
    return True


def _finish(db, assignment, at, *, auto):
    """The attempt is over. Tell the company now, or when no grading is open any more."""
    if attempts.close(db, assignment=assignment.id, at=at, auto=auto,
                      grace=runtime.state["mode"] != "off") if jobs.ready(db) else True:
        _notify_company_submission(db, assignment, auto=auto)


def _ensure_accepting_answers(assignment: models.AssessmentAssignment) -> None:
    """Reject save requests against an attempt that must not change."""
    if assignment.status == models.AssessmentAssignmentStatusEnum.assigned:
        raise HTTPException(
            status_code=400, detail="Assessment has not been started"
        )
    if assignment.status == models.AssessmentAssignmentStatusEnum.submitted:
        raise HTTPException(
            status_code=409, detail="Assessment has already been submitted"
        )


def _reload_writable(
    db: Session, assignment: models.AssessmentAssignment
) -> models.AssessmentAssignment:
    """Re-read (and row-lock where supported) the attempt inside the answer
    write transaction, then re-assert it is still ``in_progress`` and before
    its effective deadline.

    The earlier ``_ensure_accepting_answers`` / expiry checks run against a read
    taken before server-side grading: a concurrent submit can commit, or the
    deadline can elapse, after that read but before the answer is written.
    Selecting the row ``FOR UPDATE`` (a no-op on SQLite, whose writes are
    serialized) and repopulating it here makes the final check observe the
    committed state, and the row lock makes a concurrent submission wait for
    this write to commit. The same 400/409 errors as the earlier guards are
    raised, so callers see a consistent rejection.
    """
    locked = (
        db.query(models.AssessmentAssignment)
        .filter(models.AssessmentAssignment.id == assignment.id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if (
        locked is None
        or locked.status == models.AssessmentAssignmentStatusEnum.submitted
    ):
        raise HTTPException(
            status_code=409, detail="Assessment has already been submitted"
        )
    if locked.status == models.AssessmentAssignmentStatusEnum.assigned:
        raise HTTPException(
            status_code=400, detail="Assessment has not been started"
        )
    if locked.started_at is not None:
        deadline = _deadline_at(_paper_settings(locked), locked.started_at)
        if deadline is not None and models.utc_now_naive() > deadline:
            raise HTTPException(
                status_code=409, detail="Assessment deadline has passed"
            )
    return locked


# ---------------------------------------------------------------------------
# Persistence (idempotent upsert per (attempt, question))
# ---------------------------------------------------------------------------

def _upsert_answer(
    db: Session,
    assignment: models.AssessmentAssignment,
    question: models.AssessmentQuestion,
    data: dict,
    began=None,
) -> models.AssessmentAnswer:
    """Write the latest answer for (assignment, question), creating or
    overwriting the single row. IntegrityError (a concurrent request winning
    the insert) retries as an update so duplicates can never accumulate. The
    attempt is re-locked and re-checked here so a submission or expiry that
    happened after the request's earlier read cannot be written past."""
    # MCQ saves acquire the row lock when fetching the paper. No external
    # work or transaction release occurs before this adaptive insert.
    adaptive = adaptive_irt.state(assignment)
    locked = assignment if adaptive and data.get("selected_option") is not None else _reload_writable(db, assignment)
    if adaptive:
        if adaptive["ids"][-1] != question.id or adaptive["stop"]:
            raise HTTPException(409, "Answer already locked. Reopen the attempt.")
        answer = models.AssessmentAnswer(assignment_id=locked.id, question_id=question.id, **data)
        db.add(answer)
        db.flush()
        if adaptive_irt.advance(db, locked):
            locked.status = models.AssessmentAssignmentStatusEnum.submitted
            locked.submitted_at = models.utc_now_naive()
            _notify_company_submission(db, locked, auto=False)
        db.commit()
        db.refresh(answer)
        return answer
    if data.get("code") is not None and jobs.ready(db):
        # A synchronous grade must not replace code that was accepted after it.
        scope = _scope(assignment.id, question.id)
        if began and jobs.newer(db, scope, began):
            raise HTTPException(409, "A newer submission for this question was accepted.")
        jobs.replace(db, scope)
    answer = (
        db.query(models.AssessmentAnswer)
        .filter(
            models.AssessmentAnswer.assignment_id == assignment.id,
            models.AssessmentAnswer.question_id == question.id,
        )
        .first()
    )
    if answer is None:
        answer = models.AssessmentAnswer(
            assignment_id=assignment.id, question_id=question.id, **data
        )
        db.add(answer)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            # The rollback released the guard's row lock; re-assert the attempt
            # is still writable before the retry commits.
            _reload_writable(db, assignment)
            answer = (
                db.query(models.AssessmentAnswer)
                .filter(
                    models.AssessmentAnswer.assignment_id == assignment.id,
                    models.AssessmentAnswer.question_id == question.id,
                )
                .first()
            )
            for field, value in data.items():
                setattr(answer, field, value)
            db.commit()
    else:
        for field, value in data.items():
            setattr(answer, field, value)
        db.commit()
    db.refresh(answer)
    return answer


def _scope(assignment_id, question_id):
    return f"answer:{assignment_id}:{question_id}"


def _answer_out(
    answer: models.AssessmentAnswer, question: models.AssessmentQuestion
) -> schemas.AssessmentAnswerOut:
    """Serialize an answer without leaking private evaluation data.

    Grading verdicts, scores and per-case results are stored for company
    reporting only and are never returned to the candidate.
    """
    return schemas.AssessmentAnswerOut(
        question_id=question.id,
        question_type=question.question_type,
        selected_option=answer.selected_option,
        language=answer.language,
        graded=answer.status != "pending",
        created_at=answer.created_at,
        updated_at=answer.updated_at,
    )


def _submit_out(
    db: Session, assignment: models.AssessmentAssignment
) -> schemas.CandidateAssessmentSubmitOut:
    answered = (
        db.query(models.AssessmentAnswer)
        .filter(models.AssessmentAnswer.assignment_id == assignment.id)
        .count()
    )
    return schemas.CandidateAssessmentSubmitOut(
        attempt_id=assignment.id,
        assessment_id=assignment.assessment_id,
        status=assignment.status,
        submitted_at=assignment.submitted_at,
        answered_count=answered,
        grading_open=sum(attempts.counts(db, assignment=assignment.id)),
    )


def _notify_company_submission(
    db: Session,
    assignment: models.AssessmentAssignment,
    *,
    auto: bool,
) -> None:
    """Queue (without committing) the company-facing submission notification.

    Called only by a request that actually performed the in_progress →
    submitted transition (explicit submit or deadline auto-submit), which is
    atomic and can win exactly once, so a retry or a concurrent request can
    never create a duplicate. The recipient is the owning company's user (from
    the assessment's company row — never from the client), so a notification
    can never land in another company's inbox. The message carries only the
    assessment title and candidate name: never answers, hidden cases, code or
    scores.
    """
    attempts.notify_company(db, assignment, auto)


# ---------------------------------------------------------------------------
# Re-entry: the candidate's own attempt content + saved answers
# ---------------------------------------------------------------------------

@router.get(
    "/{assessment_id}/attempt",
    response_model=schemas.CandidateAssessmentAttemptOut,
)
def get_my_attempt(
    assessment_id: int,
    current_user: models.User = Depends(candidate_only),
    db: Session = Depends(get_db),
):
    """Re-fetch the candidate's own attempt without re-starting the clock.

    Frontend refresh / re-entry needs the full test content (sections +
    questions) plus the candidate's own saved answers; ``start`` returns the
    content only once (it 409s on an already-started attempt) and the answer
    save endpoint persists one question at a time. This endpoint restores that
    exact state from the backend.

    An attempt that was never started is a 400 (candidates must ``start``
    first). An expired in-progress attempt is finalized here — the same atomic
    auto-submit used by the answer/submit paths — and returned as
    ``submitted``. Everything is candidate-safe: only the candidate's own
    answers (never ``is_correct``, ``correct_index``, hidden-case I/O or the
    stored code draft) and never another candidate's data.
    """
    assignment = _my_assignment(db, current_user, assessment_id)
    _finalize_if_expired(db, assignment)

    if assignment.status == models.AssessmentAssignmentStatusEnum.assigned:
        raise HTTPException(
            status_code=400, detail="Assessment has not been started"
        )

    assessment = assignment.assessment
    settings = _paper_settings(assignment)
    answer_rows = [] if adaptive_irt.state(assignment) else (
        db.query(models.AssessmentAnswer)
        .filter(models.AssessmentAnswer.assignment_id == assignment.id)
        .order_by(models.AssessmentAnswer.id)
        .all()
    )
    answers = []
    for answer in answer_rows:
        if assignment.paper_snapshot:
            question = find_snapshot_question(
                assignment.paper_snapshot, answer.question_id
            )
        else:
            question = db.get(models.AssessmentQuestion, answer.question_id)
        if question is not None:
            answers.append(_answer_out(answer, question))

    return schemas.CandidateAssessmentAttemptOut(
        attempt_id=assignment.id,
        assessment_id=assessment.id,
        title=settings.title,
        description=settings.description,
        instructions=settings.instructions,
        company_name=assessment.company.name,
        status=assignment.status,
        duration_minutes=settings.duration_minutes,
        started_at=assignment.started_at,
        deadline_at=_deadline_at(settings, assignment.started_at),
        starts_at=settings.starts_at,
        ends_at=settings.ends_at,
        sections=_sections_out(db, assignment),
        adaptive=adaptive_irt.progress(assignment),
        answers=answers,
        submitted_at=assignment.submitted_at,
        work=requests.open_work(db, assignment=assignment.id),
    )


# ---------------------------------------------------------------------------
# Save / update one answer
# ---------------------------------------------------------------------------

def _release_read_session(db):
    # Only release the read transaction of a request-owned session. Never end
    # a caller's external transaction. Answer writes re-lock and check expiry.
    if db.info.get("request_owned") and not (db.dirty or db.deleted or db.new):
        db.rollback()


def _run_code(db, language, source, cases, limit, scope):
    _release_read_session(db)
    kwargs = {"build_scope":scope} if db.info.get("request_owned") else {}
    result = execute_code(language, source, cases, time_limit=limit, **kwargs)
    # No answer has been written. Retry only a failed sandbox launch/watchdog,
    # never compilation failures, candidate timeouts or completed verdicts.
    if getattr(result, "error", None) == "Sandbox unavailable":
        time.sleep(0.25)
        result = execute_code(language, source, cases, time_limit=limit, **kwargs)
        logging.getLogger("recruito.runner.retry").warning(
            "sandbox retry %s %s", language, "unavailable" if result.error else "completed")
    return result


@router.post("/{assessment_id}/samples")
def run_samples(assessment_id: int, payload: schemas.AssessmentAnswerSaveIn,
                current_user=Depends(candidate_only), db=Depends(get_db), request: Request = None):
    """Run only published examples. Never persist a verdict or return runner logs."""
    if requests.wanted(request, db):
        return _accept_code("assessment_sample", request, db, current_user, assessment_id, payload)
    assignment = _my_assignment(db, current_user, assessment_id)
    if _finalize_if_expired(db, assignment):
        raise HTTPException(409, "Assessment deadline has passed")
    _ensure_accepting_answers(assignment)
    q = _owned_question(db, assignment, payload.question_id)
    if q.question_type != "coding" or not q.sample_cases:
        raise HTTPException(400, "No public examples for this question")
    if payload.language not in (q.supported_languages or SUPPORTED_LANGUAGES):
        raise HTTPException(400, "Unsupported language")
    try:
        validate_code(payload.code, payload.language)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    result = _run_code(db, payload.language, payload.code, q.sample_cases,
                       q.time_limit_seconds or time_limit_seconds(),
                       (current_user.id, assignment.id, q.id))
    if result.error:
        raise HTTPException(503, "Runner unavailable. Try again shortly.")
    return {"examples": [case.status for case in result.test_results]}


def _accept_code(kind, request, db, user, assessment_id, payload):
    """Accept code for background work and answer at once.

    An answer counts when its request had fully arrived before the deadline. How long it waits for a runner,
    or in this server, is not held against the candidate. The last accepted answer of a question is scored.
    """
    requests.clean(payload.code or "")
    assignment = _my_assignment(db, user, assessment_id, lock=True)
    arrived = requests.received(request)
    if assignment.status == models.AssessmentAssignmentStatusEnum.assigned:
        raise HTTPException(400, "Assessment has not been started")
    end = _deadline_at(_paper_settings(assignment), assignment.started_at)
    if end is not None and attempts.naive(arrived) > end:
        _finalize_if_expired(db, assignment)
        raise HTTPException(409, "Assessment deadline has passed")
    if assignment.status == models.AssessmentAssignmentStatusEnum.submitted:
        # Another request closed the attempt at its deadline while this one, which came in time, was waiting.
        over = attempts.closing(db, assignment=assignment.id, lock=True)
        if kind != "assessment_answer" or not over or not over.auto or over.finalized:
            raise HTTPException(409, "Assessment has already been submitted")
    question = _owned_question(db, assignment, payload.question_id)
    if question.question_type != models.AssessmentQuestionTypeEnum.coding:
        raise HTTPException(400, "Code answers require a coding question")
    supported = question.supported_languages or SUPPORTED_LANGUAGES
    if payload.language not in supported:
        raise HTTPException(400, f"Language must be one of {supported}")
    try:
        validate_code(payload.code, payload.language)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if kind == "assessment_sample":
        if not question.sample_cases:
            raise HTTPException(400, "No public examples for this question")
        requests.interactive(request, db, user)
    scope = _scope(assignment.id, question.id) if kind == "assessment_answer" else f"sample:{assignment.id}"
    row, created = jobs.accept(db, kind, user.id, scope=scope, language=payload.language, code=payload.code,
        key=requests.key(request), correlation=requests.number(), accepted=arrived, assignment=assignment.id,
        question=question.id, company=assignment.assessment.company_id)
    if kind == "assessment_sample":
        db.commit()
        return requests.reply(db, row)
    answer = db.query(models.AssessmentAnswer).filter_by(assignment_id=assignment.id, question_id=question.id).first()
    if created:
        if answer is None:
            answer = models.AssessmentAnswer(assignment_id=assignment.id, question_id=question.id)
            db.add(answer)
        for field in ("selected_option", "is_correct", "passed_cases", "total_cases", "score", "execution_time_ms", "error_message", "results"):
            setattr(answer, field, None)
        answer.language, answer.code, answer.status = payload.language, payload.code, "pending"
        answer.updated_at = attempts.naive(arrived)
    db.commit()
    return requests.reply(db, row, answer=_answer_out(answer, question))


@router.post("/{assessment_id}/answers", response_model=schemas.AssessmentAnswerOut)
def save_assessment_answer(
    assessment_id: int,
    payload: schemas.AssessmentAnswerSaveIn,
    current_user: models.User = Depends(candidate_only),
    db: Session = Depends(get_db),
    request: Request = None,
):
    """Save (or overwrite) the candidate's latest answer to one question.

    MCQ/aptitude/technical: ``selected_option``. Coding: ``code`` +
    ``language``, evaluated server-side against the hidden cases via the shared
    Docker sandbox. Adaptive choices are final once saved. With
    ``Prefer: respond-async`` code is accepted with 202 and graded by a worker.
    """
    if payload.code is not None and requests.wanted(request, db):
        return _accept_code("assessment_answer", request, db, current_user, assessment_id, payload)
    began = jobs.now()
    assignment = _my_assignment(db, current_user, assessment_id, lock=payload.selected_option is not None)
    if _finalize_if_expired(db, assignment):
        raise HTTPException(
            status_code=409, detail="Assessment deadline has passed"
        )
    _ensure_accepting_answers(assignment)
    question = _owned_question(db, assignment, payload.question_id)

    if payload.selected_option is not None:
        if question.question_type != models.AssessmentQuestionTypeEnum.mcq:
            raise HTTPException(
                status_code=400,
                detail="Selected-option answers require an MCQ question",
            )
        options = question.options or []
        if not 0 <= payload.selected_option < len(options):
            raise HTTPException(
                status_code=400, detail="selected_option is out of range"
            )
        answer = _upsert_answer(
            db,
            assignment,
            question,
            {
                "selected_option": payload.selected_option,
                "is_correct": question.correct_index == payload.selected_option,
                # Clear any previous coding fields.
                "language": None,
                "code": None,
                "status": None,
                "passed_cases": None,
                "total_cases": None,
                "score": None,
                "execution_time_ms": None,
                "error_message": None,
                "results": None,
            },
        )
    else:
        if question.question_type != models.AssessmentQuestionTypeEnum.coding:
            raise HTTPException(
                status_code=400,
                detail="Code answers require a coding question",
            )
        supported = question.supported_languages or SUPPORTED_LANGUAGES
        if payload.language not in supported:
            raise HTTPException(
                status_code=400,
                detail=f"Language must be one of {supported}",
            )
        try:
            validate_code(payload.code, payload.language)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        cases = list(question.hidden_cases or [])
        result = None
        if cases:
            result = _run_code(
                db, payload.language,
                payload.code,
                cases,
                limit=question.time_limit_seconds or time_limit_seconds(),
                scope=(current_user.id, assignment.id, question.id),
            )
            if getattr(result, "error", None) or (len(result.test_results) != len(cases) and not result.compile_error):
                raise HTTPException(503, "Code runner unavailable. Retry saving before submitting.")
        answer = _upsert_answer(
            db,
            assignment,
            question,
            {
                "language": payload.language,
                "code": payload.code,
                **verdict(result),
                # Clear any previous MCQ fields.
                "selected_option": None,
                "is_correct": None,
            },
            began,
        )

    return _answer_out(answer, question)


# ---------------------------------------------------------------------------

# Reuse the voice interview proof so a typed or replayed answer cannot be graded.


def _voice_turn(db, user, assessment_id, question_id):
    assignment = _my_assignment(db, user, assessment_id)
    if _finalize_if_expired(db, assignment):
        raise HTTPException(409, "Assessment deadline has passed")
    _ensure_accepting_answers(assignment)
    question = _owned_question(db, assignment, question_id)
    if question.question_type != "interview":
        raise HTTPException(400, "Choose an interview question")
    return assignment, question


@router.post("/{assessment_id}/questions/{question_id}/transcribe")
def transcribe_turn(assessment_id: int, question_id: int, audio: UploadFile,
                    preview: bool = False, current_user=Depends(candidate_only), db=Depends(get_db)):
    assignment, q = _voice_turn(db, current_user, assessment_id, question_id)
    speaker = SimpleNamespace(id=current_user.id, name=current_user.name,
                              email=current_user.email, phone=getattr(current_user, "phone", None))
    _release_read_session(db)
    return voice_interview.transcribe(speaker, SimpleNamespace(application=None),
                                      q, question_id, audio, preview)


@router.post("/{assessment_id}/voice", response_model=schemas.AssessmentAnswerOut)
def save_turn(assessment_id: int, payload: schemas.SpokenAssessmentAnswer,
              current_user=Depends(candidate_only), db=Depends(get_db)):
    assignment, q = _voice_turn(db, current_user, assessment_id, payload.question_id)
    masked = voice_interview.verified_text(current_user, SimpleNamespace(application=None), q, payload)
    ctx = SimpleNamespace(profile_skills=[], matched_skills=[], job_skills=[])
    prompt = SimpleNamespace(question_index=q.question_order - 1,
                             question_text=q.question_text, evaluation=q.rubric)
    _release_read_session(db)
    grade = mock_interview.evaluate_round(ctx, prompt, masked, q.rubric["kind"])
    answer = _upsert_answer(db, assignment, q, {
        "score": max(0, min(100, round(grade["score"] * 10))),
        "status": "evaluated",
        "results": {"transcript": masked, "evaluation": grade},
    })
    return _answer_out(answer, q)


@router.get("/{assessment_id}/feedback")
def candidate_feedback(assessment_id: int, current_user=Depends(candidate_only), db=Depends(get_db)):
    from app.routes.company_assessment_results import _paper, _answers_index, _section_result
    assignment = _my_assignment(db, current_user, assessment_id)
    if assignment.status != models.AssessmentAssignmentStatusEnum.submitted:
        raise HTTPException(409, "Submit the assessment first")
    if sum(attempts.counts(db, assignment=assignment.id)):
        raise HTTPException(409, "Your last submissions are still being graded. Feedback follows when that is done.")
    answers = _answers_index(db, assessment_id, [assignment.id]).get(assignment.id, {})
    tips = {
        "aptitude": "Practice timed estimates and check units before choosing an option.",
        "technical": "Explain each concept with a working example and compare alternatives.",
        "coding": "Trace boundary inputs, verify output formatting and test time complexity.",
        "hr": "Use a specific situation, your own action and a measurable outcome.",
        "technical_interview": "Explain the mechanism, justify trade-offs and show how you would test it.",
    }
    strengths, practice = [], []
    for section, questions in _paper(db, assessment_id, assignment):
        result = _section_result(section, questions, answers)
        label = section.title
        if result.percentage >= 75:
            strengths.append(label)
        else:
            practice.append(label + " - " + tips[section.section_type])
        if result.answered_questions < len(questions):
            practice.append("Pace yourself to finish " + label + " on your next attempt.")
        if any(answers.get(q.id) and answers[q.id].status == "error" for q in questions):
            practice.append("Compile and run a public example before saving your solution.")
    if adaptive_irt.state(assignment):
        adaptive = adaptive_irt.report(assignment, answers)
        strengths, practice = [], []
        for row in adaptive["skills"]:
            skill = row["topic"]
            if row["ability"] is None:
                practice.append(f"Try a longer {skill} set to gather more evidence.")
            elif row["ability"] > 0:
                strengths.append(skill)
            else:
                practice.append(f"Review {skill} fundamentals before trying harder questions.")
        return dict(adaptive=adaptive, strengths=strengths,
                    practice=practice or ["Try a harder mixed-topic practice set."],
                    readiness="Experimental estimates only. Review the uncertainty for each topic")
    return dict(strengths=strengths, practice=practice or ["Maintain accuracy with a timed mixed practice set."],
                readiness="Ready for further evaluation" if strengths and not practice else
                "Building consistency" if strengths else "More preparation recommended")

# Submit the whole assessment
# ---------------------------------------------------------------------------

@router.post(
    "/{assessment_id}/submit",
    response_model=schemas.CandidateAssessmentSubmitOut,
)
def submit_assessment(
    assessment_id: int,
    current_user: models.User = Depends(candidate_only),
    db: Session = Depends(get_db),
):
    """Submit the candidate's attempt.

    Deadline-expired attempts are finalized here too (auto-submit). The
    in_progress → submitted transition is atomic (conditional update) so two
    simultaneous submits cannot double-finalize; submitting an already
    submitted attempt is a harmless idempotent re-read of the same state.
    """
    assignment = _my_assignment(db, current_user, assessment_id)
    _finalize_if_expired(db, assignment)

    if assignment.status == models.AssessmentAssignmentStatusEnum.assigned:
        raise HTTPException(
            status_code=400, detail="Assessment has not been started"
        )
    if assignment.status == models.AssessmentAssignmentStatusEnum.submitted:
        return _submit_out(db, assignment)
    if adaptive_irt.state(assignment):
        raise HTTPException(409, "Lock the current answer to continue the adaptive assessment.")

    result = db.execute(
        update(models.AssessmentAssignment)
        .where(
            models.AssessmentAssignment.id == assignment.id,
            models.AssessmentAssignment.status
            == models.AssessmentAssignmentStatusEnum.in_progress,
        )
        .values(
            status=models.AssessmentAssignmentStatusEnum.submitted,
            submitted_at=models.utc_now_naive(),
        )
        .execution_options(synchronize_session=False)
    )
    if result.rowcount == 0:
        db.rollback()
        db.expire_all()
        assignment = db.get(models.AssessmentAssignment, assignment.id)
        if assignment is None:
            raise HTTPException(status_code=404, detail="Assessment not found")
        if assignment.status == models.AssessmentAssignmentStatusEnum.assigned:
            raise HTTPException(
                status_code=400, detail="Assessment has not been started"
            )
        return _submit_out(db, assignment)

    # The atomic transition above can win exactly once, so the explicit-submit
    # notification is created exactly once too (re-submits / retries never
    # duplicate it). Built and committed with the transition itself, unless
    # accepted code is still being graded.
    db.refresh(assignment)
    _finish(db, assignment, assignment.submitted_at, auto=False)
    db.commit()
    db.refresh(assignment)
    return _submit_out(db, assignment)
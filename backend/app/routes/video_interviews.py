# pyrefly: ignore [missing-import]
from fastapi import UploadFile, APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.deps import get_db
from app.services import practice_interview, voice_interview
from app.auth import RoleChecker
from app import models, schemas
from app.services.video_interview import (
    apply_device_state,
    end_session,
)
from app.services.mock_interview import (
    _snapshot_sources,
    apply_evaluation,
    apply_report,
    build_qa_pairs,
    build_question_row,
    round_questions,
    round_report,
    max_questions,
    resolve_interview_context,
)
from app.routes.mock_interviews import (
    _answered_out,
    _evaluation_out,
    _question_out,
)

router = APIRouter(prefix="/video-interviews", tags=["video-interviews"])

candidate_only = RoleChecker(["user"])


# ---------------------------------------------------------------------------
# Ownership guards
# ---------------------------------------------------------------------------

def _owned_application(
    db: Session, user: models.User, application_id: int
) -> models.Application:
    """Return the application only if it exists and belongs to the candidate."""
    app_ = (
        db.query(models.Application)
        .filter(models.Application.id == application_id)
        .first()
    )
    if app_ is None:
        raise HTTPException(status_code=404, detail="Application not found")
    if app_.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this application",
        )
    return app_


def _owned_session(
    db: Session, user: models.User, session_id: int
) -> models.VideoInterview:
    """Return the video interview session only if it exists and belongs to the
    candidate."""
    session = (
        db.query(models.VideoInterview)
        .filter(models.VideoInterview.id == session_id)
        .first()
    )
    if session is None:
        raise HTTPException(
            status_code=404, detail="Video interview session not found"
        )
    if session.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this video interview",
        )
    return session


# ---------------------------------------------------------------------------
# Question helpers (questions live on the shared mock_interview_questions
# table, anchored via video_interview_id — same rows, same AI engine)
# ---------------------------------------------------------------------------

def _questions(session: models.VideoInterview) -> list:
    """All questions of the session, ordered by index (never None)."""
    return sorted(
        getattr(session, "questions", None) or [],
        key=lambda q: getattr(q, "question_index", 0),
    )


def _current_question(session: models.VideoInterview):
    """The first unanswered question of the session, or None."""
    return next(
        (q for q in _questions(session) if getattr(q, "answer_text", None) is None),
        None,
    )


def _answered(session: models.VideoInterview) -> list:
    return [
        q for q in _questions(session) if getattr(q, "answer_text", None) is not None
    ]


def _answered_count(session: models.VideoInterview) -> int:
    return len(_answered(session))


# ---------------------------------------------------------------------------
# Serialization helpers
# ---------------------------------------------------------------------------

def _total(session) -> int:
    """Chosen by the candidate. Former sessions use the server setting."""
    return len(_questions(session)) if getattr(session, "focus", None) else max_questions()


def _job_label(session: models.VideoInterview) -> tuple:
    application = session.application
    job = application.job if application is not None else None
    return (
        job.title if job else None,
        job.company.name if job and job.company else None,
    )


def _report_out(
    session: models.VideoInterview,
) -> schemas.MockInterviewReportOut | None:
    """The session's final report, or None when the interview is not complete."""
    if getattr(session, "status", None) != models.AssessmentStatusEnum.completed:
        return None
    if not getattr(session, "report", None):
        return None
    return schemas.MockInterviewReportOut(
        overall_score=getattr(session, "overall_score", None) or 0,
        category_scores=[
            schemas.CategoryScoreOut(**c)
            for c in (getattr(session, "category_scores", None) or [])
        ],
        strengths=getattr(session, "strengths", None) or [],
        weaknesses=getattr(session, "weaknesses", None) or [],
        recommended_topics=getattr(session, "recommended_topics", None) or [],
        summary=getattr(session, "summary", None) or "",
        generated_by=(
            "llm" if getattr(session, "report_generated_by", None) == "llm" else "fallback"
        ),
        notice=getattr(session, "report_notice", None),
    )


def _detail(session: models.VideoInterview) -> schemas.VideoInterviewDetailOut:
    job_title, company_name = _job_label(session)
    current = _current_question(session) if session.status == models.AssessmentStatusEnum.in_progress else None
    report = _report_out(session)
    return schemas.VideoInterviewDetailOut(
        id=session.id,
        application_id=session.application_id,
        focus=getattr(session, "focus", None),
        user_id=session.user_id,
        interview_type=getattr(session, "interview_type", None) or "technical",
        job_title=job_title,
        company_name=company_name,
        status=session.status,
        camera_enabled=bool(session.camera_enabled),
        microphone_enabled=bool(session.microphone_enabled),
        max_questions=_total(session),
        answered_count=_answered_count(session),
        current_question=_question_out(current) if current else None,
        answered=[_answered_out(q) for q in _answered(session)],
        overall_score=report.overall_score if report else None,
        category_scores=report.category_scores if report else [],
        strengths=report.strengths if report else [],
        weaknesses=report.weaknesses if report else [],
        recommended_topics=report.recommended_topics if report else [],
        summary=report.summary if report else "",
        report_generated_by=report.generated_by if report else "fallback",
        report_notice=report.notice if report else None,
        started_at=session.started_at,
        ended_at=session.ended_at,
        created_at=session.created_at,
        updated_at=session.updated_at,
    )


def _list_out(session: models.VideoInterview) -> schemas.VideoInterviewListOut:
    job_title, company_name = _job_label(session)
    return schemas.VideoInterviewListOut(
        id=session.id,
        application_id=session.application_id,
        focus=getattr(session, "focus", None),
        interview_type=getattr(session, "interview_type", None) or "technical",
        job_title=job_title,
        company_name=company_name,
        status=session.status,
        camera_enabled=bool(session.camera_enabled),
        microphone_enabled=bool(session.microphone_enabled),
        overall_score=(
            getattr(session, "overall_score", None)
            if getattr(session, "report", None)
            else None
        ),
        started_at=session.started_at,
        ended_at=session.ended_at,
        created_at=session.created_at,
        updated_at=session.updated_at,
    )


# ---------------------------------------------------------------------------
# Enforcement helpers
# ---------------------------------------------------------------------------

def _ensure_live(session: models.VideoInterview) -> None:
    """Raise when the session no longer accepts device-state changes."""
    if session.status != models.AssessmentStatusEnum.in_progress:
        raise HTTPException(
            status_code=400, detail="This video interview session is not in progress"
        )


# ---------------------------------------------------------------------------
# Start a video interview session
# ---------------------------------------------------------------------------

def _resume_text(db, user) -> str:
    resume = (db.query(models.Resume).filter(models.Resume.user_id == user.id)
              .order_by(models.Resume.uploaded_at.desc()).first())
    return (resume.parsed_text or "") if resume else ""


@router.get("/options")
def practice_options(current_user: models.User = Depends(candidate_only), db: Session = Depends(get_db)):
    """The skills and HR sections this candidate can practice."""
    return practice_interview.options(current_user.skills, _resume_text(db, current_user))


def _start_practice(payload, user, db):
    kind = payload.interview_type
    # One open interview of each kind. The lock makes a double click wait.
    db.query(models.User.id).filter(models.User.id == user.id).with_for_update().first()
    mine = db.query(models.VideoInterview).filter(
        models.VideoInterview.user_id == user.id, models.VideoInterview.interview_type == kind,
        models.VideoInterview.application_id.is_(None))
    if mine.filter(models.VideoInterview.status == models.AssessmentStatusEnum.in_progress).first():
        raise HTTPException(409, "You have an unfinished interview of this kind. Continue it, or discard it to start a new one.")
    asked = [q.question_text for s in mine.order_by(models.VideoInterview.created_at.desc()).limit(4) for q in s.questions]
    try:
        if kind == "hr":
            rows = practice_interview.hr(payload.sections, payload.count, _resume_text(db, user), asked)
            focus = dict(sections=list(dict.fromkeys(label for _, _, label in rows)))
        else:
            skills = practice_interview.skill_names(payload.skills)
            rows = practice_interview.technical(skills, payload.level, payload.count, asked)
            focus = dict(skills=skills, level=payload.level)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    session = models.VideoInterview(
        user_id=user.id, status=models.AssessmentStatusEnum.in_progress, interview_type=kind,
        focus=dict(focus, labels=[label for _, _, label in rows]),
        camera_enabled=payload.camera_enabled, microphone_enabled=payload.microphone_enabled)
    db.add(session)
    db.flush()
    for index, (category, result, _) in enumerate(rows):
        db.add(build_question_row(None, index, category, result, None, video_interview_id=session.id))
    db.commit()
    db.refresh(session)
    return _detail(session)


@router.post("", response_model=schemas.VideoInterviewDetailOut, status_code=201)
def start_video_interview(
    payload: schemas.VideoInterviewStartIn,
    current_user: models.User = Depends(candidate_only),
    db: Session = Depends(get_db),
):
    """Open a live video interview room for one of the candidate's applications.

    ``interview_type`` selects the flavour (technical by default, or ``hr`` for
    the HR mock interview). The session state (status, camera/mic enablement,
    start timestamp) is persisted so an interrupted session can be resumed
    later. The first question of the chosen type is generated with the shared
    AI mock-interview engine and persisted against the session.
    """
    if payload.application_id is None:
        return _start_practice(payload, current_user, db)
    application = _owned_application(db, current_user, payload.application_id)

    db.refresh(application, with_for_update=True)
    existing = (
        db.query(models.VideoInterview)
        .filter(
            models.VideoInterview.application_id == application.id,
            models.VideoInterview.user_id == current_user.id,
            models.VideoInterview.interview_type == payload.interview_type,
            models.VideoInterview.status
            == models.AssessmentStatusEnum.in_progress,
        )
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                f"A {payload.interview_type} video interview is already in "
                f"progress for this application (session {existing.id}). Resume "
                "it instead of starting a new one."
            ),
        )

    ctx = resolve_interview_context(db, current_user, application, local_only=True)
    total = max_questions()

    session = models.VideoInterview(
        user_id=current_user.id,
        application_id=application.id,
        status=models.AssessmentStatusEnum.in_progress,
        interview_type=payload.interview_type,
        camera_enabled=payload.camera_enabled,
        microphone_enabled=payload.microphone_enabled,
    )
    db.add(session)
    db.flush()

    for index, (category, result) in enumerate(round_questions(ctx, payload.interview_type, total)):
        db.add(build_question_row(None, index, category, result, _snapshot_sources(ctx),
                                  video_interview_id=session.id))
    db.commit()
    db.refresh(session)
    return _detail(session)


# ---------------------------------------------------------------------------
# Sync the candidate's camera/mic toggles during a live session
# ---------------------------------------------------------------------------

@router.post(
    "/{session_id}/device-state",
    response_model=schemas.VideoInterviewDetailOut,
)
def update_video_interview_device_state(
    session_id: int,
    payload: schemas.VideoInterviewDeviceStateIn,
    current_user: models.User = Depends(candidate_only),
    db: Session = Depends(get_db),
):
    """Persist the current camera/microphone toggle state synced from the room."""
    session = _owned_session(db, current_user, session_id)
    _ensure_live(session)
    apply_device_state(
        session,
        camera_enabled=payload.camera_enabled,
        microphone_enabled=payload.microphone_enabled,
    )
    db.commit()
    db.refresh(session)
    return _detail(session)


# ---------------------------------------------------------------------------
# Transcription is an editable preview. Only submitted text is persisted.
@router.post("/{session_id}/questions/{question_id}/transcribe")
def transcribe_video_answer(
    session_id: int, question_id: int, audio: UploadFile, preview: bool = False,
    current_user: models.User = Depends(candidate_only), db: Session = Depends(get_db),
):
    session = _owned_session(db, current_user, session_id)
    _ensure_live(session)
    question = _current_question(session)
    return voice_interview.transcribe(current_user, session, question, question_id, audio, preview)


def _context(db, user, session):
    application = _owned_application(db, user, session.application_id) if session.application_id else None
    ctx = resolve_interview_context(db, user, application, local_only=True)
    if session.focus:
        ctx.job_skills = list(session.focus.get("skills") or [])
    return ctx


def _finish(session, ctx):
    end_session(session)
    answered = _answered(session)
    pairs = build_qa_pairs(answered)
    labels = (session.focus or {}).get("labels") or []
    if labels:
        # Scores per skill or HR section say more than the general categories.
        for pair, q in zip(pairs, [q for q in answered if q.answer_text]):
            pair["category"] = labels[q.question_index]
    report = round_report(ctx, pairs, session.interview_type or "technical")
    apply_report(session, report)


# Answer the current technical question
# ---------------------------------------------------------------------------

@router.post(
    "/{session_id}/answer",
    response_model=schemas.VideoInterviewAnswerResponse,
)
def answer_video_interview_question(
    session_id: int,
    payload: schemas.VideoInterviewAnswerIn,
    current_user: models.User = Depends(candidate_only),
    db: Session = Depends(get_db),
):
    """Answer the current question of the session (technical or HR flavour).
    Evaluates the answer with the shared AI mock-interview engine, persists it,
    then returns the next question or the final report."""
    session = _owned_session(db, current_user, session_id)
    db.refresh(session, with_for_update=True)
    _ensure_live(session)

    question = _current_question(session)
    if question is None:
        raise HTTPException(
            status_code=400,
            detail="There are no pending questions for this video interview",
        )

    ctx = _context(db, current_user, session)

    if payload.question_id is not None and payload.question_id != question.id:
        raise HTTPException(409, "Question already answered. Reload to resume.")
    answer = payload.answer_text.strip()
    if not answer:
        raise HTTPException(422, "Record your answer before submitting.")
    kind = session.interview_type or "technical"
    masked = voice_interview.verified_text(current_user, session, question, payload)
    following = next((q for q in session.questions if q.question_index == question.question_index + 1), None)
    apply_evaluation(question, answer, voice_interview.evaluate(ctx, question, answer, masked, kind, following))

    # Older sessions stored only the next question. Fill their missing tail once.
    if not session.focus and _current_question(session) is None and _answered_count(session) < max_questions():
        plan = round_questions(ctx, kind, max_questions())
        for index in range(question.question_index + 1, len(plan)):
            category, result = plan[index]
            db.add(build_question_row(None, index, category, result, _snapshot_sources(ctx),
                                      video_interview_id=session.id))
        db.flush()
        db.expire(session, ["questions"])

    pending = _current_question(session)
    next_question = _question_out(pending) if pending else None
    if pending is None:
        _finish(session, ctx)

    db.commit()
    db.refresh(session)

    return schemas.VideoInterviewAnswerResponse(
        session=_detail(session),
        evaluation=_evaluation_out(question),
        next_question=next_question,
    )


# ---------------------------------------------------------------------------
# End the video interview session (idempotent)
# ---------------------------------------------------------------------------

@router.post("/{session_id}/end", response_model=schemas.VideoInterviewDetailOut)
def end_video_interview(
    session_id: int,
    current_user: models.User = Depends(candidate_only),
    db: Session = Depends(get_db),
):
    """End the session and close the room. Safe to call more than once: an
    already-completed session keeps its original end timestamp.

    The first time the session is ended, the shared AI report engine produces a
    final report from the answered questions and stores it on the session."""
    session = _owned_session(db, current_user, session_id)

    db.refresh(session, with_for_update=True)
    if session.status == models.AssessmentStatusEnum.completed:
        db.commit()
        db.refresh(session)
        return _detail(session)

    ctx = _context(db, current_user, session)
    _finish(session, ctx)

    db.commit()
    db.refresh(session)
    return _detail(session)


# ---------------------------------------------------------------------------
# List / detail / delete
# ---------------------------------------------------------------------------

@router.get("", response_model=list[schemas.VideoInterviewListOut])
def list_video_interviews(
    current_user: models.User = Depends(candidate_only),
    db: Session = Depends(get_db),
):
    """List the candidate's video interview sessions, newest first."""
    sessions = (
        db.query(models.VideoInterview)
        .filter(models.VideoInterview.user_id == current_user.id)
        .order_by(models.VideoInterview.created_at.desc())
        .all()
    )
    return [_list_out(s) for s in sessions]


@router.get("/{session_id}", response_model=schemas.VideoInterviewDetailOut)
def get_video_interview(
    session_id: int,
    current_user: models.User = Depends(candidate_only),
    db: Session = Depends(get_db),
):
    """Return a single video interview session for the candidate."""
    session = _owned_session(db, current_user, session_id)
    return _detail(session)


@router.delete("/{session_id}", status_code=204)
def delete_video_interview(
    session_id: int,
    current_user: models.User = Depends(candidate_only),
    db: Session = Depends(get_db),
):
    """Delete the video interview session record."""
    session = _owned_session(db, current_user, session_id)
    db.delete(session)
    db.commit()
    return None
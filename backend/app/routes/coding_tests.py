# pyrefly: ignore [missing-import]
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session, object_session, selectinload

from app.deps import get_db
from app.auth import RoleChecker
from app import models, schemas
from app.services.coding_guides import GUIDES
from app.services.code_executor import (
    MAX_CODE_LENGTH, SandboxUnavailableError, execute_code, prepare_code_runner,
)
from app.execution import jobs, requests
from app.services import attempts
from app.services.grading import solved_with, verdict
from app.services.coding_tests import (
    create_test_problems,
    deadline,
    finalize_test,
    get_problem_by_index,
    get_submission,
    is_test_answerable,
    pass_threshold,
    problem_count,
    seconds_left,
    time_limit_seconds,
)

router = APIRouter(prefix="/coding-tests", tags=["coding-tests"])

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


def _owned_test(
    db: Session, user: models.User, test_id: int
) -> models.CodingTest:
    """Return the test only if it exists and belongs to the candidate."""
    test = (
        db.query(models.CodingTest)
        .filter(models.CodingTest.id == test_id)
        .first()
    )
    if test is None:
        raise HTTPException(status_code=404, detail="Coding test not found")
    if test.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this coding test",
        )
    return test


# ---------------------------------------------------------------------------
# Serialization helpers
# ---------------------------------------------------------------------------

def _submission_out(sub: models.CodingSubmission) -> schemas.CodingSubmissionOut:
    """Serialize a submission WITHOUT exposing hidden-case inputs/outputs.

    Per-case results only carry index + status + time (never the I/O or the
    expected output of hidden test cases).
    """
    results = [
        schemas.CodingTestCaseResultOut(
            case_index=r.get("case_index", 0),
            passed=bool(r.get("passed", False)),
            status=r.get("status", "error"),
            stdout="",
            stderr="",
            time_ms=int(r.get("time_ms", 0) or 0),
        )
        for r in (sub.results or [])
    ]
    return schemas.CodingSubmissionOut(
        problem_index=sub.problem.problem_index
        if sub.problem is not None
        else 0,
        language=sub.language,
        status=sub.status,
        passed_cases=sub.passed_cases,
        total_cases=sub.total_cases,
        score=sub.score,
        execution_time_ms=sub.execution_time_ms,
        error_message=(
            sub.error_message[:2000] if sub.error_message else None
        ),
        results=results,
        created_at=sub.created_at,
    )


def _first_solve(problem, submission):
    method = (problem.guide_usage or {}).get("first_solve")
    if method in ("independent", "hints", "answer", "unknown"):
        return method
    return "unknown" if submission and submission.status == "passed" else None


def _solve_summary(test: models.CodingTest) -> schemas.CodingSolveSummary:
    submissions = {s.problem_id: s for s in test.submissions}
    counts = {}
    for problem in test.problems:
        key = _first_solve(problem, submissions.get(problem.id)) or "unsolved"
        counts[key] = counts.get(key, 0) + 1
    return schemas.CodingSolveSummary(**counts)


def _problem_out(
    problem: models.CodingProblem,
    submission: models.CodingSubmission | None = None,
) -> schemas.CodingProblemOut:
    """Serialize a problem WITHOUT its hidden test cases."""
    return schemas.CodingProblemOut(
        id=problem.id,
        problem_index=problem.problem_index,
        title=problem.title,
        category=problem.category,
        difficulty=problem.difficulty,
        description=problem.description,
        input_format=problem.input_format,
        output_format=problem.output_format,
        constraints=problem.constraints,
        sample_cases=list(problem.sample_cases or []),
        supported_languages=list(problem.supported_languages or []),
        guide_views=(problem.guide_usage or {}).get("views", []),
        first_solve=_first_solve(problem, submission),
        submission=_submission_out(submission) if submission else None,
    )


def _job_label(test: models.CodingTest) -> tuple:
    application = test.application
    job = application.job if application is not None else None
    return (
        job.title if job else None,
        job.company.name if job and job.company else None,
    )


def _detail(test: models.CodingTest) -> schemas.CodingTestDetailOut:
    db = object_session(test)
    work = requests.open_work(db, test=test.id) if db else []
    problems = sorted(test.problems or [], key=lambda p: p.problem_index)
    submission_by_problem_id = {
        s.problem_id: s for s in (test.submissions or [])
    }
    job_title, company_name = _job_label(test)

    return schemas.CodingTestDetailOut(
        remaining_seconds=seconds_left(test) if is_test_answerable(test) else None,
        id=test.id,
        application_id=test.application_id,
        user_id=test.user_id,
        job_title=job_title,
        company_name=company_name,
        status=test.status,
        total_problems=test.total_problems,
        solved_count=test.solved_count,
        solve_summary=_solve_summary(test),
        score=test.score,
        passed=test.passed,
        pass_percentage=test.pass_percentage,
        problems=[
            _problem_out(p, submission_by_problem_id.get(p.id))
            for p in problems
        ],
        started_at=test.started_at,
        completed_at=test.completed_at,
        created_at=test.created_at,
        updated_at=test.updated_at,
        closed=bool(db and _closed(db, test)),
        work=work,
    )


def _list_out(test: models.CodingTest) -> schemas.CodingTestListOut:
    job_title, company_name = _job_label(test)
    return schemas.CodingTestListOut(
        id=test.id,
        application_id=test.application_id,
        job_title=job_title,
        company_name=company_name,
        status=test.status,
        total_problems=test.total_problems,
        solved_count=test.solved_count,
        solve_summary=_solve_summary(test),
        score=test.score,
        passed=test.passed,
        pass_percentage=test.pass_percentage,
        started_at=test.started_at,
        completed_at=test.completed_at,
        created_at=test.created_at,
        updated_at=test.updated_at,
    )


# ---------------------------------------------------------------------------
# Enforcement helpers
# ---------------------------------------------------------------------------

def _closed(db, test):
    """The candidate finished, but accepted code is still being graded."""
    return is_test_answerable(test) and attempts.closing(db, test=test.id) is not None


def _end(db, test, at=None):
    """Close the test for the candidate, and score it now or when the last submission is graded.
    The caller holds the row lock."""
    if not jobs.ready(db):
        finalize_test(test)
        return
    at = at or models.utc_now_naive()
    if attempts.close(db, test=test.id, at=at, auto=False):
        attempts.score_practice(db, test, at)


def _expire(db, test):
    if is_test_answerable(test) and seconds_left(test) == 0 and not _closed(db, test):
        db.refresh(test, with_for_update=True)
        if is_test_answerable(test):
            _end(db, test)
            db.commit()


def _check_runner(result):
    if (result.error or result.compile_stderr == "Sandbox unavailable"
            or any(case.exit_code == -1 and case.status == "runtime_error" for case in result.test_results)):
        raise HTTPException(503, "Code runner unavailable. Try again in a few minutes. No score was saved.")


def _ensure_answerable(test: models.CodingTest) -> None:
    """Raise when the test may no longer accept code runs/subs."""
    db = object_session(test)
    if not is_test_answerable(test) or db and _closed(db, test):
        raise HTTPException(
            status_code=400, detail="This coding test is not in progress"
        )


def _ensure_code_valid(payload: schemas.CodingRunIn) -> None:
    """Raise for empty / oversized / unsupported code before execution."""
    if not payload.code.strip():
        raise HTTPException(status_code=400, detail="Code cannot be empty")
    if len(payload.code) > MAX_CODE_LENGTH:
        raise HTTPException(
            status_code=400,
            detail=(
                "Code exceeds the maximum allowed length "
                f"({MAX_CODE_LENGTH // 1024} KB)"
            ),
        )


def _accept(kind, request, db, user, test, payload):
    """Store the code as a background job and answer at once. The time at which the request arrived decides
    whether it was in time, not the time at which a runner is free."""
    _ensure_code_valid(payload)
    requests.clean(payload.code)
    db.refresh(test, with_for_update=True)
    end, arrived = deadline(test), requests.received(request)
    if end is not None and attempts.naive(arrived) > end:
        _expire(db, test)
        raise HTTPException(status_code=400, detail="This coding test is not in progress")
    _ensure_answerable(test)
    problem = get_problem_by_index(test, payload.problem_index)
    if problem is None:
        raise HTTPException(status_code=404, detail="Problem not found for this coding test")
    if payload.language not in (problem.supported_languages or ("python", "java", "cpp")):
        raise HTTPException(status_code=400, detail="Unsupported language")
    jobs.busy(db)
    if kind == "practice_run":
        requests.interactive(request, db, user)
        scope, usage = f"run:{test.id}", None
    else:
        requests.check_cost("submit", user.id)
        scope, usage = f"practice:{test.id}:{problem.id}", dict(problem.guide_usage or {"legacy": True})
    row, _ = jobs.accept(db, kind, user.id, scope=scope, language=payload.language, code=payload.code,
        context={"usage": usage} if usage else None, key=requests.key(request), correlation=requests.number(),
        accepted=arrived, test=test.id, question=problem.id)
    db.commit()
    return requests.reply(db, row, problem_index=problem.problem_index)


# ---------------------------------------------------------------------------
# Start a test
# ---------------------------------------------------------------------------

@router.post("", response_model=schemas.CodingTestDetailOut, status_code=201)
def start_coding_test(
    payload: schemas.CodingTestStartIn,
    current_user: models.User = Depends(candidate_only),
    db: Session = Depends(get_db),
):
    """Create a coding test for one of the candidate's applications using the
    deterministic question bank. Hidden grading cases stay server-side."""
    application = _owned_application(db, current_user, payload.application_id)

    db.refresh(application, with_for_update=True)
    existing = (
        db.query(models.CodingTest)
        .filter(
            models.CodingTest.application_id == application.id,
            models.CodingTest.user_id == current_user.id,
            models.CodingTest.status
            == models.CodingTestStatusEnum.in_progress,
        )
        .first()
    )
    if existing is not None:
        _expire(db, existing)
    if existing is not None and is_test_answerable(existing):
        raise HTTPException(
            status_code=409,
            detail=(
                "A coding test is already in progress for this application "
                f"(test {existing.id}). Resume it instead of starting a new one."
            ),
        )

    try:
        prepare_code_runner()
    except SandboxUnavailableError:
        raise HTTPException(
            503, "Code runner unavailable. Try again in a few minutes. Your timer has not started."
        ) from None

    total = problem_count()
    test = models.CodingTest(
        user_id=current_user.id,
        application_id=application.id,
        status=models.CodingTestStatusEnum.in_progress,
        total_problems=total,
        solved_count=0,
        pass_percentage=pass_threshold(),
    )
    db.add(test)
    db.flush()

    for problem in create_test_problems(test.id, total, randomized=True):
        db.add(problem)
    db.commit()
    db.refresh(test)
    return _detail(test)


# ---------------------------------------------------------------------------
# Run code against the problem's public sample cases (ephemeral)
# ---------------------------------------------------------------------------

@router.post("/{test_id}/problems/{problem_index}/guide/{item}")
def coding_guide(
    test_id: int,
    problem_index: int,
    item: Literal["hint1", "hint2", "python", "java", "cpp"],
    current_user: models.User = Depends(candidate_only),
    db: Session = Depends(get_db),
):
    """Only disclose the explicitly requested help for an owned mock problem."""
    test = _owned_test(db, current_user, test_id)
    problem = get_problem_by_index(test, problem_index)
    guide = GUIDES.get(problem.title) if problem else None
    if not guide:
        raise HTTPException(status_code=404, detail="No guide for this problem")
    # Use the same lock order as submission so concurrent tabs cannot lose views.
    db.refresh(test, with_for_update=True)
    db.refresh(problem, with_for_update=True)
    usage = dict(problem.guide_usage or {"legacy": True})
    views = sorted(set(usage.get("views", [])) | {item})
    problem.guide_usage = {**usage, "views": views}
    db.commit()
    if item.startswith("hint"):
        return {"views": views, "hint": guide["hints"][int(item[-1]) - 1]}
    return {
        "views": views,
        "code": guide[item],
        "approach": guide["approach"],
        "time": guide["time"],
        "space": guide["space"],
    }


@router.post("/{test_id}/run", response_model=schemas.CodingRunOut)
def run_coding_code(
    test_id: int,
    payload: schemas.CodingRunIn,
    current_user: models.User = Depends(candidate_only),
    db: Session = Depends(get_db),
    request: Request = None,
):
    """Compile + run candidate code against the SAMPLE cases only. No score is
    stored: this is the candidate's "try it" loop. With `Prefer: respond-async`
    the answer is 202 and a job."""
    test = _owned_test(db, current_user, test_id)
    if requests.wanted(request, db):
        return _accept("practice_run", request, db, current_user, test, payload)
    _expire(db, test)
    _ensure_answerable(test)
    _ensure_code_valid(payload)

    problem = get_problem_by_index(test, payload.problem_index)
    if problem is None:
        raise HTTPException(
            status_code=404, detail="Problem not found for this coding test"
        )

    cases = list(problem.sample_cases or [])
    result = execute_code(
        payload.language,
        payload.code,
        cases,
        time_limit=problem.time_limit_seconds or time_limit_seconds(),
    )

    _check_runner(result)
    return schemas.CodingRunOut(
        problem_index=problem.problem_index,
        language=payload.language,
        compile_error=result.compile_error,
        compile_stderr=result.compile_stderr[:2000],
        test_results=[
            schemas.CodingTestCaseResultOut(
                case_index=r.case_index,
                passed=r.passed,
                status=r.status,
                stdout=r.stdout,
                stderr=r.stderr,
                time_ms=r.time_ms,
            )
            for r in result.test_results
        ],
    )


# ---------------------------------------------------------------------------
# Submit code (evaluated against hidden cases, persisted, scoring)
# ---------------------------------------------------------------------------

@router.post("/{test_id}/submit", response_model=schemas.CodingSubmissionOut)
def submit_coding_code(
    test_id: int,
    payload: schemas.CodingSubmitIn,
    current_user: models.User = Depends(candidate_only),
    db: Session = Depends(get_db),
    request: Request = None,
):
    """Grade the candidate's code against the problem's HIDDEN cases and
    persist the attempt. Hidden-case inputs/outputs are never returned; only
    the overall verdict, pass counts, score, and per-case statuses are."""
    test = _owned_test(db, current_user, test_id)
    if requests.wanted(request, db):
        return _accept("practice_submit", request, db, current_user, test, payload)
    _expire(db, test)
    _ensure_answerable(test)
    _ensure_code_valid(payload)

    problem = get_problem_by_index(test, payload.problem_index)
    if problem is None:
        raise HTTPException(
            status_code=404, detail="Problem not found for this coding test"
        )

    cases = list(problem.hidden_cases or [])
    result = None
    if cases:
        result = execute_code(
            payload.language,
            payload.code,
            cases,
            time_limit=problem.time_limit_seconds or time_limit_seconds(),
        )
        _check_runner(result)
    grade = verdict(result)

    # Serialize a submission with finish/expiry. Only code received before
    # the deadline is eligible. Never write into a finalized attempt.
    db.refresh(test, with_for_update=True)
    _ensure_answerable(test)
    if jobs.ready(db):
        jobs.replace(db, f"practice:{test.id}:{problem.id}")
    if grade["status"] == "passed":
        db.refresh(problem, with_for_update=True)
        usage = dict(problem.guide_usage or {"legacy": True})
        if "first_solve" not in usage:
            problem.guide_usage = {**usage, "first_solve": solved_with(usage)}
    # Upsert: one submission per (test, problem).
    existing = get_submission(test, problem.id)
    if existing is None:
        submission = models.CodingSubmission(
            coding_test_id=test.id,
            problem_id=problem.id,
            user_id=current_user.id,
            language=payload.language,
            code=payload.code,
            **grade,
        )
        db.add(submission)
        db.flush()
    else:
        for field, value in dict(grade, language=payload.language, code=payload.code).items():
            setattr(existing, field, value)
        submission = existing

    db.flush()
    db.expire(test, ["submissions"])
    test.solved_count = sum(sub.status == "passed" for sub in test.submissions)
    db.commit()
    db.refresh(submission)
    submission.problem = problem
    return _submission_out(submission)


# ---------------------------------------------------------------------------
# Finish / finalize / list / detail / delete
# ---------------------------------------------------------------------------

@router.post("/{test_id}/finish", response_model=schemas.CodingTestDetailOut)
def finish_coding_test(
    test_id: int,
    current_user: models.User = Depends(candidate_only),
    db: Session = Depends(get_db),
):
    """Finalize the test and compute the aggregate score. Idempotent: a
    completed test returns its stored results without re-finalizing."""
    test = _owned_test(db, current_user, test_id)

    db.refresh(test, with_for_update=True)
    if test.status == models.CodingTestStatusEnum.in_progress:
        if not _closed(db, test):
            _end(db, test)
        db.commit()
        db.refresh(test)

    return _detail(test)


@router.get("", response_model=list[schemas.CodingTestListOut])
def list_coding_tests(
    current_user: models.User = Depends(candidate_only),
    db: Session = Depends(get_db),
):
    """List the candidate's coding tests, newest first."""
    tests = (
        db.query(models.CodingTest)
        .options(
            selectinload(models.CodingTest.problems).load_only(
                models.CodingProblem.id, models.CodingProblem.guide_usage
            ),
            selectinload(models.CodingTest.submissions).load_only(
                models.CodingSubmission.problem_id, models.CodingSubmission.status
            ),
        )
        .filter(models.CodingTest.user_id == current_user.id)
        .order_by(models.CodingTest.created_at.desc())
        .all()
    )
    for test in tests:
        _expire(db, test)
    return [_list_out(t) for t in tests]


@router.get("/{test_id}", response_model=schemas.CodingTestDetailOut)
def get_coding_test(
    test_id: int,
    current_user: models.User = Depends(candidate_only),
    db: Session = Depends(get_db),
):
    """Return the test detail with its problems and per-problem submissions."""
    test = _owned_test(db, current_user, test_id)
    _expire(db, test)
    return _detail(test)


@router.delete("/{test_id}", status_code=204)
def delete_coding_test(
    test_id: int,
    current_user: models.User = Depends(candidate_only),
    db: Session = Depends(get_db),
):
    """Delete the test, its problems and its submissions."""
    test = _owned_test(db, current_user, test_id)
    db.delete(test)
    db.commit()
    return None
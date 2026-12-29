"""When an attempt is over for the candidate, and when its result is final.

Without open grading both happen together, as before. Otherwise the attempt closes at once and its result
becomes final when the last accepted submission is graded. Only then are the company and the hiring workflow told.
"""
from datetime import timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as upsert

from app import models as m
from app.execution import jobs
from app.services.coding_tests import compute_test_aggregate, pass_threshold
from app.services.notifications import create_notification

J, C = jobs.J, jobs.C
GRACE = timedelta(seconds=5)          # Answers that arrived before the deadline may still be on their way through the server.


def aware(value):
    return value.replace(tzinfo=timezone.utc) if value and value.tzinfo is None else value


def naive(value):
    return value.astimezone(timezone.utc).replace(tzinfo=None) if value and value.tzinfo else value


def counts(db, *, assignment=None, test=None):
    """(open, unresolved) submissions that count for this attempt."""
    if not jobs.ready(db):
        return 0,0
    mine = J.c.assignment==assignment if assignment else J.c.test==test
    rows = db.execute(select(J.c.status,func.count()).where(mine,J.c.current,J.c.kind.in_(jobs.GRADED),J.c.resolution.is_(None),J.c.status.in_((*jobs.OPEN,*jobs.UNRESOLVED))).group_by(J.c.status)).all()
    return sum(n for s,n in rows if s in jobs.OPEN),sum(n for s,n in rows if s in jobs.UNRESOLVED)


def closing(db, *, assignment=None, test=None, lock=False):
    if not jobs.ready(db):
        return None
    q = select(C).where(C.c.assignment==assignment if assignment else C.c.test==test)
    return db.execute(q.with_for_update() if lock else q).first()


def close(db, *, assignment=None, test=None, at, auto, grace=True):
    """Record that the attempt ended. The caller holds the attempt's lock. True when the result is final now.

    Without a running engine nobody would finish it later, so `grace` is off then.
    """
    if not jobs.ready(db):
        return True
    db.execute(upsert(C).values(assignment=assignment,test=test,closed=aware(at),auto=auto).on_conflict_do_nothing())
    row = closing(db,assignment=assignment,test=test,lock=True)
    return final(db,row,grace)


def final(db, row, grace=True):
    """Set `finalized` once. False while grading is open, or while a late request may still add an answer."""
    if row.finalized:
        return False
    running, stuck = counts(db,assignment=row.assignment,test=row.test)
    if running or stuck and row.assignment:
        return False          # An official attempt waits for a person when its grading failed.
    if grace and row.assignment and row.auto and jobs.now()<row.closed+GRACE:
        return False
    return db.execute(update(C).where(C.c.id==row.id,C.c.finalized.is_(None)).values(finalized=jobs.now())).rowcount==1


def notify_company(db, assignment, auto):
    """Announce the final result once. Never answers, hidden cases, code or scores."""
    from app.services.hiring import stage_tests
    stage_tests.submitted(db,assignment)
    company = assignment.assessment.company
    if company is None:
        return
    who = assignment.candidate.name if assignment.candidate and assignment.candidate.name else "A candidate"
    title = assignment.assessment.title
    create_notification(db,company.user_id,type=m.NotificationType.assessment,title="Assessment Auto-submitted" if auto else "Assessment Submitted",
        message=f"{who}'s attempt at '{title}' was auto-submitted after the deadline." if auto else f"{who} submitted '{title}'.",
        link=f"/company/assessments/{assignment.assessment_id}")


def settle_assignment(db, aid):
    """Called after a job of a closed attempt ended, with the assignment locked."""
    row = closing(db,assignment=aid,lock=True)
    if row and final(db,row):
        notify_company(db,db.get(m.AssessmentAssignment,aid),row.auto)
        return True
    return False


def score_practice(db, test, at):
    """Problems that the runner could not grade are left out. They are not counted as wrong."""
    stuck = counts(db,test=test.id)[1]
    db.flush()
    db.expire(test,["submissions"])
    result = compute_test_aggregate([dict(score=s.score or 0,status=s.status) for s in test.submissions],max(0,test.total_problems-stuck),test.pass_percentage or pass_threshold())
    test.status, test.completed_at = m.CodingTestStatusEnum.completed,naive(at)
    test.score, test.passed, test.solved_count = result["score"],result["passed"],result["solved_count"]


def settle_test(db, tid):
    test = db.get(m.CodingTest,tid)
    row = closing(db,test=tid,lock=True)
    if not test or not row:
        return False
    if final(db,row) or row.finalized:          # A repaired submission is scored into an already final test.
        score_practice(db,test,row.closed)
        return True
    return False


def overdue(db, most=50):
    """Closed attempts that nothing else will finish: the grace period ended, or a worker stopped half-way."""
    n = 0
    # An attempt that waits for grading or for a person must not hide the ones behind it.
    held = select(J.c.id).where(J.c.assignment==C.c.assignment,J.c.current,J.c.kind.in_(jobs.GRADED),J.c.resolution.is_(None),J.c.status.in_((*jobs.OPEN,*jobs.UNRESOLVED))).exists()
    for row in db.execute(select(C).where(C.c.finalized.is_(None),C.c.created<jobs.now()-GRACE,~held).order_by(C.c.id).limit(most)).all():
        with db.begin_nested():
            if row.assignment:
                if db.query(m.AssessmentAssignment).filter_by(id=row.assignment).with_for_update(skip_locked=True).first():
                    n += settle_assignment(db,row.assignment)
            elif db.query(m.CodingTest).filter_by(id=row.test).with_for_update(skip_locked=True).first():
                n += settle_test(db,row.test)
    return n

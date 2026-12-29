"""Workflow stages on top of the existing assessments: assigning, windows, review, missed attempts and retakes.

The assessment itself, its grading and its results are the existing ones. An assignment is frozen when it is
made, so its window can be extended for one person without changing the assessment.
"""
import copy
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import insert, select, update

from app import models as m
from app.models import workflow_tables as W
from app.services.assessment_snapshot import IncompleteAssessmentError, build_paper_snapshot
from app.services.hiring import events, teams, workflow
from app.services.roadmap import now

A, I, S = W["tests"], W["instances"], W["stages"]
Q = m.AssessmentAssignment


def naive(value):
    return value.astimezone(timezone.utc).replace(tzinfo=None) if value and value.tzinfo else value


def aware(value):
    return value.replace(tzinfo=timezone.utc) if value and value.tzinfo is None else value


def current(db, iid, sid):
    return db.execute(select(A).where(A.c.instance==iid,A.c.stage==sid).order_by(A.c.attempt.desc()).limit(1).with_for_update()).first()


def assign(db, inst, sid, assessment=None, opens=None, closes=None, note=""):
    """Assign the stage's assessment, or an approved other one for a retake. The caller holds the application's row."""
    s = db.execute(select(S).where(S.c.id==sid,S.c.version==inst.version)).first()
    if not s or s.kind not in workflow.TESTS:
        raise HTTPException(409,"This is not an assessment stage.")
    app = db.get(m.Application,inst.application)
    test = db.get(m.Assessment,assessment or s.assessment or 0,with_for_update=True)
    if not test or test.company_id!=app.job.company_id:
        raise HTTPException(404,"Assessment not found")
    last = current(db,inst.id,sid)
    if last and last.status in ("assigned","submitted","passed"):
        raise HTTPException(409,"An assessment is already assigned in this stage.")
    if test.status!=m.CompanyAssessmentStatusEnum.published:
        raise HTTPException(409,"The assessment is not published.")
    first = max(filter(None,(naive(opens),test.starts_at)),default=None)
    final = min(filter(None,(naive(closes) or (naive(now())+timedelta(days=s.days) if s.days else None),test.ends_at)),default=None)
    if final and (final<=naive(now()) or first and final<=first or test.duration_minutes and final-(first or naive(now()))<timedelta(minutes=test.duration_minutes)):
        raise HTTPException(409,"The assessment window is too short or has ended.")
    old = db.query(Q).filter_by(assessment_id=test.id,candidate_id=app.user_id).with_for_update().first()
    if old and (old.status==m.AssessmentAssignmentStatusEnum.submitted and last or db.scalar(select(A.c.id).where(A.c.assignment==old.id))):
        raise HTTPException(409,"This candidate already has this assessment. Choose another published assessment for a retake, so that the first result is kept.")
    if not old:
        try:
            paper = copy.deepcopy(build_paper_snapshot(db,test))
        except IncompleteAssessmentError as exc:
            raise HTTPException(409,str(exc)) from None
        paper["assessment"].update(starts_at=first.isoformat() if first else None,ends_at=final.isoformat() if final else None)
        old = Q(assessment_id=test.id,candidate_id=app.user_id,paper_snapshot=paper,paper_version=paper["version"])
        db.add(old)
        db.flush()
    attempt = last.attempt+1 if last else 1
    done = old.status==m.AssessmentAssignmentStatusEnum.submitted
    aid = db.execute(insert(A).values(instance=inst.id,stage=sid,assignment=old.id,attempt=attempt,opens=aware(first),closes=aware(final),note=note,status="submitted" if done else "assigned",finished=aware(old.submitted_at) if done else None).returning(A.c.id)).scalar()
    if done:
        events.emit(db,f"assessment-result:{aid}","assessment.submitted",app.job.company_id,f"application:{app.id}",test=aid)
    else:
        until = f" Finish it before {final:%d %b %Y, %H:%M} UTC." if final else ""
        events.notify(db,f"stage-test:{aid}",[app.user_id],"Assessment assigned",f"{app.job.title}: “{test.title}” is ready.{until}","/dashboard/company-assessments",type="assessment",company=app.job.company_id,correlation=f"application:{app.id}")
    return aid


@events.handles("stage.assessment")
def entered(db, event):
    """Assign when a stage begins. A problem is reported to the team and never hidden."""
    inst = db.execute(select(I).where(I.c.id==event.payload["instance"]).with_for_update()).first()
    if not inst or inst.stage!=event.payload["stage"] or inst.state!="active":
        return
    last = current(db,inst.id,inst.stage)
    if last and last.status!="missed":
        return
    try:
        with db.begin_nested():
            assign(db,inst,inst.stage)
    except HTTPException as exc:
        app = db.get(m.Application,inst.application)
        events.notify(db,f"stage-test-failed:{event.id}",teams.people(db,event.company,"assessments"),"Assessment could not be assigned",f"{app.job.title}: {exc.detail}",f"/company/pipeline?application={app.id}",company=event.company)


def submitted(db, assignment):
    """Called by the one request that submitted the attempt, in its transaction."""
    if not teams.ready(db):
        return
    row = db.execute(select(A).where(A.c.assignment==assignment.id).with_for_update()).first()
    if row and row.status in ("assigned","missed"):
        db.execute(update(A).where(A.c.id==row.id).values(status="submitted",finished=now()))
        app = db.scalar(select(I.c.application).where(I.c.id==row.instance))
        events.emit(db,f"assessment-result:{row.id}","assessment.submitted",assignment.assessment.company_id,f"application:{app}",test=row.id)


@events.handles("assessment.submitted")
def scored(db, event):
    """Record the existing result and ask for a review. The result never moves the application."""
    from app.routes.company_assessment_results import _answers_index, _result_out
    row = db.execute(select(A).where(A.c.id==event.payload["test"]).with_for_update()).first()
    if not row or not row.assignment:
        return
    q = db.get(Q,row.assignment)
    result = _result_out(db,q.assessment,q,_answers_index(db,q.assessment_id,[q.id]).get(q.id,{}))
    db.execute(update(A).where(A.c.id==row.id).values(percentage=result.percentage))
    inst = db.execute(select(I).where(I.c.id==row.instance)).first()
    app = db.get(m.Application,inst.application)
    reviewers = set(db.scalars(select(W["reviews"].c.reviewer).where(W["reviews"].c.instance==inst.id,W["reviews"].c.stage==row.stage)))|set(teams.people(db,event.company,"assessments"))
    events.notify(db,f"test-review:{row.id}",reviewers,"Assessment ready for review",f"A candidate for {app.job.title} submitted “{q.assessment.title}”.",f"/company/pipeline?application={app.id}",type="assessment",company=event.company)


def held(db, c, tid):
    row = db.execute(select(A).where(A.c.id==tid)).first()
    if not row:
        raise HTTPException(404,"Assessment assignment not found")
    inst = workflow.held(db,c,row.instance)
    return inst,db.execute(select(A).where(A.c.id==tid).with_for_update()).first()


def review(db, c, tid, passed, note):
    inst,row = held(db,c,tid)
    if row.status not in ("submitted","passed","not_passed"):
        raise HTTPException(409,"There is no submitted result to review.")
    db.execute(update(A).where(A.c.id==tid).values(status="passed" if passed else "not_passed",note=note,reviewed_by=c.user.id))
    teams.log(db,c,"assessment reviewed","application",inst.application,passed=passed)


def extend(db, c, tid, closes, reason):
    """More time for one person. A running attempt keeps its own timer, because `closes` only limits its end."""
    inst,row = held(db,c,tid)
    q = db.get(Q,row.assignment or 0,with_for_update=True,populate_existing=True)
    if not q or row.status not in ("assigned","missed") or q.status==m.AssessmentAssignmentStatusEnum.submitted:
        raise HTTPException(409,"Only an unfinished assessment can be extended.")
    if closes<=now() or row.closes and closes<=row.closes:
        raise HTTPException(422,"Choose a later end.")
    if not q.paper_snapshot:
        raise HTTPException(409,"This older assignment uses the assessment's own window.")
    paper = copy.deepcopy(q.paper_snapshot)
    paper["assessment"]["ends_at"] = naive(closes).isoformat()
    q.paper_snapshot = paper
    db.execute(update(A).where(A.c.id==tid).values(closes=closes,status="assigned",note=reason))
    app = db.get(m.Application,inst.application)
    teams.log(db,c,"assessment extended","application",app.id,until=closes.isoformat())
    events.notify(db,f"test-extended:{tid}:{closes.isoformat()}",[app.user_id],"More time for your assessment",f"{app.job.title}: you can finish it until {closes.astimezone(timezone.utc):%d %b %Y, %H:%M} UTC.","/dashboard/company-assessments",type="assessment",company=c.company.id)


def retake(db, c, iid, assessment, closes, reason):
    inst = workflow.held(db,c,iid)
    c.need("decide")
    last = current(db,iid,inst.stage)
    if not last or last.status not in ("not_passed","missed"):
        raise HTTPException(409,"A retake is possible after a missed assessment or one marked as not passed.")
    tid = assign(db,inst,inst.stage,assessment,None,closes,reason)
    teams.log(db,c,"retake approved","application",inst.application)
    return tid


def missed(db):
    """Windows that ended without a submission. A running attempt is left to its own deadline."""
    n = 0
    for row in db.execute(select(A).where(A.c.status=="assigned",A.c.closes<now()-timedelta(minutes=5)).order_by(A.c.closes).limit(50).with_for_update(skip_locked=True)).all():
        q = db.get(Q,row.assignment or 0)
        if q and q.status!=m.AssessmentAssignmentStatusEnum.assigned:
            continue          # Running, or submitted and still being graded.
        db.execute(update(A).where(A.c.id==row.id).values(status="missed",finished=now()))
        app = db.get(m.Application,db.scalar(select(I.c.application).where(I.c.id==row.instance)))
        company = app.job.company_id
        events.notify(db,f"test-missed:{row.id}:{row.closes.isoformat()}",teams.people(db,company,"assessments"),"Assessment missed",f"A candidate for {app.job.title} did not submit in time. You can extend the window or approve a retake.",f"/company/pipeline?application={app.id}",company=company)
        n += 1
    return n


def view(db, iid):
    """Results for the team, by reference. No questions and no answer keys."""
    rows = db.execute(select(A,Q.assessment_id,Q.status.label("progress"),m.Assessment.title).outerjoin(Q.__table__,Q.id==A.c.assignment).outerjoin(m.Assessment.__table__,m.Assessment.id==Q.assessment_id).where(A.c.instance==iid).order_by(A.c.id)).all()
    who = teams.names(db,[r.reviewed_by for r in rows])
    return [dict(id=r.id,stage=r.stage,attempt=r.attempt,status=r.status,progress=r.progress.value if r.progress else None,assessment=r.assessment_id,title=r.title or "Removed assessment",assignment=r.assignment,percentage=r.percentage,opens=r.opens,closes=r.closes,finished=r.finished,note=r.note,reviewed_by=who.get(r.reviewed_by)) for r in rows]

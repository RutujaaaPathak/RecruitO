"""Company-managed panel calendars and candidate responses on existing interviews."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError

from app import models as m, schemas
from app.auth import RoleChecker
from app.deps import get_db, require_company_approved
from app.routes.account_settings import interview_policy
from app.routes.interviews import _enrich
from app.services import scheduling as s
from app.services.hiring import rounds, teams
from app.services.notifications import create_notification

router = APIRouter(prefix="/interview-scheduling", tags=["interviews"])
member = RoleChecker(["company", "user"])
company = RoleChecker(["company"])


def employer(db, user):
    c = db.query(m.Company).filter(teams.mine(db, user)).first()
    if not c:
        raise HTTPException(403, "Company profile required")
    require_company_approved(c)
    return c


def commit(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Booking changed. Refresh and try again.")


def calendar_out(row):
    return {**row.rules, "id": row.id, "version": row.version, "label": row.label}


@router.get("/calendars")
def calendars(user=Depends(member), db=Depends(get_db)):
    return [calendar_out(c) for c in s.calendars(db, teams.account(db, user).id)]


@router.get("/calendars/history")
def calendar_history(user=Depends(member), db=Depends(get_db)):
    events = (
        db.query(m.InterviewEvent)
        .filter_by(actor_id=user.id, action="availability")
        .order_by(m.InterviewEvent.id)
    )
    return [dict(at=s.iso(e.created_at), **e.details) for e in events]


@router.put("/calendars")
def save_calendar(payload: s.Calendar, user=Depends(member), db=Depends(get_db)):
    label = " ".join(payload.label.casefold().split())
    if user.role == "user" and label != "self":
        raise HTTPException(403, "Candidates can only set their own availability")
    if user.role == "company":
        employer(db, user)
    owner = teams.account(db, user).id
    s.lock(db, owner)
    row = db.query(m.InterviewCalendar).filter_by(owner_id=owner, label=label).first()
    rules = payload.model_dump(mode="json", exclude={"version", "label"})
    if row and row.rules == rules:
        return calendar_out(row)
    if payload.version != (row.version if row else 0):
        raise HTTPException(409, "Availability changed. Reload first.")
    if not row:
        row = m.InterviewCalendar(owner_id=owner, label=label)
        db.add(row)
    row.version = payload.version + 1
    row.rules = rules
    db.flush()
    db.add(
        m.InterviewEvent(
            actor_id=user.id,
            action="availability",
            details=dict(
                calendar=row.id, label=row.label, version=row.version, rules=rules
            ),
        )
    )
    commit(db)
    return calendar_out(row)


def owned(db, user, aid, write=False):
    c = employer(db, user)
    app = db.get(m.Application, aid)
    if not app or app.job.company_id != c.id:
        raise HTTPException(404, "Application not found")
    if write:
        s.lock(db, c.user_id, app.user_id)
        db.refresh(app, with_for_update=True)
    return app


def validate_round(db, app, plan, write=False):
    rows = (
        db.query(m.Interview)
        .filter_by(application_id=app.id)
        .filter(m.Interview.status != "cancelled")
    )
    if write:
        rows = rows.populate_existing().with_for_update()
    rounds = {r.round_number: r for r in rows}
    row = rounds.get(plan.round_number)
    if plan.interview_id is not None:
        if not row or row.id != plan.interview_id or row.status != "scheduled":
            raise HTTPException(409, "This round cannot be moved")
        if plan.version != (row.interview_preferences or {}).get("version", 0):
            raise HTTPException(409, "Round changed. Refresh first.")
    elif row:
        raise HTTPException(409, "Round already exists")
    for number in range(1, plan.round_number):
        if number not in rounds or rounds[number].status != "completed":
            raise HTTPException(409, "Complete earlier rounds first")
    return row


@router.post("/suggest")
def suggest(plan: s.Plan, user=Depends(company), db=Depends(get_db)):
    app = owned(db, user, plan.application_id)
    if (
        app.status in ("withdrawn", "rejected", "accepted")
        or not app.user.is_active
        or app.user.deleted_at
    ):
        raise HTTPException(409, "Application unavailable")
    validate_round(db, app, plan)
    choices = s.slots(db, app, app.job.company.user_id, plan, plan.interview_id)
    return dict(total=len(choices), slots=choices[:30])


@router.post("/confirm", response_model=schemas.InterviewOut)
def confirm(plan: s.Booking, user=Depends(company), db=Depends(get_db)):
    app = owned(db, user, plan.application_id, True)
    digest = s.fingerprint(plan.model_dump(mode="json"))
    prior = s.replay(db, user.id, plan.key, digest)
    if prior:
        return _enrich(prior)
    row = validate_round(db, app, plan, True)
    start = s.utc(plan.start)
    if (
        start.minute % 15
        or start.second
        or start.microsecond
        or start < s.utc(plan.after)
        or start + plan.duration * s.MIN > s.utc(plan.before)
    ):
        raise HTTPException(422, "Choose a quarter-hour slot within the search window")
    s.check(
        db,
        app,
        app.job.company.user_id,
        start,
        plan.duration,
        plan.buffer,
        plan.panel,
        plan.interview_id,
    )
    action = "rescheduled" if row else "scheduled"
    if not row:
        row = m.Interview(
            application_id=app.id,
            job_id=app.job_id,
            user_id=app.user_id,
            round_number=plan.round_number,
            status=m.InterviewStatusEnum.scheduled,
        )
        db.add(row)
    row.scheduled_at = start
    row.interview_preferences = {
        **(row.interview_preferences or interview_policy(app.job.company.user)),
        "duration": plan.duration,
        "buffer": plan.buffer,
        "panel": plan.panel,
        "response": "pending",
    }
    s.record(db, row, user.id, action, plan.key, digest)
    s.application_status(db, app)
    create_notification(
        db,
        app.user_id,
        type=m.NotificationType.interview,
        title="Interview " + action,
        message=f"Round {row.round_number} for {app.job.title}. Review the time and respond.",
        link="/dashboard/interview",
    )
    commit(db)
    return _enrich(row)


def allowed(db, user, iid, write=False):
    row = db.get(m.Interview, iid)
    if (
        not row
        or (user.role == "user" and row.user_id != user.id)
        or (user.role == "company" and not db.query(m.Company.id).filter(m.Company.id == row.job.company_id, teams.mine(db, user)).first())
    ):
        raise HTTPException(404, "Interview not found")
    if write:
        s.lock(db, row.job.company.user_id, row.user_id)
        db.refresh(row.application, with_for_update=True)
        db.refresh(row, with_for_update=True)
    return row


@router.post("/{iid}/response", response_model=schemas.InterviewOut)
def respond(iid: int, payload: s.Decision, user=Depends(member), db=Depends(get_db)):
    row = allowed(db, user, iid, True)
    candidate = user.role == "user"
    if not candidate and payload.action != "cancel":
        raise HTTPException(403, "Only candidates can respond")
    digest = s.fingerprint([iid, payload.model_dump()])
    if s.replay(db, user.id, payload.key, digest):
        return _enrich(row, candidate)
    p = dict(row.interview_preferences or interview_policy(row.job.company.user))
    if row.status != "scheduled" or payload.version != p.get("version", 0):
        raise HTTPException(409, "Interview changed. Reload first.")
    if payload.action not in ("decline", "cancel") and (
        not row.scheduled_at
        or row.scheduled_at <= m.utc_now_naive()
        or row.application.status in ("withdrawn", "accepted", "rejected")
    ):
        raise HTTPException(409, "This interview is no longer available")
    if (
        payload.action == "request_reschedule"
        and p.get("response") == "reschedule requested"
    ):
        raise HTTPException(409, "Rescheduling already requested")
    if payload.action == "accept" and p.get("response") == "accepted":
        raise HTTPException(409, "Already accepted")
    if payload.action in ("decline", "cancel"):
        row.status = m.InterviewStatusEnum.cancelled
    response = {
        "accept": "accepted",
        "decline": "declined",
        "cancel": "cancelled",
        "request_reschedule": "reschedule requested",
    }[payload.action]
    row.interview_preferences = {**p, "response": response}
    s.record(db, row, user.id, payload.action, payload.key, digest)
    s.application_status(db, row.application)
    rounds.answered(db, row, payload.action, candidate)
    create_notification(
        db,
        row.job.company.user_id if candidate else row.user_id,
        type=m.NotificationType.interview,
        title="Interview update",
        message=f"{row.job.title} round {row.round_number} · {response}",
        link="/company/interview" if candidate else "/dashboard/interview",
    )
    commit(db)
    return _enrich(row, candidate)


@router.get("/{iid}/history")
def history(iid: int, user=Depends(member), db=Depends(get_db)):
    allowed(db, user, iid)
    events = (
        db.query(m.InterviewEvent)
        .filter_by(interview_id=iid)
        .order_by(m.InterviewEvent.id)
        .all()
    )
    return [
        dict(
            action=e.action,
            at=s.iso(e.created_at),
            **(
                {k: v for k, v in e.details.items() if k not in ("panel", "buffer")}
                if user.role == "user"
                else dict(e.details, actor=e.actor_id)
            ),
        )
        for e in events
    ]

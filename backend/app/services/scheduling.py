"""Scheduling constraints shared by suggested and manual interviews. DB datetimes are UTC."""

from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
import json
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, AwareDatetime, model_validator
from sqlalchemy import or_, text

from app import models as m

MIN = timedelta(minutes=1)
UTC = timezone.utc


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Window(Input):
    day: int = Field(ge=0, le=6)
    start: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    end: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


class Calendar(Input):
    label: str = Field(default="self", min_length=1, max_length=80)
    zone: str = Field(max_length=80)
    windows: list[Window] = Field(max_length=42)
    unavailable: list[date] = Field(default_factory=list, max_length=366)
    preference: Literal["any", "morning", "afternoon"] = "any"
    version: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def valid(self):
        try:
            ZoneInfo(self.zone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Use a valid IANA time zone")
        ends = {}
        for w in sorted(self.windows, key=lambda x: x.start):
            if w.start >= w.end or w.start < ends.get(w.day, ""):
                raise ValueError("Use increasing, non-overlapping local windows")
            ends[w.day] = w.end
        return self


class Plan(Input):
    application_id: int = Field(gt=0)
    round_number: int = Field(ge=1, le=20)
    panel: list[int] = Field(min_length=1, max_length=12)
    duration: int = Field(ge=5, le=480)
    buffer: int = Field(default=0, ge=0, le=120)
    after: AwareDatetime
    before: AwareDatetime
    interview_id: int | None = None
    version: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def valid(self):
        if len(set(self.panel)) != len(self.panel):
            raise ValueError("Duplicate interviewer")
        if not timedelta(0) < self.before - self.after <= timedelta(days=31):
            raise ValueError("Choose a positive search range up to 31 days")
        if not 2000 <= self.after.year <= 2100:
            raise ValueError("Unsupported date")
        return self


class Booking(Plan):
    start: AwareDatetime
    key: str = Field(min_length=12, max_length=64)


class Decision(Input):
    action: Literal["accept", "decline", "request_reschedule", "cancel"]
    version: int = Field(ge=0)
    key: str = Field(min_length=12, max_length=64)


def utc(value):
    return value.astimezone(UTC).replace(tzinfo=None) if value.tzinfo else value


def iso(value):
    return utc(value).isoformat() + "Z" if value else None


def lock(db, *ids):
    # Use a stable lock order for all companies, candidates and calendar mutations.
    if db.get_bind().dialect.name == "postgresql":
        for i in sorted(set(ids)):
            db.execute(text("SELECT pg_advisory_xact_lock(122905,:i)"), {"i": i})


def fingerprint(data):
    return sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


def replay(db, actor, key, digest):
    if not key:
        return None
    event = (
        db.query(m.InterviewEvent).filter_by(actor_id=actor, request_key=key).first()
    )
    if event:
        if event.digest != digest:
            raise HTTPException(409, "Request key was used for another operation")
        return db.get(m.Interview, event.interview_id)


def record(db, row, actor, action, key=None, digest=None):
    p = dict(row.interview_preferences or {})
    p["version"] = p.get("version", 0) + 1
    row.interview_preferences = p
    db.flush()
    details = dict(
        start=iso(row.scheduled_at),
        status=row.status,
        round=row.round_number,
        response=p.get("response", "pending"),
        duration=p.get("duration", 30),
        buffer=p.get("buffer", 0),
        panel=p.get("panel", []),
        version=p["version"],
    )
    db.add(
        m.InterviewEvent(
            actor_id=actor,
            interview_id=row.id,
            action=action,
            request_key=key,
            digest=digest,
            details=details,
        )
    )


def calendars(db, owner):
    return (
        db.query(m.InterviewCalendar)
        .filter_by(owner_id=owner)
        .order_by(m.InterviewCalendar.id)
        .all()
    )


def availability(db, owner, candidate, panel, required=True):
    calendar = m.InterviewCalendar
    team_filter = calendar.id.in_(panel) if panel else calendar.label == "self"
    rows = db.query(calendar.owner_id, calendar.rules).filter(
        or_(calendar.owner_id == candidate, (calendar.owner_id == owner) & team_filter)
    ).all()
    chosen = [c for c in rows if c.owner_id == owner]
    personal = [c for c in rows if c.owner_id == candidate]
    if panel and len(chosen) != len(panel):
        raise HTTPException(422, "Select interviewers from your own team")
    if required and (not personal or not chosen):
        raise HTTPException(409, "Candidate and panel must save availability first")
    return [Calendar(**c.rules) for c in personal + chosen]


def busy(db, app, panel, lower, upper, ignore=None):
    company = app.job.company_id
    rows = (
        db.query(
            m.Interview.id, m.Interview.user_id, m.Interview.scheduled_at,
            m.Interview.interview_preferences["panel"].label("panel"),
            m.Interview.interview_preferences["buffer"].as_integer().label("padding"),
            m.Interview.interview_preferences["duration"].as_integer().label("minutes"),
        )
        .join(m.Job, m.Job.id == m.Interview.job_id)
        .filter(
            m.Interview.status == "scheduled",
            m.Interview.scheduled_at >= lower - timedelta(days=1),
            m.Interview.scheduled_at <= upper + timedelta(days=1),
            or_(m.Interview.user_id == app.user_id, m.Job.company_id == company),
        )
    )
    result = []
    selected = set(panel or ())
    for row in rows:
        if row.id == ignore:
            continue
        other = row.panel
        # Legacy interviews reserve the company owner. Treat unspecified panels conservatively.
        if (
            row.user_id != app.user_id
            and panel
            and other
            and selected.isdisjoint(other)
        ):
            continue
        b = row.padding or 0
        result.append(
            (
                row.scheduled_at - b * MIN,
                row.scheduled_at + ((row.minutes or 30) + b) * MIN,
            )
        )
    if panel:
        # Flexible assignment windows are not commitments. Only reserve running timers.
        from app.routes.candidate_assessment_start import _deadline_at, _paper_settings

        for attempt in db.query(m.AssessmentAssignment).filter_by(
            candidate_id=app.user_id, status="in_progress"
        ):
            if attempt.started_at:
                deadline = _deadline_at(_paper_settings(attempt), attempt.started_at)
                if deadline and deadline > lower and attempt.started_at < upper:
                    result.append((attempt.started_at, deadline))
    return result


def _compile_hours(rules):
    """Group by time zone for this search only. Keep individual time-off and preference votes."""
    zones = {}
    for rule in rules:
        week = [[] for _ in range(7)]
        for w in rule.windows:
            left, right = time.fromisoformat(w.start), time.fromisoformat(w.end)
            week[w.day].append((left.hour*60 + left.minute, right.hour*60 + right.minute))
        zones.setdefault(ZoneInfo(rule.zone), []).append(
            (week, set(rule.unavailable), rule.preference)
        )
    return zones


def _fit(start, lo, hi, zones):
    slack, preferred = 60, 0
    left = lo.replace(tzinfo=UTC)
    right = hi.replace(tzinfo=UTC)
    for zone, people in zones.items():
        a, b = left.astimezone(zone), right.astimezone(zone)
        day = a.date()
        if day != b.date() or a.utcoffset() != b.utcoffset():
            return None
        weekday = day.weekday()
        morning = start.replace(tzinfo=UTC).astimezone(zone).hour < 12
        match = "morning" if morning else "afternoon"
        # Bookings supplied through the legacy API can include fractional minutes.
        low = a.hour * 60 + a.minute
        high = b.hour * 60 + b.minute + int(bool(b.second or b.microsecond))
        for week, away, preference in people:
            if day in away:
                return None
            for opening, closing in week[weekday]:
                if opening <= low and high <= closing:
                    slack = min(slack, low-opening, closing-high)
                    break
            else:
                return None
            preferred += preference == "any" or preference == match
    return slack, preferred


def _score(start, end, origin, size, fit):
    slack, preferred = fit
    wait = max(0, (start - origin).total_seconds() / 86400)
    parts = dict(
        overlap=round(slack / 2, 2),
        preferences=round(40 * preferred / max(1, size), 2),
        waiting=round(30 * max(0, 1 - wait / 31), 2),
    )
    return dict(
        start=iso(start), end=iso(end), score=round(sum(parts.values()), 2), parts=parts
    )


def evaluate(start, duration, buffer, rules, occupied, origin):
    end = start + duration * MIN
    lo, hi = start - buffer * MIN, end + buffer * MIN
    if any(lo < right and hi > left for left, right in occupied):
        return None
    fit = _fit(start, lo, hi, _compile_hours(rules))
    return _score(start, end, origin, len(rules), fit) if fit else None


def _rank(rules, occupied, lo, hi, duration, buffer):
    zones = _compile_hours(rules)
    cursor = lo.replace(second=0, microsecond=0)
    cursor += ((-cursor.minute) % 15) * MIN
    if cursor < lo:
        cursor += 15 * MIN
    length, pad, step = duration * MIN, buffer * MIN, 15 * MIN
    result = []
    intervals = sorted(occupied)
    index = 0
    while cursor + length <= hi:
        left, right = cursor - pad, cursor + length + pad
        # Once a reservation ends before the moving window it cannot block later slots.
        while index < len(intervals) and intervals[index][1] <= left:
            index += 1
        if index == len(intervals) or intervals[index][0] >= right:
            fit = _fit(cursor, left, right, zones)
            if fit:
                result.append(_score(cursor, cursor+length, lo, len(rules), fit))
        cursor += step
    # Stable sort preserves chronological order among equally ranked starts.
    return sorted(result, key=lambda slot: -slot["score"])


def slots(db, app, owner, plan, exclude=None):
    rules = availability(db, owner, app.user_id, plan.panel)
    lo = max(m.utc_now_naive(), utc(plan.after))
    hi = utc(plan.before)
    occupied = busy(db, app, plan.panel, lo, hi, exclude)
    return _rank(rules, occupied, lo, hi, plan.duration, plan.buffer)


def check(
    db, app, owner, start, duration, buffer=0, panel=None, exclude=None, manual=False
):
    if not start or start <= m.utc_now_naive() or start.year > 2100:
        raise HTTPException(422, "Choose a future time")
    if (
        app.status in ("withdrawn", "rejected", "accepted")
        or not app.user.is_active
        or app.user.deleted_at
    ):
        raise HTTPException(409, "Application is no longer available for scheduling")
    rules = availability(db, owner, app.user_id, panel, not manual)
    occupied = busy(db, app, panel, start, start + duration * MIN, exclude)
    if not evaluate(start, duration, buffer, rules, occupied, start):
        raise HTTPException(
            409, "Time is busy or outside availability. Refresh suggestions."
        )


def application_status(db, app):
    if app.status in ("withdrawn", "rejected", "accepted"):
        return
    db.flush()
    states = {
        r.status for r in db.query(m.Interview).filter_by(application_id=app.id).all()
    }
    app.status = (
        m.ApplicationStatusEnum.shortlisted
        if "scheduled" in states
        else (
            m.ApplicationStatusEnum.interviewed
            if "completed" in states
            else m.ApplicationStatusEnum.applied
        )
    )

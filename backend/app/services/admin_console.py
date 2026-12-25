"""Privacy-limited projections shared by the admin console and exports."""
from datetime import datetime, timedelta

from sqlalchemy import String, case, cast, func, literal, or_, select, union_all

from app import models as m


def audit(db, actor, target, target_id, action):
    db.add(m.AdminAudit(actor_id=actor.id, target=target, target_id=target_id, action=action))


def preferences(db):
    return db.get(m.AdminSettings, 1) or m.AdminSettings(
        id=1, report_days=30, posting_limit=10, application_limit=25)


def latest(target, key):
    a = m.AdminAudit
    return (select(a.action).where(a.target == target, a.target_id == key)
            .order_by(a.id.desc()).limit(1).scalar_subquery())


def text(value):
    return cast(value, String)


def label(prefix, value):
    return literal(prefix) + text(value)


def row(key, title, detail, kind, state, metric, date):
    return select(key.label("id"), text(title).label("title"), text(detail).label("detail"),
                  text(kind).label("kind"), text(state).label("state"),
                  text(metric).label("metric"), date.label("date"))


def attempts():
    a, q, c, i, v, s = (m.AptitudeTest, m.McqAssessment, m.CodingTest,
                        m.MockInterview, m.VideoInterview, m.AssessmentAssignment)

    def practice(model, kind, score, suffix="%"):
        return row(model.id, label("Candidate #", model.user_id), label("Attempt #", model.id),
                   kind, model.status, text(score) + suffix, model.started_at)

    return union_all(
        practice(a, a.practice_type, a.percentage),
        practice(q, "Job MCQ", q.percentage),
        practice(c, "Coding", c.score),
        practice(i, func.coalesce(i.skill_gap["interview_type"].as_string(), "technical") + " mock",
                 i.overall_score, "/10"),
        practice(v, v.interview_type + " video", v.overall_score, "/10"),
        row(s.id, label("Candidate #", s.candidate_id), label("Assessment #", s.assessment_id),
            "Company test", s.status, None, s.started_at).where(s.started_at.isnot(None))
    ).subquery()


def directory(db, section):
    u, c, j, a, i, log = m.User, m.Company, m.Job, m.Application, m.Interview, m.AdminAudit
    if section == "users":
        return row(u.id, u.name, label("Account #", u.id), u.role,
                   case((u.is_active, "active"), else_="inactive"), None, u.created_at).where(u.deleted_at.is_(None))
    if section == "companies":
        decision = latest("company", c.id)
        state = case((c.approved, "approved"), (decision == "rejected", "rejected"), else_="pending")
        return row(c.id, c.name, c.location, c.industry, state, c.size, c.created_at).where(c.user.has(u.deleted_at.is_(None)))
    if section == "jobs":
        count = select(func.count(a.id)).where(a.job_id == j.id).scalar_subquery()
        return row(j.id, j.title, c.name, j.location,
                   case((latest("job", j.id) == "removed", "removed"), else_=text(j.status)),
                   count, j.posted_on).join(c, j.company_id == c.id)
    if section == "applications":
        return row(a.id, j.title, label("Candidate #", a.user_id), c.name, a.status,
                   a.match_score, a.created_at).join(j, a.job_id == j.id).join(c, j.company_id == c.id)
    if section == "interviews":
        return row(i.id, j.title, label("Candidate #", i.user_id), c.name, i.status,
                   i.score, func.coalesce(i.scheduled_at, i.created_at)).join(
                       j, i.job_id == j.id).join(c, j.company_id == c.id)
    if section == "assessments":
        return select(attempts())
    if section == "audit":
        return row(log.id, log.action, label("Admin #", log.actor_id), log.target,
                   "recorded", log.target_id, log.created_at)
    settings = preferences(db)
    cutoff = datetime.utcnow() - timedelta(hours=24)
    pending = directory(db, "companies").subquery()
    return union_all(
        row(pending.c.id, pending.c.title, "Review company profile", "Company approval",
            "pending", None, pending.c.date).where(pending.c.state == "pending"),
        row(j.company_id, c.name, "Job postings in 24 hours", "Posting volume",
            "review", func.count(j.id), func.max(j.posted_on)).select_from(j).join(
                c, j.company_id == c.id).where(j.posted_on >= cutoff).group_by(
                    j.company_id, c.name).having(func.count(j.id) >= settings.posting_limit),
        row(a.user_id, label("Candidate #", a.user_id), "Applications in 24 hours",
            "Application volume", "review", func.count(a.id), func.max(a.created_at)).where(
                a.created_at >= cutoff).group_by(a.user_id).having(
                    func.count(a.id) >= settings.application_limit))


def records(db, section, page, size, search, state, kind, alert_subject=None):
    data = directory(db, section).subquery()
    f = data.c
    query = select(data)
    if alert_subject is not None:
        if section == "companies":
            query = query.where(f.id == alert_subject)
        elif section in ("jobs", "applications"):
            model = m.Job if section == "jobs" else m.Application
            owner = m.Job.company_id if section == "jobs" else m.Application.user_id
            query = query.where(f.id.in_(select(model.id).where(owner == alert_subject)),
                                f.date >= datetime.utcnow() - timedelta(hours=24))
    if search.strip():
        term = search.strip().lower()
        query = query.where(or_(*(func.lower(x).contains(term, autoescape=True)
                                  for x in (f.title, f.detail, f.kind, text(f.id)))))
    if state:
        query = query.where(f.state == state)
    if kind:
        query = query.where(f.kind == kind)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    items = db.execute(query.order_by(f.date.desc(), f.kind, f.id.desc()).limit(size)
                       .offset((page-1)*size)).mappings().all()
    return {"total": total, "items": [dict(x) for x in items]}


def analytics(db, days=None):
    days = days or preferences(db).report_days
    start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days-1)
    u, j, a = m.User, m.Job, m.Application
    activity = attempts()
    sources = {
        "users": (u.created_at, u.role != m.RoleEnum.admin),
        "jobs": (j.posted_on, True),
        "applications": (a.created_at, True),
        "assessments": (activity.c.date, True),
        "accepted": (a.created_at, a.status == m.ApplicationStatusEnum.accepted),
    }
    daily = {str((start+timedelta(days=n)).date()): {} for n in range(days)}
    recent = []
    for key, (date, condition) in sources.items():
        day = func.date(date)
        counts = {str(d): count for d, count in db.execute(
            select(day, func.count()).where(date >= start, condition).group_by(day))}
        for d in daily:
            daily[d][key] = counts.get(d, 0)
        if key != "accepted":
            recent.extend({"event": key, "date": t} for t in db.scalars(
                select(date).where(condition).order_by(date.desc()).limit(8)))
    funnel = {status.value: count for status, count in db.execute(
        select(a.status, func.count()).group_by(a.status))}
    return {
        "days": days, "daily": [dict(date=d, **values) for d, values in daily.items()],
        "recent": sorted(recent, key=lambda x: x["date"], reverse=True)[:8],
        "funnel": funnel,
        "candidates": db.query(u).filter(u.role == m.RoleEnum.user, u.deleted_at.is_(None)).count(),
        "active": db.query(u).filter(u.is_active.is_(True)).count(),
        "attempts": db.scalar(select(func.count()).select_from(activity)),
        "company_tests": db.query(m.Assessment).count(),
        "pending": db.query(m.Company).filter(m.Company.approved.is_(False),
            m.Company.user.has(u.deleted_at.is_(None)),
            func.coalesce(latest("company", m.Company.id), "") != "rejected").count(),
    }

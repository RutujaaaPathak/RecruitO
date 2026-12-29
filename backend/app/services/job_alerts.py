"""Job alerts on the existing notifications. The unique key per candidate is what prevents a repeat.

New openings share one key per job, so a job that fits several alert types is announced once.
The master switch is the existing "Job alerts" setting. Email follows the existing email setting.
"""
from datetime import timedelta
import logging
from zoneinfo import ZoneInfo

from sqlalchemy import and_, delete, func, or_, select, text as sql
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.exc import OperationalError, ProgrammingError

from app import models as m
from app.database import SessionLocal
from app.models import discovery_tables as T
from app.services import deadlines, job_candidate, job_feed as feed, job_index, job_score as scoring, job_search, resume_terms as terms
from app.services.notifications import create_notification
from app.services.resume_versions import utc
from app.services.roadmap import now

L, W, S, J, I = T["alerts"], T["watch"], T["saved"], m.Job.__table__, T["index"]
KINDS = dict(matching="New openings that match my skills",companies="New openings at companies I prefer",internships="New internships",deadlines="Deadlines of jobs I saved",
             eligible="Jobs I become eligible for",demonstrated="Open jobs for a skill I just demonstrated")
EVERY, FRESH, SOON, MOST = timedelta(hours=1),7,3,5
COVER = .6
log = logging.getLogger("recruito.jobs")
_down = 0


def on(user):
    return bool((user.account_preferences or {}).get("job_alerts"))


def claim(db, uid, job, kind, key, reason):
    """Record an alert. False when the candidate was already told."""
    return db.execute(upsert(L).values(user_id=uid,job=job,kind=kind,key=key,reason=reason[:300]).on_conflict_do_nothing(index_elements=["user_id","key"]).returning(L.c.id)).scalar() is not None


def page(db, jid):
    kind = db.scalar(select(I.c.employment).where(I.c.job==jid))
    return f"/dashboard/{'internships' if kind=='internship' else 'jobs'}?job={jid}"


def notify(db, user, title, lines, jobs):
    """One notification for a group. Returns the text for an optional email."""
    more = len(lines)-MOST
    body = " ".join(lines[:MOST])+(f" {more} more." if more>0 else "")
    create_notification(db,user.id,type=m.NotificationType.system,title=title,message=body,link=page(db,jobs[0]) if len(jobs)==1 else "/dashboard/jobs?view=alerts")
    return title,body


def announce(db, job, tasks):
    """A job was opened. Tells candidates at once when their profile skills or stated choices match."""
    from app.routes import account_settings as settings
    if job.status!=m.JobStatusEnum.open or deadlines.passed(db,job):
        return
    db.flush()
    asked = set(db.scalar(select(I.c.skills).where(I.c.job==job.id)) or [])
    kind = db.scalar(select(I.c.employment).where(I.c.job==job.id))
    people = db.query(m.User).filter(m.User.role==m.RoleEnum.user,m.User.is_active.is_(True),m.User.account_preferences["job_alerts"].as_boolean().is_(True),
        ~select(T["hidden"].c.company).where(T["hidden"].c.user_id==m.User.id,T["hidden"].c.company==job.company_id).exists())
    company = job.company.name if job.company else "a company you follow"
    for user in people:
        prefs = job_candidate.preferences(db,user.id)
        if prefs["employment"] and kind and kind not in prefs["employment"]:
            continue
        shared = [terms.label(s) for s in dict.fromkeys(terms.canonical(s) for s in user.skills or [] if isinstance(s,str)) if s in asked]
        why = "matching" if prefs["alerts"]["matching"] and shared else "companies" if prefs["alerts"]["companies"] and job.company_id in prefs["companies"] else \
            "internships" if prefs["alerts"]["internships"] and kind=="internship" else None
        if not why:
            continue
        reason = dict(matching=f"{job.title} matches your profile skills: {scoring.join(shared)}." if shared else "",companies=f"{company} opened {job.title}.",internships=f"New internship: {job.title}.")[why]
        if claim(db,user.id,job.id,why,f"new:{job.id}",reason):
            title,body = notify(db,user,dict(matching="Matching job",companies="New opening",internships="New internship")[why],[reason+" Sign in to RecruitO to review the listing."],[job.id])
            settings.mail(tasks,user,"email_notifications","RecruitO job match",body)


def check(db, user):
    """Look for everything that needs the full profile. Returns the messages created."""
    today = now().date()
    who,items,_ = feed.ranked(db,user,today)
    want = who["prefs"]["alerts"]
    old = db.execute(select(W).where(W.c.user_id==user.id)).first()
    ids = [i["job"] for i in items]
    info = {r.id:r for r in db.execute(select(J.c.id,J.c.title,J.c.posted_on,J.c.company_id,I.c.employment,m.Company.name.label("company")).join(I,I.c.job==J.c.id).outerjoin(m.Company,m.Company.id==J.c.company_id).where(J.c.id.in_(ids)))} if ids else {}
    fresh = [i for i in items if i["job"] in info and (today-info[i["job"]].posted_on.date()).days<=FRESH]
    employment = who["prefs"]["employment"]
    fits = lambda i: not employment or info[i["job"]].employment is None or info[i["job"]].employment in employment
    sent = []
    def group(kind, title, found):
        """`found` is (job, key, sentence). Only new keys are mentioned."""
        news = [(j,line) for j,key,line in found if claim(db,user.id,j,kind,key,line)]
        if news:
            sent.append(notify(db,user,title,[line for _,line in news],[j for j,_ in news]))
    if want["matching"]:
        group("matching","New jobs for you",[(i["job"],f"new:{i['job']}",f"{info[i['job']].title} asks for {scoring.join(i['have'] or i['partly'])}, which you have.") for i in fresh
            if i["eligible"]!="blocked" and (i["share"] or 0)>=COVER and (i["have"] or i["partly"]) and fits(i)][:MOST])
    if want["companies"] and who["prefs"]["companies"]:
        group("companies","New at companies you prefer",[(i["job"],f"new:{i['job']}",f"{info[i['job']].company} opened {info[i['job']].title}.") for i in fresh if info[i["job"]].company_id in who["prefs"]["companies"]][:MOST])
    if want["internships"]:
        group("internships","New internships",[(i["job"],f"new:{i['job']}",f"New internship: {info[i['job']].title}.") for i in fresh if info[i["job"]].employment=="internship" and i["eligible"]!="blocked"][:MOST])
    if want["deadlines"]:
        ends = deadlines.moment(db)
        rows = db.execute(select(J.c.id,J.c.title,J.c.deadline,deadlines.zone(db).label("zone")).join(S,and_(S.c.job==J.c.id,S.c.user_id==user.id)).where(J.c.status==m.JobStatusEnum.open,ends>now(),ends<=now()+timedelta(days=SOON+1),
            ~select(m.Application.id).where(m.Application.job_id==J.c.id,m.Application.user_id==user.id).exists()).order_by(ends)).all()
        # "Today" is the day in the timezone of the deadline.
        left = lambda r: (r.deadline-now().astimezone(ZoneInfo(r.zone or deadlines.DEFAULT)).date()).days
        day = lambda r: {0:"today",1:"tomorrow"}.get(left(r)) or r.deadline.strftime("on %d %b")
        group("deadlines","Deadline soon",[(r.id,f"deadline:{r.id}:{r.deadline}",f"{r.title}, which you saved, closes {day(r)}.") for r in rows if left(r)<=SOON])
    blocked = sorted(i["job"] for i in items if i["eligible"]=="blocked")
    skills = sorted(set(who["proven"])|set(who["partial"]))
    if old:         # The first check only records the starting point.
        if want["eligible"]:
            group("eligible","You are now eligible",[(i["job"],f"eligible:{i['job']}",f"You now meet the stated rules of {info[i['job']].title}.") for i in items if i["job"] in set(old.blocked)-set(blocked) and i["job"] in info][:MOST])
        gained = [s for s in skills if s not in old.skills]
        if want["demonstrated"] and gained:
            asking = dict(db.execute(select(I.c.job,I.c.skills).where(I.c.job.in_(ids))).all()) if ids else {}
            for s in gained[:3]:
                group("demonstrated",f"You demonstrated {terms.label(s)}",[(i["job"],f"skill:{s}:{i['job']}",f"{info[i['job']].title} asks for {terms.label(s)}.") for i in items if i["job"] in info and s in asking.get(i["job"],[]) and i["eligible"]!="blocked"][:MOST])
    for q in db.execute(select(T["searches"]).where(T["searches"].c.user_id==user.id,T["searches"].c.alert)):
        found = job_search.find(db,user,q.query,q.filters)["jobs"]
        since = [c for c in found if c["group"]=="match" and not c["applied"] and c["feedback"] not in ("bad","hidden") and utc(c["posted"])>=q.created]
        group("searches",f"New for your search “{q.name}”",[(c["id"],f"new:{c['id']}",f"{c['title']}"+(f" at {c['company']}" if c["company"] else "")+".") for c in since][:MOST])
    values = dict(blocked=blocked,skills=skills,due=now()+EVERY)
    db.execute(upsert(W).values(user_id=user.id,**values).on_conflict_do_update(index_elements=["user_id"],set_=values))
    return sent


def due(db):
    """The next candidate to check, locked so that two workers never check the same one."""
    U = m.User
    return db.query(U).outerjoin(W,W.c.user_id==U.id).filter(U.role==m.RoleEnum.user,U.is_active.is_(True),U.deleted_at.is_(None),U.account_preferences["job_alerts"].as_boolean().is_(True),
        or_(W.c.due.is_(None),W.c.due<=now())).order_by(W.c.due.asc().nulls_first(),U.id).with_for_update(of=U.__table__,skip_locked=True).first()


def soon(db, uid):
    """Check this candidate at the next worker step, for example after they changed a preference."""
    db.execute(W.update().where(W.c.user_id==uid).values(due=now()))


def tick():
    """One worker step: keep the index current, then check at most one candidate."""
    global _down
    if _down:
        _down -= 1
        return False
    try:
        with SessionLocal() as db:
            if not job_index.ready(db):
                _down = 20          # The migration is pending. Look again later.
                return False
            if job_index.sync(db):
                return True
            user = due(db)
            if user is None:
                return False
            uid,address,mail = user.id,user.email,bool((user.account_preferences or {}).get("email_notifications"))
            try:
                sent = check(db,user)
                db.commit()
            except (OperationalError,ProgrammingError):
                raise
            except Exception as exc:    # Try this candidate again later. Others must not wait.
                db.rollback()
                log.warning("Job alerts for one candidate failed (%s)",type(exc).__name__)
                db.execute(upsert(W).values(user_id=uid,blocked=[],skills=[],due=now()+EVERY).on_conflict_do_update(index_elements=["user_id"],set_=dict(due=now()+EVERY)))
                db.commit()
                return True
    except (OperationalError,ProgrammingError):
        _down = 20
        return False
    if sent and mail:
        from app.routes.account_settings import deliver
        deliver(address,"RecruitO job alerts","\n\n".join(f"{t}\n{b}" for t,b in sent)+"\n\nSign in to RecruitO to review them. You can turn these emails off in Settings.")
    return True


def listing(db, uid, most=50):
    rows = db.execute(select(L).where(L.c.user_id==uid).order_by(L.c.created.desc(),L.c.id.desc()).limit(most)).all()
    found = {c["id"]:c for c in feed.cards(db,uid,list(dict.fromkeys(r.job for r in rows)))}
    return [dict(id=r.id,kind=r.kind,reason=r.reason,created=r.created,job=found[r.job]) for r in rows if r.job in found]


def purge(db, uid):
    """Used when an account is closed."""
    for t in ("alerts","watch","feeds","searches","views","hidden","feedback","saved","collections","preferences"):
        db.execute(delete(T[t]).where(T[t].c.user_id==uid))

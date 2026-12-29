"""Connects the optimizer to real calendars. A plan is only a proposal until a recruiter confirms it."""
from datetime import timedelta, timezone
from itertools import combinations

from fastapi import HTTPException
from sqlalchemy import insert, select, update

from app import models as m
from app.models import workflow_tables as W
from app.services import scheduling as s
from app.services.hiring import optimizer as opt, rounds, teams, workflow
from app.services.roadmap import now

N, D, P = W["plans"], W["details"], W["panel"]
MOST = 60
CLOSED = ("withdrawn","rejected","accepted")


def frame(db, c, spec):
    """(origin, horizon in ticks). Ticks start at midnight UTC so that they fall on quarter hours."""
    after = max(s.utc(spec["after"]),m.utc_now_naive()+timedelta(minutes=30))
    origin = after.replace(hour=0,minute=0,second=0,microsecond=0)
    before = s.utc(spec["before"])
    if not timedelta(0)<before-after<=timedelta(days=31):
        raise HTTPException(422,"Choose a future range of up to 31 days.")
    return origin,after,before


def fitting(db, c, origin, after, before, people, candidates, rooms, moving):
    """The `fits` function over saved hours and every booking that is not being planned again."""
    owner = c.company.user_id
    hours = {("interviewer",u):s.Calendar(**db.get(m.InterviewCalendar,cid).rules) for u,cid in people.items()}
    for row in db.query(m.InterviewCalendar).filter(m.InterviewCalendar.owner_id.in_(candidates or [0]),m.InterviewCalendar.label=="self"):
        hours["candidate",row.owner_id] = s.Calendar(**row.rules)
    by = {cid:u for u,cid in people.items()}
    busy = {}
    rows = db.execute(select(m.Interview.id,m.Interview.user_id,m.Interview.scheduled_at,m.Interview.interview_preferences,m.Job.company_id,D.c.room).join(m.Job,m.Job.id==m.Interview.job_id).outerjoin(D,D.c.interview==m.Interview.id)
        .where(m.Interview.status=="scheduled",m.Interview.scheduled_at>=after-timedelta(days=1),m.Interview.scheduled_at<=before+timedelta(days=1),(m.Job.company_id==c.company.id)|m.Interview.user_id.in_(candidates or [0]))).all()
    for r in rows:
        if r.id in moving:
            continue
        p = r.interview_preferences or {}
        span = (r.scheduled_at-p.get("buffer",0)*s.MIN,r.scheduled_at+(p.get("duration",30)+p.get("buffer",0))*s.MIN)
        busy.setdefault(("candidate",r.user_id),[]).append(span)
        if r.company_id==c.company.id:
            # An older booking without a panel reserves the whole team, as the existing rules do.
            for u in ([by[x] for x in p["panel"] if x in by] if p.get("panel") else people):
                busy.setdefault(("interviewer",u),[]).append(span)
            if r.room:
                busy.setdefault(("room",r.room),[]).append(span)
    memo = {}
    first, last = int((after-origin)/(opt.STEP*s.MIN))+1,int((before-origin)/(opt.STEP*s.MIN))

    def fits(who, minutes, buffer):
        key = who,minutes,buffer
        if key not in memo:
            rule, out = hours.get(who),{}
            zones = s._compile_hours([rule]) if rule else None
            for t in range(first,last-opt.ticks(minutes)+1):
                start = origin+t*opt.STEP*s.MIN
                lo, hi = start-buffer*s.MIN,start+(minutes+buffer)*s.MIN
                if any(lo<b and hi>a for a,b in busy.get(who,())):
                    continue
                if zones is None:
                    out[t] = 1          # No saved hours: a candidate may still decline, and a room has none.
                    continue
                found = s._fit(start,lo,hi,zones)
                if found:
                    out[t] = found[1]
            memo[key] = out
        return memo[key]
    return fits,last-first,first


def plan(db, c, spec):
    """Compute and store a proposal. Bookings that a candidate accepted are never moved."""
    origin,after,before = frame(db,c,spec)
    users = teams.evaluators(db,c.company.id,spec["interviewers"])
    people = rounds.calendars(db,c,users)
    if len(people)<len(users):
        raise HTTPException(409,", ".join(sorted(teams.names(db,set(users)-set(people)).values()))+" must save interview hours first.")
    if len(users)<spec["panel"]:
        raise HTTPException(422,"Choose at least as many interviewers as each panel needs.")
    known = {r["id"] for r in rounds.rooms(db,c)}
    if set(spec["rooms"])-known:
        raise HTTPException(404,"Room not found")
    if spec["mode"]=="onsite" and not spec["rooms"]:
        raise HTTPException(422,"Choose at least one room for on-site interviews.")
    apps = {a.id:a for a in db.query(m.Application).join(m.Job).filter(m.Application.id.in_(spec["applications"]),m.Job.company_id==c.company.id)}
    if len(apps)!=len(set(spec["applications"])):
        raise HTTPException(404,"Application not found")
    panels = [tuple(p) for p in combinations(sorted(users),spec["panel"])][:40]
    requests, out, moving, info = [], [], set(), {}
    live = {}
    for r in db.query(m.Interview).filter(m.Interview.application_id.in_(apps),m.Interview.status=="scheduled"):
        live[r.application_id] = r
    states = dict(db.execute(select(W["instances"].c.application,W["instances"].c.state).where(W["instances"].c.application.in_(apps))).all())
    for aid,app in apps.items():
        row, name = live.get(aid),app.user.name
        info[aid] = dict(name=name,job=app.job.title)
        reason = None
        if app.status in CLOSED or not app.user.is_active or app.user.deleted_at or states.get(aid,"active")!="active":
            reason = "The application is not active."
        elif row and (row.interview_preferences or {}).get("response")=="accepted":
            reason = "The candidate accepted the current time, so it stays as it is."
        elif row and not spec["move"]:
            reason = "An interview is already scheduled. Allow moving unconfirmed interviews to include it."
        if reason:
            out.append(dict(application=aid,**info[aid],reason=reason))
            continue
        if row:
            moving.add(row.id)
        requests.append(dict(id=aid,candidate=app.user_id,minutes=spec["minutes"],buffer=spec["buffer"],panels=panels,rooms=spec["rooms"] if spec["mode"]=="onsite" else [None],row=row))
    fits,horizon,first = fitting(db,c,origin,after,before,people,[r["candidate"] for r in requests],spec["rooms"],moving)
    old = {}
    if moving:
        for r in db.execute(select(P.c.interview,P.c.user_id).where(P.c.interview.in_(moving)).order_by(P.c.user_id)):
            old.setdefault(r.interview,[]).append(r.user_id)
        place = dict(db.execute(select(D.c.interview,D.c.room).where(D.c.interview.in_(moving))).all())
    for r in requests:
        row = r.pop("row")
        r["after"] = first
        r["current"] = (int((row.scheduled_at-origin)/(opt.STEP*s.MIN)),tuple(old.get(row.id,())),place.get(row.id)) if row else None
        r["interview"], r["version"] = (row.id,(row.interview_preferences or {}).get("version",0)) if row else (None,0)
    result = opt.solve(requests,fits,horizon)
    if opt.conflicts(requests,result["plan"]):
        raise HTTPException(500,"The proposed plan failed its own check. Nothing was stored.")
    items = []
    names = teams.names(db,users)
    spots = {r["id"]:r["name"] for r in rounds.rooms(db,c)}
    for r in requests:
        got = result["plan"].get(r["id"])
        if not got:
            out.append(dict(application=r["id"],**info[r["id"]],reason=why(r,fits,opt.options(r,fits,horizon))))
            continue
        t,panel,room = got
        start = origin+t*opt.STEP*s.MIN
        items.append(dict(application=r["id"],**info[r["id"]],start=s.iso(start),panel=[dict(id=u,name=names[u]) for u in panel],room=dict(id=room,name=spots[room]) if room else None,interview=r["interview"],version=r["version"],
            change="new" if not r["interview"] else "kept" if got==r["current"] else "moved",before=s.iso(origin+r["current"][0]*opt.STEP*s.MIN) if r["current"] else None))
    items.sort(key=lambda x:x["start"])
    data = dict(items=items,unscheduled=out,status=result["status"],gap=result["gap"],seconds=result["seconds"],quality=opt.quality(requests,result["plan"],horizon),
        fixed=db.query(m.Interview.id).join(m.Job).filter(m.Job.company_id==c.company.id,m.Interview.status=="scheduled",m.Interview.scheduled_at>=after,m.Interview.scheduled_at<=before,m.Interview.id.not_in(moving or [0])).count())
    stored = dict(spec,after=s.iso(after),before=s.iso(before))
    pid = db.execute(insert(N).values(company=c.company.id,created_by=c.user.id,spec=stored,result=data).returning(N.c.id)).scalar()
    return dict(id=pid,status="draft",spec=stored,**{k if k!="status" else "solver":v for k,v in data.items()})


def why(r, fits, choices):
    """The first cause that explains it alone."""
    if choices:
        return "Every common time is needed by another interview. Add interviewers or rooms, or widen the range."
    if not fits(("candidate",r["candidate"]),r["minutes"],r["buffer"]):
        return "The candidate has no free time of this length in the range."
    alone = [i for i in {i for p in r["panels"] for i in p} if fits(("interviewer",i),r["minutes"],r["buffer"])]
    if len(alone)<len(r["panels"][0]):
        return "Too few interviewers have free time in the range."
    if r["rooms"]!=[None] and not any(fits(("room",q),r["minutes"],r["buffer"]) for q in r["rooms"]):
        return "No room is free in the range."
    return "The candidate and the interviewers have no common free time. Ask the candidate for more hours, or widen the range."


def held(db, c, pid):
    row = db.execute(select(N).where(N.c.id==pid,N.c.company==c.company.id).with_for_update()).first()
    if not row:
        raise HTTPException(404,"Plan not found")
    return row


def apply(db, c, pid, chosen=None):
    """Book the confirmed part of a plan in one transaction. If anything changed meanwhile, nothing is booked."""
    row = held(db,c,pid)
    if row.status=="applied":
        return dict(booked=0,message="This plan was already applied.")
    if row.status!="draft" or row.created<now()-timedelta(hours=24):
        raise HTTPException(409,"This plan is out of date. Create a new one.")
    spec = row.spec
    items = [x for x in row.result["items"] if x["change"]!="kept" and (chosen is None or x["application"] in chosen)]
    apps = {x["application"]:rounds.application(db,c,x["application"]) for x in items}
    s.lock(db,c.company.user_id,*[a.user_id for a in apps.values()])       # All locks at once, in one order.
    details = {k:spec[k] for k in ("kind","mode","link","venue","instructions","timezone","rubric")}
    from datetime import datetime
    # Move first what makes room for others: free all moving interviews from the checks by handling them in one pass.
    moving = [x for x in items if x["interview"]]
    parked = {}
    for x in moving:
        meeting = db.get(m.Interview,x["interview"],with_for_update=True,populate_existing=True)
        if not meeting or meeting.status!="scheduled" or (meeting.interview_preferences or {}).get("version",0)!=x["version"]:
            raise HTTPException(409,f"The interview of {x['name']} changed after this plan was made. Nothing was booked. Create a new plan.")
        parked[x["interview"]] = meeting.scheduled_at
        meeting.scheduled_at = meeting.scheduled_at-timedelta(days=3650)
    db.flush()
    for x in items:
        start = datetime.fromisoformat(x["start"].replace("Z","+00:00")).astimezone(timezone.utc)
        try:
            rounds.schedule(db,c,apps[x["application"]],start,spec["minutes"],spec["buffer"],[p["id"] for p in x["panel"]],dict(details,room=x["room"]["id"] if x["room"] else None,stage=None),f"plan-{pid}-{x['application']}",x["interview"],x["version"])
        except HTTPException as exc:
            raise HTTPException(409,f"{x['name']}: {exc.detail} Nothing was booked. Create a new plan.") from None
    db.execute(update(N).where(N.c.id==pid).values(status="applied",decided=now()))
    teams.log(db,c,"plan applied","plan",pid,interviews=len(items))
    return dict(booked=len(items),message=f"{len(items)} interview{'s'*(len(items)!=1)} booked.")


def discard(db, c, pid):
    if held(db,c,pid).status=="draft":
        db.execute(update(N).where(N.c.id==pid).values(status="discarded",decided=now()))

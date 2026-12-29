"""Interview rounds with people from the team. Times, conflicts and history use the existing scheduling rules.

An interviewer's calendar is stored with the company, as the existing panel calendars are, and linked to the
member. So suggestions, manual bookings and the optimizer all see the same bookings.
"""
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as upsert

from app import models as m
from app.models import team_tables, workflow_tables as W
from app.services import scheduling as s
from app.services.hiring import events, scorecards, teams, workflow
from app.services.roadmap import now

D, P, O, M = W["details"], W["panel"], W["rooms"], team_tables["members"]
Z = m.InterviewStatusEnum
KINDS = {k:workflow.KINDS[k] for k in workflow.INTERVIEWS}|dict(custom="Interview")


def calendars(db, c, users=None):
    """{user id: calendar id} of the people in the team who saved their hours."""
    out = {}
    own = db.scalar(select(m.InterviewCalendar.id).where(m.InterviewCalendar.owner_id==c.company.user_id,m.InterviewCalendar.label=="self"))
    if own:
        out[c.company.user_id] = own
    out.update({r.user_id:r.calendar for r in db.execute(select(M.c.user_id,M.c.calendar).where(M.c.company==c.company.id,M.c.status=="active",M.c.calendar.is_not(None)))})
    return out if users is None else {u:out[u] for u in users if u in out}


def my_hours(db, c):
    cid = calendars(db,c,[c.user.id]).get(c.user.id)
    row = db.get(m.InterviewCalendar,cid) if cid else None
    return dict(row.rules,version=row.version) if row else None


def save_hours(db, c, rules):
    owner = c.company.user_id
    s.lock(db,owner)
    cid = calendars(db,c,[c.user.id]).get(c.user.id)
    row = db.get(m.InterviewCalendar,cid,with_for_update=True,populate_existing=True) if cid else None
    if rules.version!=(row.version if row else 0):
        raise HTTPException(409,"Your hours changed in another window. Reload them first.")
    if not row:
        row = m.InterviewCalendar(owner_id=owner,label="self" if c.user.id==owner else f"{c.user.name[:60]} #{c.user.id}".casefold(),version=0)
        db.add(row)
    row.version, row.rules = rules.version+1, rules.model_dump(mode="json",exclude={"version","label"})
    db.flush()
    if c.user.id!=owner:
        db.execute(update(M).where(M.c.company==c.company.id,M.c.user_id==c.user.id,M.c.status=="active").values(calendar=row.id))
    db.add(m.InterviewEvent(actor_id=c.user.id,action="availability",details=dict(calendar=row.id,label=row.label,version=row.version,rules=row.rules)))


def rooms(db, c):
    return [dict(id=r.id,name=r.name) for r in db.execute(select(O).where(O.c.company==c.company.id,O.c.archived.is_(False)).order_by(O.c.name))]


def add_room(db, c, name):
    rid = db.execute(upsert(O).values(company=c.company.id,name=name).on_conflict_do_update(index_elements=["company","name"],set_=dict(archived=False)).returning(O.c.id)).scalar()
    teams.log(db,c,"room saved","room",rid,name=name)
    return rid


def drop_room(db, c, rid):
    if not db.execute(update(O).where(O.c.id==rid,O.c.company==c.company.id).values(archived=True)).rowcount:
        raise HTTPException(404,"Room not found")


def application(db, c, aid):
    app = db.get(m.Application,aid)
    if not app or app.job.company_id!=c.company.id:
        raise HTTPException(404,"Application not found")
    return app


def room_busy(db, room, start, minutes, buffer, ignore=None):
    """Bookings of a room that touch [start - buffer, start + minutes + buffer)."""
    lo, hi = start-buffer*s.MIN,start+(minutes+buffer)*s.MIN
    rows = db.execute(select(m.Interview.id,m.Interview.scheduled_at,m.Interview.interview_preferences).join(D,D.c.interview==m.Interview.id).where(D.c.room==room,m.Interview.status==Z.scheduled,m.Interview.scheduled_at<hi,m.Interview.scheduled_at>lo-timedelta(days=1))).all()
    return any(r.id!=ignore and r.scheduled_at+(r.interview_preferences or {}).get("duration",30)*s.MIN>lo for r in rows)


def schedule(db, c, app, start, minutes, buffer, panel, details, key=None, interview=None, version=0):
    """Book or move one round. The caller commits. `details` has kind, mode, link, venue, room, instructions, timezone, rubric and stage."""
    from app.routes.account_settings import interview_policy
    from app.routes.interview_scheduling import validate_round
    owner = c.company.user
    s.lock(db,owner.id,app.user_id)
    db.refresh(app,with_for_update=True)
    start = s.utc(start)
    digest = s.fingerprint([app.id,s.iso(start),minutes,buffer,sorted(panel),details,interview,version])
    prior = s.replay(db,c.user.id,key,digest)
    if prior:
        return prior
    panel = teams.evaluators(db,c.company.id,panel)
    if not panel:
        raise HTTPException(422,"Choose at least one interviewer.")
    ids = calendars(db,c,panel)
    if len(ids)<len(panel):
        missing = teams.names(db,set(panel)-set(ids))
        raise HTTPException(409,", ".join(sorted(missing.values()))+" must save interview hours first.")
    if details["room"] and not db.scalar(select(O.c.id).where(O.c.id==details["room"],O.c.company==c.company.id,O.c.archived.is_(False))):
        raise HTTPException(404,"Room not found")
    if details["rubric"]:
        scorecards.rubric(db,c,details["rubric"])
    inst = db.execute(select(W["instances"]).where(W["instances"].c.application==app.id)).first()
    if inst and inst.state!="active":
        raise HTTPException(409,"This application is not active in its workflow.")
    if inst and not details["stage"]:
        here = db.execute(select(W["stages"]).where(W["stages"].c.id==inst.stage)).first()
        if here.kind in workflow.INTERVIEWS:
            details = dict(details,stage=here.id,rubric=details["rubric"] or here.rubric)
    if details["stage"] and (not inst or not db.scalar(select(W["stages"].c.id).where(W["stages"].c.id==details["stage"],W["stages"].c.version==inst.version))):
        raise HTTPException(422,"This stage is not part of the application's workflow.")
    if interview:
        row = db.get(m.Interview,interview)
        if not row or row.application_id!=app.id:
            raise HTTPException(404,"Interview not found")
        number = row.round_number
    else:
        number = (db.scalar(select(func.max(m.Interview.round_number)).where(m.Interview.application_id==app.id,m.Interview.status!=Z.cancelled)) or 0)+1
    row = validate_round(db,app,s.Plan.model_construct(round_number=number,interview_id=interview,version=version),True)
    s.check(db,app,owner.id,start,minutes,buffer,sorted(ids.values()),interview,manual=True)
    if details["room"] and room_busy(db,details["room"],start,minutes,buffer,interview):
        raise HTTPException(409,"This room is already booked at that time.")
    moved = row is not None and row.scheduled_at!=start
    fresh = row is None
    if fresh:
        row = m.Interview(application_id=app.id,job_id=app.job_id,user_id=app.user_id,round_number=number,status=Z.scheduled)
        db.add(row)
    row.scheduled_at = start
    before = row.interview_preferences or interview_policy(owner)
    row.interview_preferences = {**before,"duration":minutes,"buffer":buffer,"panel":sorted(ids.values()),"response":"pending" if fresh or moved else before.get("response","pending")}
    s.record(db,row,c.user.id,"scheduled" if fresh else "rescheduled" if moved else "details_changed",key,digest)
    s.application_status(db,app)
    values = dict(details,updated=now())
    db.execute(upsert(D).values(interview=row.id,**values).on_conflict_do_update(index_elements=["interview"],set_=values))
    old = set(db.scalars(select(P.c.user_id).where(P.c.interview==row.id)))
    db.execute(delete(P).where(P.c.interview==row.id,P.c.user_id.not_in(panel)))
    if set(panel)-old:
        db.execute(insert(P),[dict(interview=row.id,user_id=u) for u in panel if u not in old])
    scorecards.release(db,row.id,panel)
    if details["rubric"]:
        due = (start+minutes*s.MIN+timedelta(days=2)).replace(tzinfo=s.UTC)
        scorecards.request(db,c.company.id,app.id,details["rubric"],panel,row.id,details["stage"],due,f"{app.job.title}, round {number}")
    said = "scheduled" if fresh else "rescheduled" if moved else "updated"
    tag = f"interview:{row.id}:{row.interview_preferences['version']}"
    events.notify(db,tag+":candidate",[app.user_id],"Interview "+said,f"Round {number} for {app.job.title}. Review the time and respond.","/dashboard/interview",type="interview",company=c.company.id,correlation=f"application:{app.id}")
    events.notify(db,tag+":panel",[u for u in panel if u!=c.user.id],"Interview "+said,f"You are an interviewer for {app.job.title}, round {number}.","/company/my-reviews",type="interview",company=c.company.id,correlation=f"application:{app.id}")
    teams.log(db,c,"interview "+said,"application",app.id,interview=row.id)
    return row


def held(db, c, iid):
    row = db.get(m.Interview,iid)
    if not row or row.job.company_id!=c.company.id:
        raise HTTPException(404,"Interview not found")
    s.lock(db,c.company.user_id,row.user_id)
    db.refresh(row.application,with_for_update=True)
    db.refresh(row,with_for_update=True)
    return row


def attach(db, iid):
    """Older interviews have no details row until one is needed."""
    db.execute(upsert(D).values(interview=iid,kind="custom").on_conflict_do_nothing())


def finish(db, c, iid, attendance, version):
    """Completed, or somebody did not come. An absence is recorded and never judged."""
    row = held(db,c,iid)
    if "interviews" not in c.can and not db.scalar(select(P.c.user_id).where(P.c.interview==iid,P.c.user_id==c.user.id)):
        raise HTTPException(404,"Interview not found")
    if row.status!=Z.scheduled or version!=(row.interview_preferences or {}).get("version",0):
        raise HTTPException(409,"This interview changed. Reload it first.")
    if not row.scheduled_at or row.scheduled_at>m.utc_now_naive():
        raise HTTPException(409,"This interview has not started yet.")
    attach(db,iid)
    db.execute(update(D).where(D.c.interview==iid).values(attendance=attendance,updated=now()))
    row.status = Z.completed if attendance=="attended" else Z.cancelled
    if attendance!="attended":
        db.execute(update(D).where(D.c.interview==iid).values(cancel_reason="The candidate did not attend." if attendance=="candidate_absent" else "An interviewer could not attend."))
        row.interview_preferences = {**row.interview_preferences,"response":"cancelled"}
        scorecards.release(db,iid)
    s.record(db,row,c.user.id,"completed" if attendance=="attended" else attendance)
    s.application_status(db,row.application)
    text = "has been completed." if attendance=="attended" else "did not take place. The company can offer a new time."
    events.notify(db,f"interview:{iid}:{attendance}",[row.user_id],"Interview update",f"Round {row.round_number} for {row.job.title} {text}","/dashboard/interview",type="interview",company=c.company.id)
    teams.log(db,c,"interview "+attendance.replace("_"," "),"application",row.application_id,interview=iid)


def cancel(db, c, iid, reason, version):
    row = held(db,c,iid)
    if row.status!=Z.scheduled or version!=(row.interview_preferences or {}).get("version",0):
        raise HTTPException(409,"This interview changed. Reload it first.")
    attach(db,iid)
    row.status = Z.cancelled
    row.interview_preferences = {**(row.interview_preferences or {}),"response":"cancelled"}
    db.execute(update(D).where(D.c.interview==iid).values(cancel_reason=reason,updated=now()))
    scorecards.release(db,iid)
    s.record(db,row,c.user.id,"cancel")
    s.application_status(db,row.application)
    panel = [u for u in db.scalars(select(P.c.user_id).where(P.c.interview==iid)) if u!=c.user.id]
    events.notify(db,f"interview:{iid}:cancelled",[row.user_id,*panel],"Interview cancelled",f"Round {row.round_number} for {row.job.title} was cancelled. Reason: {reason}",None,type="interview",company=c.company.id)
    teams.log(db,c,"interview cancelled","application",row.application_id,interview=iid,reason=reason)


def answered(db, row, action, candidate):
    """The candidate's answer, or a cancellation, from the interview pages that existed before panels."""
    if not teams.ready(db):
        return
    if action in ("decline","cancel"):
        scorecards.release(db,row.id)
        db.execute(update(D).where(D.c.interview==row.id).values(cancel_reason="The candidate declined." if candidate else "The company cancelled.",updated=now()))
    panel = [u for u in db.scalars(select(P.c.user_id).where(P.c.interview==row.id)) if u!=row.job.company.user_id]
    version = row.interview_preferences["version"]
    events.notify(db,f"interview:{row.id}:{version}:answer",panel,"Interview update",f"{row.job.title}, round {row.round_number}: {row.interview_preferences['response']}.","/company/my-reviews",type="interview",company=row.job.company_id)


def views(db, rows, candidate=False):
    """Interviews with their details, in a fixed number of queries."""
    ids = [r.id for r in rows] or [0]
    details = {r.interview:r for r in db.execute(select(D,O.c.name.label("place")).outerjoin(O,O.c.id==D.c.room).where(D.c.interview.in_(ids)))}
    panel = {}
    for r in db.execute(select(P.c.interview,m.User.id,m.User.name).join(m.User.__table__,m.User.id==P.c.user_id).where(P.c.interview.in_(ids)).order_by(m.User.name)):
        panel.setdefault(r.interview,[]).append(dict(id=r.id,name=r.name))
    out = []
    for r in rows:
        d, p = details.get(r.id),r.interview_preferences or {}
        x = dict(id=r.id,application=r.application_id,round=r.round_number or 1,status=r.status.value,at=s.iso(r.scheduled_at),minutes=p.get("duration",30),response=p.get("response","pending"),version=p.get("version",0),job=dict(id=r.job_id,title=r.job.title),
            kind=d.kind if d else None,label=KINDS.get(d.kind,"Interview") if d else "Interview",mode=d.mode if d else None,link=d.link if d else None,venue=" · ".join(filter(None,(d.venue,d.place))) if d else None,instructions=d.instructions if d else "",timezone=d.timezone if d else None,
            cancel_reason=d.cancel_reason if d else None,attendance=d.attendance if d else None)
        if candidate:
            x.update(company=r.job.company.name,panel=[q["name"] for q in panel.get(r.id,[])])
        else:
            x.update(candidate=dict(id=r.user_id,name=r.user.name),panel=panel.get(r.id,[]),buffer=p.get("buffer",0),rubric=d.rubric if d else None,stage=d.stage if d else None,room=d.room if d else None)
        out.append(x)
    return out


def mine(db, c):
    """An interviewer's own rounds."""
    rows = db.query(m.Interview).join(P,P.c.interview==m.Interview.id).join(m.Job,m.Job.id==m.Interview.job_id).filter(P.c.user_id==c.user.id,m.Job.company_id==c.company.id).order_by(m.Interview.scheduled_at.desc()).limit(100).all()
    return views(db,rows)

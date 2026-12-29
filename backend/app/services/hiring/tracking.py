"""Reading a pipeline: the board, one application for the team, and the candidate's own timeline."""
from fastapi import HTTPException
from sqlalchemy import case, func, or_, select

from app import models as m
from app.models import offer_tables, team_tables, talent_tables, workflow_tables as W
from app.services import scheduling as s
from app.services.hiring import offers, rounds, scorecards, stage_tests, teams, workflow
from app.services.roadmap import now

I, S, X, U, A, K, D = (W[k] for k in ("instances","stages","moves","reviews","tests","cards","details"))
P, J, N, O, Q = m.Application.__table__, m.Job.__table__, m.User.__table__, offer_tables["offers"], m.Interview.__table__
SHARED = dict(start="Application received",advance="Moved to the next stage",skip="Moved to the next stage",hold="On hold",resume="Active again",select="Selected",reject="Application closed by the company",withdraw="You withdrew",reopen="Reopened",complete="Joined")
SHARED["return"] = "Under review again"


def like(text):
    return "%"+text.replace("\\","\\\\").replace("%","\\%").replace("_","\\_")+"%"


def board(db, c, job, text="", stage=None, state=None, reviewer=None, late=False, sort="entered", page=1, size=50):
    """One vacancy. Counts cover every application, the rows one page, in a fixed number of queries."""
    if not db.scalar(select(J.c.id).where(J.c.id==job,J.c.company_id==c.company.id)):
        raise HTTPException(404,"Job not found")
    mine = select(I).join(P,P.c.id==I.c.application).where(P.c.job_id==job)
    counts = db.execute(select(I.c.version,I.c.stage,I.c.state,func.count().label("n")).join(P,P.c.id==I.c.application).where(P.c.job_id==job).group_by(I.c.version,I.c.stage,I.c.state)).all()
    using = db.scalar(select(W["jobs"].c.version).where(W["jobs"].c.job==job))
    ids = sorted({r.version for r in counts}|({using} if using else set()),key=lambda v:(v!=using,-v))
    paths = {v:workflow.stages(db,v) for v in ids}
    numbers = dict(db.execute(select(W["versions"].c.id,W["versions"].c.number).where(W["versions"].c.id.in_(ids or [0]))).all())
    q = select(I,N.c.name,N.c.id.label("user"),P.c.status.label("status"),P.c.match_score,P.c.created_at,S.c.name.label("stage_name"),S.c.kind).join(P,P.c.id==I.c.application).join(N,N.c.id==P.c.user_id).join(S,S.c.id==I.c.stage).where(P.c.job_id==job)
    if text:
        q = q.where(N.c.name.ilike(like(text)))
    if stage:
        q = q.where(I.c.stage==stage)
    q = q.where(I.c.state==state) if state else q
    if reviewer:
        q = q.where(select(U.c.id).where(U.c.instance==I.c.id,U.c.stage==I.c.stage,U.c.reviewer==reviewer).exists())
    if late:
        q = q.where(I.c.due<now(),I.c.state.in_(("active","selected")))
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    order = dict(entered=(I.c.entered.asc(),),due=(I.c.due.asc().nulls_last(),),name=(func.lower(N.c.name),),applied=(P.c.created_at.desc(),))[sort]
    rows = db.execute(q.order_by(*order,I.c.id).limit(size).offset((page-1)*size)).all()
    waiting = db.scalar(select(func.count()).select_from(P).where(P.c.job_id==job,P.c.status.not_in(("withdrawn","rejected","accepted")),~select(I.c.id).where(I.c.application==P.c.id).exists()))
    return dict(job=job,version=using,versions=[dict(id=v,number=numbers[v],current=v==using,stages=[dict(st,counts={r.state:r.n for r in counts if r.stage==st["id"]}) for st in paths[v]]) for v in ids],
        total=total,page=page,size=size,outside=waiting,rows=enrich(db,c,rows,paths))


def enrich(db, c, rows, paths):
    ids, apps = [r.id for r in rows] or [0],[r.application for r in rows] or [0]
    review, tests, cards, meet, offer = {},{},{},{},{}
    for r in db.execute(select(U.c.instance,U.c.stage,U.c.status,U.c.reviewer,N.c.name).join(N,N.c.id==U.c.reviewer).where(U.c.instance.in_(ids))):
        review.setdefault((r.instance,r.stage),[]).append(dict(id=r.reviewer,name=r.name,done=r.status=="done"))
    for r in db.execute(select(A.c.instance,A.c.stage,A.c.status,A.c.percentage,A.c.closes).where(A.c.instance.in_(ids)).order_by(A.c.attempt)):
        tests[r.instance,r.stage] = dict(status=r.status,percentage=r.percentage,closes=r.closes)
    for r in db.execute(select(K.c.application,func.count().filter(K.c.status=="draft").label("open"),func.count().label("all")).where(K.c.application.in_(apps)).group_by(K.c.application)):
        cards[r.application] = dict(open=r.open,total=r.all)
    for r in db.execute(select(Q.c.application_id,Q.c.status,Q.c.scheduled_at,Q.c.round_number,Q.c.interview_preferences["response"].as_string().label("response")).where(Q.c.application_id.in_(apps),Q.c.status!="cancelled").order_by(Q.c.round_number)):
        meet[r.application_id] = dict(status=r.status.value,at=s.iso(r.scheduled_at),round=r.round_number,response=r.response)
    for r in db.execute(select(O.c.application,O.c.status).where(O.c.application.in_(apps)).order_by(O.c.id)):
        offer[r.application] = r.status
    full, out = "applications" in c.can,[]
    for r in rows:
        path = [type("Stage",(),x) for x in paths[r.version]]
        out.append(dict(id=r.id,application=r.application,candidate=dict(id=r.user,name=r.name),state=r.state,stage=r.stage,stage_name=r.stage_name,kind=r.kind,version=r.version,entered=r.entered,due=r.due,late=bool(r.due and r.due<now() and r.state in ("active","selected")),revision=r.revision,applied=s.iso(r.created_at),
            match=r.match_score if full else None,reviewers=review.get((r.id,r.stage),[]),assessment=tests.get((r.id,r.stage)),feedback=cards.get(r.application),interview=meet.get(r.application),offer=offer.get(r.application),actions=workflow.actions(r,path,c.can)))
    return out


def history(db, iid):
    a, b = S.alias(),S.alias()
    rows = db.execute(select(X,a.c.name.label("source"),b.c.name.label("target")).outerjoin(a,a.c.id==X.c.from_stage).outerjoin(b,b.c.id==X.c.to_stage).where(X.c.instance==iid).order_by(X.c.id)).all()
    who = teams.names(db,[r.actor for r in rows])
    return [dict(id=r.id,action=r.action,source=r.source,target=r.target,state=r.to_state,reason=r.reason,by=who.get(r.actor,"RecruitO"),at=r.created) for r in rows]


def detail(db, c, aid):
    """One application for the team. Contact details follow the candidate's sharing choice and the role."""
    from app.routes.account_settings import visible
    app = rounds.application(db,c,aid)
    inst = db.execute(select(I).where(I.c.application==aid)).first()
    path = workflow.ordered(db,inst.version) if inst else []
    here = next((x for x in path if inst and x.id==inst.stage),None)
    notes = db.execute(select(W["notes"]).where(W["notes"].c.application==aid).order_by(W["notes"].c.id.desc())).all() if "applications" in c.can else []
    who = teams.names(db,[n.author for n in notes])
    meetings = db.query(m.Interview).filter_by(application_id=aid).order_by(m.Interview.round_number,m.Interview.id).all()
    reviews = db.execute(select(U,N.c.name).join(N,N.c.id==U.c.reviewer).where(U.c.instance==inst.id).order_by(U.c.id)).all() if inst else []
    offer = db.execute(select(O).where(O.c.application==aid).order_by(O.c.id.desc())).first()
    return dict(application=aid,candidate=dict(id=app.user_id,name=app.user.name),job=dict(id=app.job_id,title=app.job.title),status=app.status.value,applied=s.iso(app.created_at),
        contact=dict(email=app.user.email,phone=app.user.phone) if "contact" in c.can and visible(app.user) else None,
        workflow=dict(id=inst.id,state=inst.state,stage=inst.stage,revision=inst.revision,entered=inst.entered,due=inst.due,stages=workflow.stages(db,inst.version),blockers=workflow.blockers(db,inst,here) if inst.state in ("active","selected") else [],actions=workflow.actions(inst,path,c.can)) if inst else None,
        history=history(db,inst.id) if inst else [],tests=stage_tests.view(db,inst.id) if inst else [],interviews=rounds.views(db,meetings),feedback=scorecards.gathered(db,c,aid) if "scorecards" in c.can else None,
        reviews=[dict(id=r.id,stage=r.stage,reviewer=dict(id=r.reviewer,name=r.name),status=r.status,note=r.note if "applications" in c.can else "",due=r.due,finished=r.finished) for r in reviews],
        notes=[dict(id=n.id,body=n.body,shared=n.shared,by=who.get(n.author),at=n.created) for n in notes],offer=dict(id=offer.id,status=offer.status) if offer else None)


def mine(db, c):
    """What waits for this person: reviews, scorecards and interviews."""
    rows = db.execute(select(U,S.c.name.label("stage_name"),S.c.instructions,N.c.name.label("candidate"),J.c.title,P.c.id.label("app")).join(I,I.c.id==U.c.instance).join(P,P.c.id==I.c.application).join(J,J.c.id==P.c.job_id).join(N,N.c.id==P.c.user_id).join(S,S.c.id==U.c.stage)
        .where(U.c.reviewer==c.user.id,J.c.company_id==c.company.id).order_by(case((U.c.status=="assigned",0),else_=1),U.c.due.asc().nulls_last(),U.c.id.desc()).limit(100)).all()
    return dict(reviews=[dict(id=r.id,application=r.app,candidate=r.candidate,job=r.title,stage=r.stage_name,instructions=r.instructions,status=r.status,note=r.note,due=r.due) for r in rows],scorecards=scorecards.mine(db,c),interviews=rounds.mine(db,c),hours=rounds.my_hours(db,c))


def packet(db, c, aid):
    """What an assigned reviewer may read: the submitted resume and the job, without contact details."""
    from app.models import resume_tables
    from app.services.hiring.talent import scrub
    app = rounds.application(db,c,aid)
    inst = db.scalar(select(I.c.id).where(I.c.application==aid))
    assigned = db.scalar(select(U.c.id).where(U.c.instance==inst,U.c.reviewer==c.user.id).limit(1)) or db.scalar(select(K.c.id).where(K.c.application==aid,K.c.reviewer==c.user.id).limit(1)) \
        or db.scalar(select(W["panel"].c.user_id).join(m.Interview,m.Interview.id==W["panel"].c.interview).where(m.Interview.application_id==aid,W["panel"].c.user_id==c.user.id).limit(1))
    if not assigned and "applications" not in c.can:
        raise HTTPException(404,"Application not found")
    from app.routes.account_settings import visible
    if not visible(app.user):
        return dict(application=aid,candidate=app.user.name,job=dict(title=app.job.title,description=app.job.description,skills=app.job.skills or []),resume=None,message="The candidate has switched profile sharing off.")
    Z = resume_tables["snapshots"]
    snap = db.execute(select(Z).where(Z.c.application==aid)).mappings().first()
    sections = []
    for x in ((snap or {}).get("content") or {}).get("sections",[]):
        if x.get("visible",True):
            sections.append(dict(title=x["title"],items=[dict(title=scrub(i["title"]),subtitle=scrub(i["subtitle"]),dates=" to ".join(filter(None,(i["start"],i["end"]))),text=scrub(i["text"]),bullets=[scrub(b) for b in i["bullets"]],tags=i["tags"]) for i in x["items"]]))
    return dict(application=aid,candidate=app.user.name,job=dict(title=app.job.title,description=app.job.description,skills=app.job.skills or []),resume=sections or None,message=None if sections else "No structured resume was submitted with this application.")


def candidate(db, user, aid):
    """The candidate's timeline from recorded events. Notes, scores, reviewers and reasons stay inside the company."""
    app = db.get(m.Application,aid)
    if not app or app.user_id!=user.id:
        raise HTTPException(404,"Application not found")
    inst = db.execute(select(I).where(I.c.application==aid)).first()
    events_ = [dict(at=app.created_at,text=f"You applied for {app.job.title}",kind="application")]
    stages_, tests = [],[]
    if inst:
        path = workflow.stages(db,inst.version)
        place = next(n for n,x in enumerate(path) if x["id"]==inst.stage)
        done = inst.state=="completed"
        skipped = {r.from_stage for r in db.execute(select(X.c.from_stage).where(X.c.instance==inst.id,X.c.action=="skip"))}
        stages_ = [dict(name=x["name"],label=x["label"],status="skipped" if x["id"] in skipped and n<place else "done" if n<place or done else "current" if n==place and inst.state in ("active","selected","on_hold") else "stopped" if n==place else "next",instructions=x["instructions"] if n==place else "") for n,x in enumerate(path)]
        for h in history(db,inst.id):
            if h["action"] in SHARED and h["action"]!="start":
                events_.append(dict(at=h["at"],text=SHARED[h["action"]]+(f": {h['target']}" if h["action"] in ("advance","skip","return") else ""),kind="stage"))
        for t in stage_tests.view(db,inst.id):
            state = t["status"] if t["status"] in ("assigned","missed") else "submitted"
            tests.append(dict(title=t["title"],status=state,progress=t["progress"],opens=t["opens"],closes=t["closes"]))
            if t["finished"] and state=="submitted":
                events_.append(dict(at=t["finished"],text=f"You submitted “{t['title']}”",kind="assessment"))
    meetings = rounds.views(db,db.query(m.Interview).filter_by(application_id=aid).order_by(m.Interview.round_number,m.Interview.id).all(),True)
    for e in db.execute(select(m.InterviewEvent.action,m.InterviewEvent.created_at,Q.c.round_number).join(Q,Q.c.id==m.InterviewEvent.interview_id).where(Q.c.application_id==aid,m.InterviewEvent.action!="details_changed").order_by(m.InterviewEvent.id)):
        events_.append(dict(at=e.created_at,text=f"Interview round {e.round_number}: {e.action.replace('_',' ')}",kind="interview"))
    offered = [offers.view(db,r,"candidate") for r in db.execute(select(O).where(O.c.application==aid,O.c.issued.is_not(None)).order_by(O.c.id))]
    for o in offered:
        events_ += [dict(at=h["at"],text="Offer "+h["action"],kind="offer") for h in o["history"] if h["action"] in ("issued","accepted","declined","withdrawn","expired")]
    feedback = [dict(body=n.body,at=n.created) for n in db.execute(select(W["notes"]).where(W["notes"].c.application==aid,W["notes"].c.shared).order_by(W["notes"].c.id))]
    joining = next((j for j in offers.joining(db,user=user.id) if j["application"]==aid),None)
    todo = [dict(text=f"Finish “{t['title']}”",due=t["closes"],link="/dashboard/company-assessments") for t in tests if t["status"]=="assigned"]
    todo += [dict(text=f"Answer the invitation to interview round {x['round']}",due=x["at"],link="/dashboard/interview") for x in meetings if x["status"]=="scheduled" and x["response"]=="pending"]
    todo += [dict(text="Answer the offer",due=o["expires"],link=f"/dashboard/offers?id={o['id']}") for o in offered if o["status"]=="issued"]
    todo += [dict(text="Confirm your joining date",due=None,link="/dashboard/offers?view=joining")] if joining and joining["status"]=="planned" and joining["day"] else []
    zone = lambda t: t.replace(tzinfo=s.UTC) if t.tzinfo is None else t.astimezone(s.UTC)
    for e in events_:
        e["at"] = zone(e["at"])
    final = app.status in (m.ApplicationStatusEnum.withdrawn,m.ApplicationStatusEnum.rejected) or inst is not None and inst.state=="completed"
    return dict(application=aid,job=dict(id=app.job_id,title=app.job.title),company=app.job.company.name,status=app.status.value,state=inst.state if inst else None,stages=stages_,pending=todo,events=sorted(events_,key=lambda e:e["at"]),assessments=tests,interviews=meetings,
        offers=[dict(id=o["id"],status=o["status"],expires=o["expires"]) for o in offered],joining=joining,feedback=feedback,can_withdraw=not final)

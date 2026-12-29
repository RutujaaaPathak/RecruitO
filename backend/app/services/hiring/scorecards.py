"""Rubrics and independent feedback.

    result(card)  = sum(weight * score) / 100            on the rubric's 1 to 5 scale
    mean          = average of the submitted results
    dispersion    = standard deviation of the submitted results
    agreement     = 1 - mean(|a - b|) / 4                over all pairs and criteria
A reviewer sees nobody else's feedback before submitting their own. Nothing here decides about a candidate.
"""
from itertools import combinations
from statistics import mean, pstdev

from fastapi import HTTPException
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as upsert

from app import models as m
from app.models import workflow_tables as W
from app.services.hiring import events, teams
from app.services.roadmap import now

R, C, K, P = W["rubrics"], W["criteria"], W["cards"], W["scores"]
RECOMMEND = dict(strong_yes="Strong yes",yes="Yes",unsure="Not sure",no="No",strong_no="Strong no")
STARTER = [("Technical knowledge","Explains concepts correctly and knows their limits.",35),("Problem solving","Breaks a problem down, tests ideas and handles hints.",35),("Communication","Explains clearly and listens to the question.",15),("Collaboration","Gives concrete examples of working with others.",15)]


def rubric(db, c, rid):
    row = db.execute(select(R).where(R.c.id==rid,R.c.company==c.company.id)).first()
    if not row:
        raise HTTPException(404,"Rubric not found")
    return row


def criteria(db, ids):
    out = {}
    for r in db.execute(select(C).where(C.c.rubric.in_(ids or [0])).order_by(C.c.rubric,C.c.position)):
        out.setdefault(r.rubric,[]).append(dict(id=r.id,name=r.name,guidance=r.guidance,weight=r.weight))
    return out


def rubrics(db, c):
    """The newest version of each rubric."""
    rows = db.execute(select(R).where(R.c.company==c.company.id).order_by(R.c.name,R.c.number.desc())).all()
    newest = {}
    for r in rows:
        newest.setdefault(r.name,r)
    rows = [r for r in newest.values() if not r.archived]
    parts = criteria(db,[r.id for r in rows])
    return [dict(id=r.id,name=r.name,number=r.number,criteria=parts.get(r.id,[])) for r in rows]


def save_rubric(db, c, name, rows):
    """Saving a known name adds a version, so feedback keeps the rubric it was given with."""
    if sum(r["weight"] for r in rows)!=100:
        raise HTTPException(422,"The weights must add up to 100.")
    if len({r["name"].casefold() for r in rows})!=len(rows):
        raise HTTPException(422,"Give each criterion its own name.")
    db.execute(select(m.Company.id).where(m.Company.id==c.company.id).with_for_update())
    last = db.scalar(select(func.max(R.c.number)).where(R.c.company==c.company.id,R.c.name==name)) or 0
    rid = db.execute(insert(R).values(company=c.company.id,name=name,number=last+1,created_by=c.user.id).returning(R.c.id)).scalar()
    db.execute(insert(C),[dict(rubric=rid,position=n,**r) for n,r in enumerate(rows,1)])
    teams.log(db,c,"saved","rubric",rid,name=name,version=last+1)
    return rid


def archive(db, c, rid):
    row = rubric(db,c,rid)
    db.execute(update(R).where(R.c.company==c.company.id,R.c.name==row.name).values(archived=True))


def request(db, company, application, rubric_id, reviewers, interview=None, stage=None, due=None, title=""):
    """Ask for feedback. Asking twice changes nothing."""
    for u in reviewers:
        cid = db.execute(upsert(K).values(application=application,interview=interview,stage=stage,rubric=rubric_id,reviewer=u,due=due).on_conflict_do_nothing().returning(K.c.id)).scalar()
        if cid:
            events.notify(db,f"scorecard:{cid}",[u],"Feedback requested",f"Please fill in a scorecard for {title}.","/company/my-reviews",company=company,correlation=f"application:{application}")


def release(db, interview, keep=()):
    """Drafts of people who left the panel. Submitted feedback always stays."""
    db.execute(delete(K).where(K.c.interview==interview,K.c.status=="draft",K.c.reviewer.not_in(list(keep) or [0])))


def out(db, rows):
    parts, scores = criteria(db,list({r.rubric for r in rows})),{}
    for s in db.execute(select(P).where(P.c.card.in_([r.id for r in rows] or [0]))):
        scores.setdefault(s.card,{})[s.criterion] = s
    who = teams.names(db,[r.reviewer for r in rows])
    result = []
    for r in rows:
        mine = scores.get(r.id,{})
        lines = [dict(p,score=mine[p["id"]].score if p["id"] in mine else None,evidence=mine[p["id"]].evidence if p["id"] in mine else "") for p in parts[r.rubric]]
        done = all(x["score"] for x in lines)
        result.append(dict(id=r.id,application=r.application,interview=r.interview,stage=r.stage,rubric=r.rubric,reviewer=dict(id=r.reviewer,name=who.get(r.reviewer)),status=r.status,recommendation=r.recommendation,confidence=r.confidence,
            strengths=r.strengths,clarify=r.clarify,improve=r.improve,revision=r.revision,due=r.due,submitted=r.submitted,criteria=lines,result=round(sum(x["weight"]*x["score"] for x in lines)/100,2) if done else None))
    return result


def own(db, c, cid):
    row = db.execute(select(K).join(m.Application.__table__,m.Application.id==K.c.application).join(m.Job.__table__,m.Job.id==m.Application.job_id).where(K.c.id==cid,K.c.reviewer==c.user.id,m.Job.company_id==c.company.id).with_for_update(of=K)).first()
    if not row:
        raise HTTPException(404,"Scorecard not found")
    return row


def save(db, c, cid, data, submit):
    row = own(db,c,cid)
    if row.status=="submitted":
        raise HTTPException(409,"Submitted feedback cannot be changed.")
    if data["revision"]!=row.revision:
        raise HTTPException(409,"This scorecard changed in another window. Reload it first.")
    app = db.get(m.Application,row.application)
    if app.status in (m.ApplicationStatusEnum.withdrawn,m.ApplicationStatusEnum.rejected):
        raise HTTPException(409,"This application is closed.")
    known = {x["id"] for x in criteria(db,[row.rubric])[row.rubric]}
    scores = {s["criterion"]:s for s in data["scores"]}
    if set(scores)-known:
        raise HTTPException(422,"This criterion is not part of the rubric.")
    if submit:
        if set(scores)!=known:
            raise HTTPException(422,"Score every criterion before submitting.")
        if any(not s["evidence"].strip() for s in scores.values()):
            raise HTTPException(422,"Add a short evidence note to every score, such as what the candidate said or did.")
        if not data["recommendation"] or not data["confidence"]:
            raise HTTPException(422,"Choose a recommendation and how confident you are.")
        if row.interview:
            meeting = db.get(m.Interview,row.interview)
            if meeting.status==m.InterviewStatusEnum.cancelled or meeting.status==m.InterviewStatusEnum.scheduled and meeting.scheduled_at and meeting.scheduled_at>m.utc_now_naive():
                raise HTTPException(409,"Submit feedback after the interview has taken place.")
    db.execute(delete(P).where(P.c.card==cid))
    if scores:
        db.execute(insert(P),[dict(card=cid,**s) for s in scores.values()])
    db.execute(update(K).where(K.c.id==cid).values(**{k:data[k] for k in ("recommendation","confidence","strengths","clarify","improve")},revision=K.c.revision+1,status="submitted" if submit else "draft",submitted=now() if submit else None))
    if submit:
        teams.log(db,c,"feedback submitted","application",row.application,scorecard=cid)
        left = db.scalar(select(func.count()).select_from(K).where(K.c.application==row.application,K.c.interview==row.interview if row.interview else K.c.stage==row.stage,K.c.status=="draft"))
        if not left:
            events.notify(db,f"scorecards-complete:{cid}",teams.people(db,c.company.id,"decide"),"Feedback is complete",f"All scorecards for a candidate for {app.job.title} are submitted.",f"/company/pipeline?application={app.id}",company=c.company.id)


def mine(db, c):
    rows = db.execute(select(K).join(m.Application.__table__,m.Application.id==K.c.application).join(m.Job.__table__,m.Job.id==m.Application.job_id).where(K.c.reviewer==c.user.id,m.Job.company_id==c.company.id).order_by(K.c.status,K.c.due.asc().nulls_last(),K.c.id.desc()).limit(100)).all()
    apps = {a.id:a for a in db.query(m.Application).filter(m.Application.id.in_([r.application for r in rows] or [0]))}
    return [dict(x,candidate=apps[x["application"]].user.name,job=apps[x["application"]].job.title) for x in out(db,rows)]


def gathered(db, c, application):
    """All feedback on an application, for people who may read it and do not owe their own."""
    rows = db.execute(select(K).where(K.c.application==application).order_by(K.c.id)).all()
    waiting = [r for r in rows if r.reviewer==c.user.id and r.status=="draft"]
    who = teams.names(db,[r.reviewer for r in rows])
    missing = [dict(reviewer=who.get(r.reviewer),due=r.due) for r in rows if r.status=="draft"]
    if waiting:
        return dict(hidden=True,message="Submit your own scorecard first. Until then the other feedback stays hidden, so that every view is independent.",cards=[],missing=missing,summary=None)
    cards = out(db,[r for r in rows if r.status=="submitted"])
    return dict(hidden=False,message=None,cards=cards,missing=missing,summary=summary(cards))


def summary(cards):
    """Agreement and spread per rubric version, because different rubrics cannot be averaged."""
    groups = {}
    for x in cards:
        groups.setdefault(x["rubric"],[]).append(x)
    result = []
    for rid,some in groups.items():
        lines = []
        for n,p in enumerate(some[0]["criteria"]):
            got = [x["criteria"][n]["score"] for x in some]
            lines.append(dict(name=p["name"],weight=p["weight"],mean=round(mean(got),2),lowest=min(got),highest=max(got),disagree=max(got)-min(got)>=2))
        values = [x["result"] for x in some]
        pairs = [abs(a["criteria"][n]["score"]-b["criteria"][n]["score"]) for a,b in combinations(some,2) for n in range(len(lines))]
        sides = {("yes" if x["recommendation"] in ("strong_yes","yes") else "no" if x["recommendation"] in ("no","strong_no") else None) for x in some}-{None}
        result.append(dict(rubric=rid,reviewers=len(some),mean=round(mean(values),2),dispersion=round(pstdev(values),2) if len(some)>1 else None,agreement=round(1-mean(pairs)/4,2) if pairs else None,criteria=lines,
            recommendations={k:sum(x["recommendation"]==k for x in some) for k in RECOMMEND},disagreement=len(sides)>1 or any(x["disagree"] for x in lines)))
    return result

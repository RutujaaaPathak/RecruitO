"""Hiring numbers from recorded events. A figure without enough data says so instead of showing zero."""
from collections import defaultdict
import csv
from datetime import datetime, timedelta, timezone
import io
from statistics import median, quantiles

from sqlalchemy import and_, func, select

from app import models as m
from app.models import offer_tables, talent_tables, workflow_tables as W
from app.services.hiring import teams
from app.services.roadmap import now

LEAST = 5           # Fewer cases than this give a count, but no rate, median or bottleneck.
P, J, Q = m.Application.__table__, m.Job.__table__, m.Interview.__table__
I, S, X, K, D, A = (W[k] for k in ("instances","stages","moves","cards","details","tests"))
O, E, G, N = offer_tables["offers"], offer_tables["events"], offer_tables["joining"], talent_tables["invitations"]


def aware(t):
    return t.replace(tzinfo=timezone.utc) if t and t.tzinfo is None else t


def rate(part, whole):
    return dict(count=part,of=whole,percent=round(100*part/whole) if whole>=LEAST else None,note=None if whole>=LEAST else "Not enough data" if whole else "No cases yet")


def spread(days):
    """Median and 75th percentile of durations in days."""
    n = len(days)
    if n<LEAST:
        return dict(n=n,median=None,p75=None,note="Not enough data" if n else "No cases yet")
    return dict(n=n,median=round(median(days),1),p75=round(quantiles(days,n=4,method="inclusive")[2],1),note=None)


def gap(a, b):
    return max(0.,(aware(b)-aware(a)).total_seconds()/86400)


def report(db, c, job=None, since=None, until=None, stage=None):
    """Everything for applications that arrived in the period, so every step has the same starting group."""
    until = until or now()
    since = since or until-timedelta(days=180)
    naive = lambda t: aware(t).astimezone(timezone.utc).replace(tzinfo=None)
    where = [J.c.company_id==c.company.id,P.c.created_at>=naive(since),P.c.created_at<=naive(until),*([J.c.id==job] if job else [])]
    if stage:
        where.append(select(X.c.id).join(I,I.c.id==X.c.instance).join(S,S.c.id==X.c.to_stage).where(I.c.application==P.c.id,S.c.name==stage).exists())
    apps = {r.id:r for r in db.execute(select(P.c.id,P.c.job_id,P.c.status,P.c.created_at,J.c.title).join(J,J.c.id==P.c.job_id).where(*where))}
    ids = select(P.c.id).join(J,J.c.id==P.c.job_id).where(*where)
    moves = db.execute(select(X.c.instance,X.c.action,X.c.from_stage,X.c.to_stage,X.c.actor,X.c.created,I.c.application,S.c.name,S.c.position,S.c.kind).join(I,I.c.id==X.c.instance).join(S,S.c.id==X.c.to_stage).where(I.c.application.in_(ids)).order_by(X.c.instance,X.c.id)).all()
    stay, waiting, reached, first, short, seen = defaultdict(list),defaultdict(list),defaultdict(set),{},{},{}
    order, state = {},{r.application:r for r in db.execute(select(I.c.application,I.c.id,I.c.state,I.c.entered,S.c.name,S.c.position).join(S,S.c.id==I.c.stage).where(I.c.application.in_(ids)))}
    open_, stopped = {},{}
    for x in moves:
        order[x.name] = min(order.get(x.name,99),x.position)
        if x.action!="start" and x.application not in first:
            first[x.application] = gap(apps[x.application].created_at,x.created)
        if x.action in ("hold",) and x.instance in open_:
            stopped[x.instance] = x.created
        if x.action=="resume" and x.instance in stopped:         # Time on hold is not time in the stage.
            name,since_ = open_[x.instance]
            open_[x.instance] = (name,since_+(x.created-stopped.pop(x.instance)))
        moved = x.from_stage!=x.to_stage or x.action=="start"
        ended = x.action in ("reject","withdraw","complete","select")
        if (moved or ended) and x.instance in open_ and x.action!="start":
            name,since_ = open_.pop(x.instance)
            stay[name].append(gap(since_,stopped.pop(x.instance,x.created)))
        if moved and not (ended and x.action!="select") or x.action=="reopen":
            open_[x.instance] = (x.name,x.created)
        if x.action!="return":
            reached[x.name].add(x.application)
        if x.position>1 and x.application not in short and x.action in ("advance","skip"):
            short[x.application] = gap(apps[x.application].created_at,x.created)
    for r in state.values():
        if r.state in ("active","selected"):
            waiting[r.name].append(gap(r.entered,now()))
    interviews = db.execute(select(Q.c.application_id,Q.c.status,Q.c.created_at,D.c.attendance).outerjoin(D,D.c.interview==Q.c.id).where(Q.c.application_id.in_(ids)).order_by(Q.c.id)).all()
    meeting = {}
    for r in interviews:
        meeting.setdefault(r.application_id,gap(apps[r.application_id].created_at,r.created_at))
    offers = db.execute(select(O).where(O.c.application.in_(ids),O.c.issued.is_not(None))).all()
    sent = dict(db.execute(select(E.c.offer,func.min(E.c.created)).where(E.c.action=="issued",E.c.offer.in_([o.id for o in offers] or [0])).group_by(E.c.offer)).all())
    hired = dict(db.execute(select(E.c.offer,func.min(E.c.created)).where(E.c.action=="accepted",E.c.offer.in_([o.id for o in offers] or [0])).group_by(E.c.offer)).all())
    joined = db.execute(select(G.c.status,func.count()).where(G.c.application.in_(ids)).group_by(G.c.status)).all()
    tests = db.execute(select(m.AssessmentAssignment.status,A.c.status.label("stage")).join(A,A.c.assignment==m.AssessmentAssignment.id).join(I,I.c.id==A.c.instance).where(I.c.application.in_(ids))).all()
    invited = db.execute(select(N.c.status,N.c.application).where(N.c.company==c.company.id,N.c.created>=since,N.c.created<=until,*([N.c.job==job] if job else []))).all()
    came = {r.application for r in invited if r.application}|set(db.scalars(select(N.c.application).where(N.c.application.in_(ids))))
    accepted = {o.application for o in offers if o.status=="accepted"}
    names = sorted(order,key=lambda n:(order[n],n))
    total = len(apps)
    by_stage = []
    for n in names:
        done = spread(stay[n])
        by_stage.append(dict(name=n,reached=len(reached[n]),now=len(waiting[n]),time=done,share=rate(len(reached[n]),total),waiting=dict(n=len(waiting[n]),longest=round(max(waiting[n]),1) if waiting[n] else None)))
    load = db.execute(select(K.c.reviewer,func.count().label("all"),func.count().filter(K.c.status=="draft").label("open"),func.count().filter(and_(K.c.status=="draft",K.c.due<now())).label("late")).where(K.c.application.in_(ids)).group_by(K.c.reviewer)).all()
    who = teams.names(db,[r.reviewer for r in load])
    jobs = defaultdict(int)
    for a in apps.values():
        jobs[a.title] += 1
    scheduled = [r for r in interviews if r.status!=m.InterviewStatusEnum.cancelled or r.attendance]
    held = [r for r in interviews if r.status==m.InterviewStatusEnum.completed]
    finished = [r for r in interviews if r.status==m.InterviewStatusEnum.completed or r.attendance]
    answered = [r for r in invited if r.status in ("accepted","declined")]
    started = {a:r for a,r in state.items()}
    source = lambda some: dict(applications=len(some),shortlisted=rate(sum(a in short for a in some),len(some)),accepted_offer=rate(sum(a in accepted for a in some),len(some)))
    result = dict(period=dict(since=since,until=until),applications=total,in_workflow=len(started),jobs=[dict(title=k,applications=v) for k,v in sorted(jobs.items(),key=lambda x:(-x[1],x[0]))],
        funnel=[dict(name="Applied",count=total)]+[dict(name=n,count=len(reached[n])) for n in names]+([dict(name="Offer accepted",count=len(accepted))] if offers else []),stages=by_stage,
        times=dict(first_response=spread(list(first.values())),shortlist=spread(list(short.values())),interview=spread(list(meeting.values())),offer=spread([gap(apps[o.application].created_at,sent[o.id]) for o in offers if o.id in sent]),hire=spread([gap(apps[o.application].created_at,hired[o.id]) for o in offers if o.id in hired and o.status=="accepted"])),
        rates=dict(assessment_completion=rate(sum(t.stage!="assigned" and t.stage!="missed" for t in tests),sum(t.stage!="assigned" for t in tests)),interview_attendance=rate(len(held),len(finished)),
            offer_acceptance=rate(len(accepted),sum(o.status in ("accepted","declined","expired") for o in offers)),offer_to_join=rate(sum(n for s_,n in joined if s_=="joined"),sum(n for s_,n in joined if s_ in ("joined","withdrawn"))),invitation_response=rate(len(answered),len(invited)),invitation_to_application=rate(sum(r.application is not None for r in invited),len(invited))),
        feedback=dict(pending=sum(r.open for r in load),overdue=sum(r.late for r in load)),workload=[dict(name=who.get(r.reviewer),scorecards=r.all,open=r.open,overdue=r.late) for r in sorted(load,key=lambda r:-r.all)],
        sources=dict(invited=source(came&set(apps)),direct=source(set(apps)-came)),interviews=len(scheduled),least=LEAST)
    result["bottlenecks"] = bottlenecks(by_stage,stay,waiting,result["feedback"])
    return result


def bottlenecks(stages, stay, waiting, feedback):
    """Stages that take long compared with this company's other stages, and people who wait beyond the usual time."""
    out = []
    known = [s["time"]["median"] for s in stages if s["time"]["median"] is not None]
    typical = median(known) if len(known)>=3 else None
    for s in stages:
        t = s["time"]
        if typical and t["median"]>=2*typical and t["median"]>=1:
            out.append(dict(stage=s["name"],kind="slow",text=f"Half of the applications needed {t['median']:g} days or more in “{s['name']}”. The middle of all stages is {typical:g} days."))
        if t["p75"] is not None:
            late = [d for d in waiting[s["name"]] if d>max(1,t["p75"])]
            if len(late)>=2:
                out.append(dict(stage=s["name"],kind="waiting",text=f"{len(late)} applications wait longer in “{s['name']}” than three out of four did before ({t['p75']:g} days)."))
    if feedback["overdue"]:
        out.append(dict(stage=None,kind="feedback",text=f"{feedback['overdue']} scorecard{'s are' if feedback['overdue']!=1 else ' is'} overdue."))
    return out


def safe(value):
    """A spreadsheet must not run text as a formula."""
    text = "" if value is None else str(value)
    return "'"+text if text[:1] in "=+-@\t\r" and not text.lstrip("-").replace(".","",1).isdigit() else text


def export(data):
    out = io.StringIO(newline="")
    w = csv.writer(out)
    row = lambda *v: w.writerow([safe(x) for x in v])
    row("Section","Name","Count","Out of","Percent","Median days","75th percentile days","Note")
    row("Period",f"{data['period']['since']:%Y-%m-%d} to {data['period']['until']:%Y-%m-%d}",data["applications"])
    for f in data["funnel"]:
        row("Funnel",f["name"],f["count"])
    for s in data["stages"]:
        row("Time in stage",s["name"],s["time"]["n"],"","",s["time"]["median"],s["time"]["p75"],s["time"]["note"])
    for k,t in data["times"].items():
        row("Time to",k.replace("_"," "),t["n"],"","",t["median"],t["p75"],t["note"])
    for k,r in data["rates"].items():
        row("Rate",k.replace("_"," "),r["count"],r["of"],r["percent"],"","",r["note"])
    return "\ufeff"+out.getvalue()

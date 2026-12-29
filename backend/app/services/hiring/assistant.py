"""A recruiter assistant that reads and drafts. It cannot invite, move, reject, book, offer or decide.

A question is mapped to a few of the tools below by fixed rules. If the recruiter allows it for one question, a
configured language model may choose the tools instead: it receives the question without candidate names and the
tool list, never candidate data, and its choice is validated like any other input. Answers are always composed
here from tool results, with sources, so there is nothing for text inside a resume to instruct.
"""
from datetime import datetime, timedelta
import json
import logging
import re
from time import perf_counter

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, insert, select, text as sql, update
from sqlalchemy.exc import OperationalError

from app import models as m
from app.models import offer_tables as T, workflow_tables as W
from app.services import llm_client, resume_terms as terms, scheduling as s
from app.services.hiring import analytics, invitations, planner, pools, rounds, talent, talent_search as search, teams, tracking, workflow
from app.services.job_score import join
from app.services.roadmap import now

C, L, K = T["chats"], T["lines"], T["calls"]
MOST, TIMEOUT, TRIES = 3, 8000, 2       # Tools per question, milliseconds per tool, attempts after a database hiccup.
log = logging.getLogger("recruito.hiring")


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchArgs(Args):
    query: str = Field(default="",max_length=400)
    job: int | None = None


class JobArgs(Args):
    job: int


class MaybeJob(Args):
    job: int | None = None


class ApplicationArgs(Args):
    application: int


class ScheduleArgs(Args):
    days: int = Field(default=14,ge=1,le=60)


class EvidenceArgs(Args):
    candidate: int
    question: str = Field(max_length=400)
    job: int | None = None


class DraftArgs(Args):
    candidate: int
    job: int


class MetricArgs(Args):
    job: int | None = None
    days: int = Field(default=180,ge=1,le=730)


class Out:
    """Lines and sources of one tool."""
    def __init__(self):
        self.lines, self.sources, self.draft = [],[],None

    def cite(self, label, text="", link=None, at=None):
        self.sources.append(dict(label=label,text=text,link=link,at=at.isoformat() if hasattr(at,"isoformat") else at))
        return f"[{{{len(self.sources)-1}}}]"

    def say(self, text):
        self.lines.append(text)


def candidates(db, c, a):
    out, job = Out(),pools.own_job(db,c,a.job)
    if job:
        f,rows,words,meaning = search.for_job(db,job)
        got = search.search(db,c,f,rows,words,meaning,size=5)
    else:
        f,notes = search.parse(a.query)
        for n in notes:
            if n["kind"]=="rejected":
                out.say(n["text"])
        if not search.describe(search.tidy(f)):
            out.say("Name a role or some skills, for example “Python developer with FastAPI”.")
            return out
        got = search.search(db,c,f,size=5)
    out.say(f"{got['total']} candidate{'s share' if got['total']!=1 else ' shares'} a profile with your company that fits "+(f"{job.title}." if job else "this search ("+", ".join(r["text"] for r in got["reading"])+")."))
    for x in got["candidates"]:
        out.say(f"• {x['name']}: {' '.join(x['reasons']) or 'No checked requirement yet.'} {out.cite('Discoverable profile of '+x['name'],x['headline'],'/company/talent?candidate='+str(x['id']),x['updated'])}")
    out.say("The order is a review aid and no hiring probability.")
    return out


def application(db, c, a):
    out, d = Out(),tracking.detail(db,c,a.application)
    w, link = d["workflow"],f"/company/pipeline?application={a.application}"
    here = next((x["name"] for x in w["stages"] if x["id"]==w["stage"]),None) if w else None
    out.say(f"{d['candidate']['name']} applied for {d['job']['title']} on {d['applied']:%d %b %Y}. "+(f"The application is {w['state'].replace('_',' ')} in “{here}”." if w else f"Its status is {d['status']}, and it is not in a workflow.")+" "+out.cite("Application",d["job"]["title"],link))
    if w and w["blockers"]:
        out.say("Still open in this stage: "+"; ".join(w["blockers"])+".")
    for x in d["interviews"][-3:]:
        out.say(f"• Interview round {x['round']}: {x['status']}"+(f", {when(x['at'])}" if x["at"] else "")+".")
    return out


def requirements(db, c, a):
    out, job = Out(),pools.own_job(db,c,a.job)
    f,rows,_,_ = search.for_job(db,job)
    for level,label in (("mandatory","Required"),("preferred","Preferred")):
        got = [r["text"] for r in rows if r["importance"]==level]
        if got:
            out.say(f"{label} for {job.title}: {'; '.join(got)}. {out.cite('Job posting: '+job.title,'; '.join(got),f'/company/job-postings/{job.id}')}")
    if not out.lines:
        out.say(f"The listing for {job.title} states no requirements that could be read.")
    return out


def pipeline(db, c, a):
    out, d = Out(),tracking.board(db,c,a.job,size=1)
    job = db.get(m.Job,a.job)
    if not d["versions"]:
        out.say(f"{job.title} has no hiring workflow yet. Choose one under Recruitment Pipelines.")
        return out
    ref = out.cite("Pipeline of "+job.title,"",f"/company/pipeline?job={job.id}")
    for v in d["versions"]:
        for x in v["stages"]:
            n = x["counts"].get("active",0)+x["counts"].get("selected",0)
            if n or x["counts"].get("on_hold"):
                out.say(f"• {x['name']}: {n} active"+(f", {x['counts']['on_hold']} on hold" if x["counts"].get("on_hold") else "")+".")
    late = tracking.board(db,c,a.job,late=True,size=5)
    out.lines.insert(0,f"{job.title} has {d['total']} application{'s'*(d['total']!=1)} in its workflow. {late['total']} {'are' if late['total']!=1 else 'is'} past the stage's target date. {ref}")
    return out


def assessments(db, c, a):
    out, job, t = Out(),pools.own_job(db,c,a.job),W["tests"]
    rows = db.execute(select(t.c.status,func.count(),func.avg(t.c.percentage)).join(W["instances"],W["instances"].c.id==t.c.instance).join(m.Application.__table__,m.Application.id==W["instances"].c.application).where(m.Application.job_id==job.id).group_by(t.c.status)).all()
    if not rows:
        out.say(f"No assessment is assigned in the workflow of {job.title}.")
        return out
    ref = out.cite("Assessments of "+job.title,"",f"/company/pipeline?job={job.id}")
    out.say(f"Assessments for {job.title}: "+", ".join(f"{n} {st.replace('_',' ')}" for st,n,_ in rows)+f". {ref}")
    return out


def when(iso):
    return f"{datetime.fromisoformat(iso.replace('Z','+00:00')):%d %b %Y, %H:%M} UTC"


def schedule(db, c, a):
    out, start = Out(),m.utc_now_naive()
    rows = db.query(m.Interview).join(m.Job,m.Job.id==m.Interview.job_id).filter(m.Job.company_id==c.company.id,m.Interview.status=="scheduled",m.Interview.scheduled_at>=start,m.Interview.scheduled_at<=start+timedelta(days=a.days)).order_by(m.Interview.scheduled_at).limit(10).all()
    out.say(f"{len(rows) if len(rows)<10 else 'The next 10'} interview{'s' if len(rows)!=1 else ''} in the next {a.days} days."+(" "+out.cite("Interviews","","/company/interview") if rows else ""))
    for x in rounds.views(db,rows):
        out.say(f"• {when(x['at'])}: {x['candidate']['name']} for {x['job']['title']}, round {x['round']} ({x['response'].replace('_',' ')}).")
    return out


def feedback(db, c, a):
    pools.own_job(db,c,a.job)
    out, card, U = Out(),W["cards"],m.User
    q = select(card.c.due,U.name,m.Job.title,m.Application.id).join(U,U.id==card.c.reviewer).join(m.Application.__table__,m.Application.id==card.c.application).join(m.Job.__table__,m.Job.id==m.Application.job_id).where(m.Job.company_id==c.company.id,card.c.status=="draft",*([m.Job.id==a.job] if a.job else [])).order_by(card.c.due.asc().nulls_last()).limit(10)
    rows = db.execute(q).all()
    if not rows:
        out.say("No scorecard is waiting.")
    for r in rows:
        out.say(f"• {r.name} owes a scorecard for {r.title}"+(f", due {r.due:%d %b %Y}" if r.due else "")+f". {out.cite('Application',r.title,f'/company/pipeline?application={r.id}')}")
    return out


def evidence(db, c, a):
    out, job = Out(),pools.own_job(db,c,a.job)
    row = talent.one(db,c.company.id,a.candidate)
    got = search.answer(db,c,a.candidate,a.question,job)
    text = got["answer"]
    for x in got["sources"]:
        text = text.replace(f"[{x['number']}]",out.cite(x["source"]+": "+x["label"],x["text"],f"/company/talent?candidate={a.candidate}",x["observed"] or got["as_of"]))
    out.say(f"About {talent.title(row)}, from what they share with your company:\n{text}")
    return out


def metrics(db, c, a):
    pools.own_job(db,c,a.job)
    out = Out()
    d = analytics.report(db,c,a.job,since=now()-timedelta(days=a.days))
    ref = out.cite("Hiring analytics",f"Last {a.days} days","/company/analytics")
    out.say(f"In the last {a.days} days: {d['applications']} application{'s'*(d['applications']!=1)}, {d['interviews']} interview{'s'*(d['interviews']!=1)}. {ref}")
    for k,label in (("first_response","first response"),("hire","accepted offer")):
        t = d["times"][k]
        out.say(f"• Time to {label}: "+(f"{t['median']:g} days in the middle, from {t['n']} cases." if t["median"] is not None else f"{t['note'].lower()} ({t['n']})."))
    for b in d["bottlenecks"][:3]:
        out.say("• "+b["text"])
    return out


def waiting(db, c, a):
    """Open applications by vacancy and stage, the oldest first."""
    pools.own_job(db,c,a.job)
    out, A, I, S = Out(),m.Application.__table__,W["instances"],W["stages"]
    q = (select(m.Job.id,m.Job.title,S.c.name,I.c.state,func.count().label("n"),func.min(func.coalesce(I.c.entered,A.c.created_at)).label("since"))
        .select_from(A.join(m.Job.__table__,m.Job.id==A.c.job_id).outerjoin(I,I.c.application==A.c.id).outerjoin(S,S.c.id==I.c.stage))
        .where(m.Job.company_id==c.company.id,A.c.status.notin_(["accepted","rejected","withdrawn"]),*([m.Job.id==a.job] if a.job else []))
        .where((I.c.id.is_(None))|I.c.state.in_(["active","on_hold","selected"]))
        .group_by(m.Job.id,m.Job.title,S.c.name,I.c.state).order_by(func.min(func.coalesce(I.c.entered,A.c.created_at))))
    rows = db.execute(q).all()
    if not rows:
        out.say("No open application is waiting.")
        return out
    total = sum(r.n for r in rows)
    out.say(f"{total} open application{'s'*(total!=1)}, the longest wait first.")
    for r in rows[:10]:
        out.say(f"• {r.title}: {r.n} "+(f"in “{r.name}”"+(" on hold" if r.state=="on_hold" else "") if r.name else "not in a hiring workflow yet")+f", since {r.since:%d %b %Y}. {out.cite('Applications for '+r.title,'',f'/company/pipeline?job={r.id}' if r.name else '/company/applicants')}")
    return out


def invitation(db, c, a):
    out, job = Out(),pools.own_job(db,c,a.job)
    out.draft = dict(kind="invitation",candidate=a.candidate,job=a.job,text=invitations.draft(db,c,a.candidate,job))
    out.say(f"Here is a draft invitation for {job.title}. Nothing was sent. Edit it and send it yourself. {out.cite('Job posting: '+job.title,'',f'/company/talent?candidate={a.candidate}&job={a.job}')}")
    return out


def slots(db, c, a):
    out, app = Out(),rounds.application(db,c,a.application)
    I, S = W["instances"],W["stages"]
    stage = db.execute(select(S).join(I,I.c.stage==S.c.id).where(I.c.application==app.id)).first()
    chosen = list(db.scalars(select(W["reviewers"].c.user_id).where(W["reviewers"].c.stage==stage.id))) if stage else []
    people = list(rounds.calendars(db,c,chosen or list(teams.people(db,c.company.id,"evaluate"))))[:6]
    if not people:
        out.say("Nobody in your team has saved interview hours yet, so no time can be suggested.")
        return out
    frame = planner.frame(db,c,dict(after=now()+timedelta(hours=24),before=now()+timedelta(days=14)))
    fits,_,first = planner.fitting(db,c,*frame,rounds.calendars(db,c,people),[app.user_id],[],set())
    own, team = fits(("candidate",app.user_id),45,0),[fits(("interviewer",u),45,0) for u in people]
    times, last = [],-99
    for t in sorted(own):
        if t-last>=12 and any(t in x for x in team):
            times.append(t)
            last = t
        if len(times)==5:
            break
    if not times:
        out.say("There is no common free time in the next 14 days. Ask the candidate or the interviewers for more hours.")
    else:
        out.say(f"Free 45-minute times for {app.user.name} with at least one interviewer. Nothing is booked. {out.cite('Interview calendars','',f'/company/pipeline?application={app.id}')}")
        for t in times:
            out.say("• "+when(s.iso(frame[0]+t*15*s.MIN)))
    return out


TOOLS = dict(search_authorized_candidates=("discover",SearchArgs,candidates),retrieve_application=("applications",ApplicationArgs,application),retrieve_job_requirements=("view",JobArgs,requirements),retrieve_pipeline_state=("view",JobArgs,pipeline),
    retrieve_assessment_summary=("assessments",JobArgs,assessments),retrieve_interview_schedule=("interviews",ScheduleArgs,schedule),retrieve_pending_feedback=("applications",MaybeJob,feedback),retrieve_authorized_skill_evidence=("discover",EvidenceArgs,evidence),
    calculate_recruitment_metrics=("analytics",MetricArgs,metrics),retrieve_waiting_applications=("applications",MaybeJob,waiting),draft_invitation=("invite",DraftArgs,invitation),suggest_interview_slots=("interviews",ApplicationArgs,slots))
ACTS = re.compile(r"\b(?:send|reject|decline|hire|select|advance|move|promote|book|schedule|cancel|issue|approve|withdraw|publish|delete|remove)\b.{0,60}\b(?:him|her|them|candidates?|applicants?|applications?|interviews?|offers?|invitations?|invites?|everyone|all|it|to)\b",re.I)
READS = re.compile(r"\b(?:who|what|which|when|how|show|list|find|draft|suggest|summar\w+|status|pending|scheduled)\b",re.I)


def places(db, c, question, given):
    """Jobs, applicants and shared candidates the question names, within this company only."""
    low = " "+re.sub(r"[^\w+#.]+"," ",question.lower())+" "
    has = lambda name: " "+re.sub(r"[^\w+#.]+"," ",name.lower()).strip()+" " in low
    out = dict(given)
    if not out.get("job"):
        out["job"] = next((r.id for r in db.execute(select(m.Job.id,m.Job.title).where(m.Job.company_id==c.company.id).order_by(func.length(m.Job.title).desc(),m.Job.id.desc())) if has(r.title)),None)
    if not out.get("application") and "applications" in c.can:
        rows = db.execute(select(m.Application.id,m.Application.job_id,m.User.name).join(m.User,m.User.id==m.Application.user_id).join(m.Job,m.Job.id==m.Application.job_id).where(m.Job.company_id==c.company.id,func.strpos(func.lower(question),func.lower(m.User.name))>0).order_by(m.Application.id.desc()).limit(20)).all()
        out["application"] = next((r.id for r in rows if has(r.name) and (not out["job"] or r.job_id==out["job"])),None)
    if not out.get("candidate") and "discover" in c.can:
        rows = db.execute(talent.source(c.company.id,m.User.id,m.User.name).where(talent.P.c.show_name.is_(True),func.strpos(func.lower(question),func.lower(m.User.name))>0).limit(20)).all()
        out["candidate"] = next((r.id for r in rows if has(r.name)),None)
    # A first name is enough when it can only mean one person.
    first = func.lower(func.split_part(m.User.name," ",1))
    if not out.get("application") and "applications" in c.can:
        rows = db.execute(select(m.Application.id,m.Application.job_id,m.User.id.label("person"),m.User.name).join(m.User,m.User.id==m.Application.user_id).join(m.Job,m.Job.id==m.Application.job_id).where(m.Job.company_id==c.company.id,func.length(first)>2,func.strpos(func.lower(question),first)>0).order_by(m.Application.id.desc()).limit(50)).all()
        rows = [r for r in rows if has(r.name.split()[0])]
        if len({r.person for r in rows})==1:
            out["application"] = next((r.id for r in rows if not out["job"] or r.job_id==out["job"]),None)
    if not out.get("candidate") and "discover" in c.can:
        rows = db.execute(talent.source(c.company.id,m.User.id,m.User.name).where(talent.P.c.show_name.is_(True),func.length(first)>2,func.strpos(func.lower(question),first)>0).limit(20)).all()
        rows = {r.id for r in rows if has(r.name.split()[0])}
        out["candidate"] = rows.pop() if len(rows)==1 else None
    return out


def rules(question, at):
    """[(tool, arguments)] from fixed patterns, most specific first."""
    q, job, person, app = question.lower(),at.get("job"),at.get("candidate"),at.get("application")
    has = lambda p: re.search(p,q) is not None
    out = []
    if has(r"\b(?:draft|write|compose)\b") and has(r"invit"):
        return [("draft_invitation",dict(candidate=person,job=job))] if person and job else []
    if has(r"\b(?:slots?|free times?|suggest .*times?|find .*time)\b") and app:
        return [("suggest_interview_slots",dict(application=app))]
    if has(r"\b(?:feedback|scorecards?|evaluations?)\b") and has(r"pending|missing|open|owe|late|overdue|waiting|outstanding"):
        out.append(("retrieve_pending_feedback",dict(job=job)))
    if has(r"\binterviews?\b") and has(r"schedul|upcoming|next|today|tomorrow|week|when|calendar"):
        out.append(("retrieve_interview_schedule",dict(days=1 if "today" in q else 2 if "tomorrow" in q else 7 if "week" in q else 14)))
    if has(r"\b(?:metrics?|analytics|conversion|bottlenecks?|time to hire|how long|average|acceptance rate|funnel|response time)\b"):
        out.append(("calculate_recruitment_metrics",dict(job=job)))
    period = 1 if "today" in q else 7 if "week" in q else 30 if "month" in q else 365 if "year" in q else None
    if has(r"\b(?:how many|number of|total)\b") and has(r"\b(?:appl\w+|candidates?|interviews?|people)\b") and (period or not job) and not out:
        out.append(("calculate_recruitment_metrics",dict(job=job,**({"days":period} if period else {}))))
    if has(r"\b(?:applications?|applicants?|candidates?)\b") and has(r"\b(?:waiting|pending|unreviewed|to review|need(?:s|ing)? (?:my |a )?(?:review|attention)|open)\b") and not person and not out:
        out.append(("retrieve_waiting_applications",dict(job=job)))
    if job and has(r"\b(?:assessments?|tests?|mcqs?|coding)\b") and has(r"result|status|summary|complet|how many|submitted"):
        out.append(("retrieve_assessment_summary",dict(job=job)))
    if job and has(r"\b(?:pipeline|stages?|progress|how many|where are|stuck|delayed|late)\b"):
        out.append(("retrieve_pipeline_state",dict(job=job)))
    if job and has(r"\b(?:requirements?|require[sd]?|ask(?:s|ed)? for|need(?:s|ed)?)\b") and not person:
        out.append(("retrieve_job_requirements",dict(job=job)))
    if has(r"\b(?:find|search|recommend|show|suggest|looking for|who (?:has|knows|can))\b") and has(r"\b(?:candidates?|people|developers?|engineers?|talent|profiles?|analysts?|interns?|who)\b") and not person and not out:
        out.append(("search_authorized_candidates",dict(query=question,job=job if has(r"\bfor\b") and job else None)))
    if person and not out:
        out.append(("retrieve_authorized_skill_evidence",dict(candidate=person,question=question,job=job)))
    if app and (not out or has(r"\b(?:status|application|stage|where is)\b")):
        out.append(("retrieve_application",dict(application=app)))
    if not out and terms.names(question):
        out.append(("search_authorized_candidates",dict(query=question)))
    if not out and job:
        out.append(("retrieve_pipeline_state",dict(job=job)))
    return out[:MOST]


def outside(db, question, at):
    """Let the configured model choose tools. It sees no names, no candidate data and no results."""
    low = question.lower()
    clean = question
    for name in db.scalars(select(m.User.name).where(m.User.role==m.RoleEnum.user,func.length(m.User.name)>2,func.strpos(low,func.lower(func.split_part(m.User.name," ",1)))>0).limit(200)):
        for part in sorted({name,*name.split()},key=len,reverse=True):
            if len(part)>2:
                clean = re.sub(rf"(?<!\w){re.escape(part)}(?!\w)","the candidate",clean,flags=re.I)
    clean = talent.scrub(clean)
    schema = {k:list(v[1].model_fields) for k,v in TOOLS.items()}
    got = llm_client.generate_json("Choose at most three tools for this recruiter question. Answer with JSON {\"tools\":[{\"name\":...,\"arguments\":{...}}]} and nothing else.\n"
        f"Tools and arguments: {json.dumps(schema)}\nIds in context: {json.dumps({k:v for k,v in at.items() if v})}\nQuestion: {json.dumps(clean)}","You select read-only tools. You never answer the question yourself.")
    return [(x["name"],{k:v for k,v in (x.get("arguments") or {}).items() if v is not None}) for x in got["tools"][:MOST] if isinstance(x,dict) and x.get("name") in TOOLS]


def run(db, c, name, args):
    """One tool with its own permission check, time limit and savepoint: (status, result, ms, error)."""
    permission,shape,work = TOOLS[name]
    began = perf_counter()
    spent = lambda: round(1000*(perf_counter()-began))
    if permission not in c.can:
        return "denied",None,spent(),"Your role does not allow this."
    try:
        a = shape(**args)
    except ValidationError:
        return "failed",None,spent(),"The question did not name what this needs."
    for n in range(TRIES):
        try:
            with db.begin_nested():
                db.execute(sql(f"set local statement_timeout = {TIMEOUT}"))
                result = work(db,c,a)
                db.execute(sql("set local statement_timeout = 0"))
                return "done",result,spent(),None
        except HTTPException as exc:
            return "failed",None,spent(),str(exc.detail)
        except OperationalError as exc:
            if getattr(exc.orig,"pgcode",None)=="57014" or n+1==TRIES:
                return "failed",None,spent(),"This took too long. Try a narrower question."
    return "failed",None,spent(),"This is not available now."


HELP = "I can search candidates who share their profile with you, look up a vacancy's requirements, pipeline, assessments, interviews and pending feedback, explain what a candidate shares, calculate hiring figures, and draft an invitation. Name a vacancy, a candidate or some skills."


def ask(db, c, question, chat=None, job=None, candidate=None, application=None, allow_ai=False):
    if chat:
        held(db,c,chat)
    else:
        chat = db.execute(insert(C).values(company=c.company.id,user_id=c.user.id,title=question[:80]).returning(C.c.id)).scalar()
    db.execute(insert(L).values(chat=chat,role="user",body=question,sources=[]))
    clean,bad = search.unfair(question)
    at, method, plan, lines, sources, drafts, done = places(db,c,question,dict(job=job,candidate=candidate,application=application)),"rules",[],[],[],[],[]
    if bad:
        lines.append(f"I do not answer questions about {join([b['kind'] for b in bad])}. Ask about skills, evidence or the hiring process.")
    elif ACTS.search(question) and not READS.search(question):
        lines.append("I cannot do that. Moving, rejecting, inviting, booking and offers are decisions that you take on the page of the application or candidate. I can show you the facts for it.")
    else:
        if allow_ai:
            try:
                plan, method = outside(db,question,at),"language model"
            except (llm_client.LLMError,KeyError,TypeError,ValueError):
                method = "rules, because the AI service was not available"
        plan = plan or rules(question,at)
        if not plan:
            lines.append("Name both the candidate and the vacancy, and I will write a draft invitation. The candidate has to share their profile with your company." if re.search(r"invit",question,re.I) else HELP)
    for name,args in plan:
        status,result,ms,error = run(db,c,name,args)
        done.append(dict(tool=name,arguments=args,status=status,ms=ms,error=error))
        if result is None:
            lines.append(error)
            continue
        base = len(sources)
        lines.append("\n".join(re.sub(r"\[\{(\d+)\}\]",lambda h: f"[{base+int(h[1])+1}]",x) for x in result.lines))
        sources += [dict(x,number=base+n) for n,x in enumerate(result.sources,1)]
        drafts += [result.draft] if result.draft else []
    line = db.execute(insert(L).values(chat=chat,role="assistant",body="\n\n".join(lines),sources=sources,method=method).returning(L.c.id)).scalar()
    if done:
        db.execute(insert(K),[dict(chat=chat,line=line,**x) for x in done])
    db.execute(update(C).where(C.c.id==chat).values(updated=now()))
    return dict(chat=chat,id=line,body="\n\n".join(lines),sources=sources,method=method,tools=done,drafts=drafts)


def held(db, c, chat):
    """Conversations are private to the person who had them, within one company."""
    row = db.execute(select(C).where(C.c.id==chat,C.c.company==c.company.id,C.c.user_id==c.user.id)).first()
    if not row:
        raise HTTPException(404,"Conversation not found")
    return row


def chats(db, c):
    return [dict(id=r.id,title=r.title,updated=r.updated) for r in db.execute(select(C).where(C.c.company==c.company.id,C.c.user_id==c.user.id).order_by(C.c.updated.desc()).limit(50))]


def view(db, c, chat):
    row = held(db,c,chat)
    calls = {}
    for r in db.execute(select(K).where(K.c.chat==chat).order_by(K.c.id)):
        calls.setdefault(r.line,[]).append(dict(tool=r.tool,arguments=r.arguments,status=r.status,ms=r.ms,error=r.error))
    return dict(id=row.id,title=row.title,messages=[dict(id=r.id,role=r.role,body=r.body,sources=r.sources,method=r.method,at=r.created,tools=calls.get(r.id,[])) for r in db.execute(select(L).where(L.c.chat==chat).order_by(L.c.id))])


def forget(db, c, chat):
    held(db,c,chat)
    db.execute(C.delete().where(C.c.id==chat))

"""The project mentor: a persistent, tool-using agent.

    queued -> running -> (observe, choose a tool, run it, save a checkpoint)* -> waiting | done | failed | stopped

Each step is one transaction, so a restart continues after the last saved step. The
policy picks the next tool from the objective and what earlier tools returned. When the
candidate allows AI, a model may choose instead, but only among tools the policy
considers valid at that point. Changes to plans are proposals that need approval.
"""
from datetime import timedelta
import json
import re
import time

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.exc import IntegrityError, OperationalError

from app.concept_catalog_v1 import BY_KEY, SKILLS
from app.database import SessionLocal
from app.models import project_tables as T
from app.services import evidence, practical_evidence, project_index, project_jobs, project_report, projects, revision, roadmap as svc
from app.services.ai.provider import build_company_provider
from app.services.capabilities import CAPABILITIES, LEVELS, label, lines as span_text, phrase
from app.services.github_client import GitHubError

S, L, N, W = T["sessions"], T["steps"], T["proposals"], T["messages"]
STEPS, CALLS, SECONDS, RETRIES = 10, 4, 60, 2
OBJECTIVES = dict(next="Plan my next step",review="Review a milestone",debug="Help me with a problem",ask="Answer a question about my project",
                  gaps="Find my skill gaps",viva="Prepare me for the viva",report="Assess my project")


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)


class Empty(Args):
    pass


class Skills(Args):
    skills: list[str] = Field(min_length=1,max_length=12)


class Query(Args):
    query: str = Field(min_length=2,max_length=1000)


class Capabilities(Args):
    capabilities: list[str] = Field(min_length=1,max_length=12)


class Milestone(Args):
    milestone: int


class Task(Args):
    milestone: int
    skill: str | None = None
    requirement: str | None = Field(default=None,max_length=300)


class Context:
    """What a tool may touch. The project row is re-read with its owner before every tool."""
    def __init__(self, db, uid, pid):
        self.db, self.uid = db, uid
        self.p = projects.owned(db,uid,pid,True)
        self.stages = projects.stages(db,pid)

    def stage(self, mid):
        m = next((m for m in self.stages if m["id"]==mid),None)
        if not m:
            raise HTTPException(404,"Milestone not found")
        return m


# Tools return structured data plus one line for the history.

def retrieve_project_requirements(c, a):
    rows = [dict(id=m["id"],title=m["title"],locked=m["locked"],reported=m["reported"],demonstrated=m["demonstrated"],
                 review=m["review"]["status"] if m["review"] else None) for m in c.stages]
    left = [m for m in rows if not m["demonstrated"]]
    return dict(title=c.p.title,family=c.p.spec["family"],requires=c.p.spec["requires"],milestones=rows,progress=projects.progress(c.stages)), \
        f"Read the plan: {len(rows)-len(left)} of {len(rows)} milestones are demonstrated."


def suggest_next_milestone(c, a):
    open_ = [m for m in c.stages if not m["demonstrated"] and not m["locked"]]
    # Continue started work first, then the earliest unlocked milestone.
    m = next((m for m in open_ if m["status"]=="in_progress"),None) or next((m for m in open_ if not m["reported"]),None) or next(iter(open_),None)
    if not m:
        return dict(milestone=None),"Every milestone is demonstrated."
    checks = m["review"]["requirements"] if m["review"] and m["review"].get("requirements") else None
    missing = [r["text"] for r in checks if r["state"]!="demonstrated"] if checks else [q["text"] for q in m["detail"]["requirements"]]
    return dict(milestone=m["id"],title=m["title"],missing=missing,claimed=m["reported"],capabilities=sorted({x for q in m["detail"]["requirements"] for x in q["code"]})), \
        f"Next milestone: {m['title']}."+(" You marked it complete, but it has no demonstrated evidence." if m["reported"] else "")


def wanted_skills(c, capabilities=()):
    names = [s for x in capabilities for s in CAPABILITIES[x][1]] or c.p.spec["requires"]+c.p.spec["develops"]
    return list(dict.fromkeys(n for n in names if n in SKILLS or n in c.p.spec["requires"]))[:8]


def get_candidate_skills(c, a):
    from app import models as m
    rows = {s["skill"].casefold():s for s in practical_evidence.report(c.db,c.db.get(m.User,c.uid))["skills"]}
    out = [dict(skill=s,classification=rows[s.casefold()]["classification"] if s.casefold() in rows else "Insufficient evidence") for s in a.skills]
    return dict(skills=out),"Checked skill evidence for "+", ".join(a.skills[:4])+"."


def get_knowledge_estimates(c, a):
    items = evidence.summaries(c.db,c.uid,set(a.skills))
    weak = [dict(concept=k,name=v["name"],skill=v["skill"],correct=v["correct"],answers=v["answers"]) for k,v in items.items() if v["status"]=="Weak"]
    known = {v["skill"] for v in items.values() if v["status"]!="Not enough evidence"}
    return dict(weak=weak[:6],unassessed=[s for s in a.skills if s not in known]),f"Read knowledge estimates: {len(weak)} weak concept{'s' if len(weak)!=1 else ''}."


def get_learning_progress(c, a):
    plan = svc.latest(c.db,c.p.goal) if c.p.goal else None
    if not plan:
        return dict(planned=[]),"No roadmap is linked to this project."
    total = {}
    for topic,task in svc.rows(c.db,plan.id):
        t = total.setdefault(topic.skill,[0,0])
        t[0] += task.minutes
        t[1] += task.minutes*(task.status=="completed")
    rows = [dict(skill=s,percent=round(100*d/m)) for s,(m,d) in total.items() if s in a.skills]
    return dict(planned=rows),f"Read roadmap progress for {len(rows)} related topic{'s' if len(rows)!=1 else ''}."


def identify_skill_gaps(c, a):
    known = practical_evidence_state(c,a.skills)
    gaps = [dict(skill=s,reason=r) for s,(ok,r) in known.items() if not ok]
    return dict(gaps=gaps),("Found gaps in "+", ".join(g["skill"] for g in gaps[:4])+"." if gaps else "No gap found in the checked skills.")


def practical_evidence_state(c, skills):
    from app import models as m
    rows = {s["skill"].casefold():s for s in practical_evidence.report(c.db,c.db.get(m.User,c.uid))["skills"]}
    estimates = evidence.summaries(c.db,c.uid,set(skills))
    out = {}
    for s in skills:
        weak = [v for v in estimates.values() if v["skill"]==s and v["status"]=="Weak"]
        label_ = rows.get(s.casefold(),{}).get("classification","Insufficient evidence")
        if weak:
            out[s] = (False,f"weak in {weak[0]['name']} ({weak[0]['correct']} of {weak[0]['answers']} answers correct)")
        elif label_ in ("Demonstrated","Assessment-supported","Partially demonstrated"):
            out[s] = (True,label_.lower())
        else:
            out[s] = (False,f"evidence so far: {label_.lower()}")
    return out


def retrieve_learning_resources(c, a):
    rows = projects.suggestions(c.db,a.skills,3)
    return dict(resources=rows),f"Found {len(rows)} library resource{'s' if len(rows)!=1 else ''}."


def inspect_repository(c, a):
    rows,issues,names = projects.repository_evidence(c.db,c.uid,c.p.id)
    if not names:
        return dict(linked=False,capabilities=[],issues=[]),"No analyzed repository is linked."
    best = {}
    for r in rows:
        if r["level"]>best.get(r["capability"],{"level":0})["level"]:
            best[r["capability"]] = r
    return dict(linked=True,repositories=list(names.values()),capabilities=[dict(name=label(k),level=LEVELS[r["level"]],path=r["path"],start=r["start"],commit=r["commit"][:10])
        for k,r in sorted(best.items(),key=lambda x:-x[1]["level"])[:20]],issues=issues[:8]),f"Inspected {', '.join(names.values())}: {len(best)} capabilities, {len(issues)} points to check."


def retrieve_code_evidence(c, a):
    rows = project_index.search(c.db,c.uid,c.p.id,a.query,5)
    names = {r.id:r.name for r in c.db.execute(select(T["repositories"].c.id,T["repositories"].c.name).where(T["repositories"].c.user_id==c.uid))}
    return dict(passages=[project_index.cite(r,names) for r in rows]),f"Retrieved {len(rows)} relevant passage{'s' if len(rows)!=1 else ''}."


def evaluate_milestone(c, a):
    m = c.stage(a.milestone)
    if not m["review"] or not m["review"].get("requirements"):
        return dict(milestone=m["id"],title=m["title"],status=None,missing=[q["text"] for q in m["detail"]["requirements"]],skills=wanted_skills(c,[x for q in m["detail"]["requirements"] for x in q["code"]]),mistakes=[],next=[]), \
            f"{m['title']} has no submission yet."
    r = m["review"]
    return dict(milestone=m["id"],title=m["title"],status=r["status"],missing=[x["text"] for x in r["requirements"] if x["state"]!="demonstrated"],skills=r["skills"],
                mistakes=r["mistakes"],next=r["next"]),f"{m['title']}: {r['label'].lower()}."


def generate_practice_task(c, a):
    m = c.stage(a.milestone)
    if a.requirement:
        title = f"Work on: {a.requirement}"
        reason = f"{m['title']} still needs evidence for this requirement."
        kind,payload = "task",dict(milestone=m["id"],text=title)
    else:
        weak = [v for v in evidence.summaries(c.db,c.uid,{a.skill}).values() if v["status"]=="Weak"] if a.skill in SKILLS else []
        if weak:
            kind,title = "revision",f"Revise {weak[0]['name']}"
            reason,payload = f"{weak[0]['correct']} of {weak[0]['answers']} answers were correct, and this milestone uses it.",dict(concept=weak[0]["concept"],skill=a.skill)
        else:
            row = BY_KEY[SKILLS[a.skill][0]["key"]] if a.skill in SKILLS else None
            title = f"Practise {a.skill}: {row['situation']} Build a small fix and explain it." if row else f"Practise {a.skill} on a small example from your project."
            kind,reason,payload = "task",f"{m['title']} uses {a.skill}, and there is little evidence for it.",dict(milestone=m["id"],text=title)
    pid = suggest(c.db,c.p.id,kind,title[:300],reason,payload)
    return dict(proposal=pid,title=title,kind=kind),f"Prepared a suggestion for your approval: {title[:120]}" if pid else "This suggestion was already decided."


def generate_viva_questions(c, a):
    from app.services import viva
    found = viva.material(c.db,c.uid,c.p)
    topics = [dict(topic=label(k),where=viva.place(v,c.p.title)) for k,v in list(found.items())[:8]]
    return dict(topics=topics,grounded=bool(topics)),f"Prepared viva topics from {len(topics)} pieces of project evidence." if topics else "No code evidence yet, so a viva would use your plan."


def generate_project_report(c, a):
    r = project_report.evaluate(c.db,c.uid,c.p)
    return dict(dimensions=[dict(label=d["label"],result=d["result"]) for d in r["dimensions"]],improve=r["improve"][:5]),f"Assessed {r['assessed']} of {len(r['dimensions'])} areas."


TOOLS = {f.__name__:(f,schema) for f,schema in ((retrieve_project_requirements,Empty),(suggest_next_milestone,Empty),(get_candidate_skills,Skills),(get_knowledge_estimates,Skills),
    (get_learning_progress,Skills),(identify_skill_gaps,Skills),(retrieve_learning_resources,Skills),(inspect_repository,Empty),(retrieve_code_evidence,Query),
    (evaluate_milestone,Milestone),(generate_practice_task,Task),(generate_viva_questions,Empty),(generate_project_report,Empty))}


def options(state):
    """Valid next tools in order of preference, given what is known. An empty list means the goal is met."""
    seen, objective, question = state["seen"], state["objective"], state["question"]
    failed = state["failed"]
    out = []
    def add(name, **kw):
        if name not in seen and name not in failed:
            out.append((name,kw))
    if "retrieve_project_requirements" not in seen:
        return [] if "retrieve_project_requirements" in failed else [("retrieve_project_requirements",{})]
    plan = seen["retrieve_project_requirements"]
    current = seen.get("suggest_next_milestone") or seen.get("evaluate_milestone") or {}
    mid = current.get("milestone")
    skills = [s for s in dict.fromkeys(current.get("skills") or [s for x in current.get("capabilities",[]) for s in CAPABILITIES[x][1]] or plan["requires"])][:6]
    if objective in ("ask","debug"):
        add("retrieve_code_evidence",query=question)
        if objective=="debug" or re.search(r"improve|better|problem|issue|architecture|design|algorithm|machine learning|technolog",question,re.I):
            add("inspect_repository")
        if objective=="debug" or re.search(r"incomplete|missing|next|requirement|left",question,re.I):
            add("suggest_next_milestone")
        if objective=="debug" and skills:
            add("identify_skill_gaps",skills=skills)
        if re.search(r"interview|prepare|viva|concept",question,re.I):
            add("generate_viva_questions")
    elif objective=="next":
        add("suggest_next_milestone")
        if mid and skills:
            add("identify_skill_gaps",skills=skills)
            add("get_learning_progress",skills=skills)
        if mid:
            add("inspect_repository")
    elif objective=="review":
        add("evaluate_milestone",milestone=state["milestone"])
        if mid:
            missing = current.get("missing")
            if missing:
                add("retrieve_code_evidence",query=" ".join(missing)[:900])
                if skills:
                    add("get_knowledge_estimates",skills=skills)
    elif objective=="gaps":
        every = list(dict.fromkeys(plan["requires"]))[:8]
        add("suggest_next_milestone")
        if every:
            add("get_candidate_skills",skills=every)
            add("get_knowledge_estimates",skills=every)
            add("identify_skill_gaps",skills=every)
    elif objective=="viva":
        add("inspect_repository")
        add("generate_viva_questions")
        if plan["requires"]:
            add("get_knowledge_estimates",skills=plan["requires"][:8])
    else:
        add("inspect_repository")
        add("generate_project_report")
    # Shared branches: gaps lead to resources and one approved practice step.
    gaps = [g["skill"] for g in seen.get("identify_skill_gaps",{}).get("gaps",[])] or list(dict.fromkeys(w["skill"] for w in seen.get("get_knowledge_estimates",{}).get("weak",[])))
    lacking = current.get("missing") if objective=="review" else None
    if gaps or lacking and skills:
        add("retrieve_learning_resources",skills=(gaps or skills)[:4])
    if objective=="review" and lacking and mid:
        add("generate_practice_task",milestone=mid,requirement=lacking[0][:250])
    elif gaps and mid and objective in ("next","gaps","debug"):
        add("generate_practice_task",milestone=mid,skill=gaps[0])
    return out


def model_choice(state, valid):
    """Let a model choose among valid tools. Only names, the objective type and step summaries are sent."""
    try:
        provider = build_company_provider()
        try:
            data = provider.generate_json([{"role":"system","content":'You control a project mentor. Choose the most useful next tool for the objective from the list, or "finish" '
                'when enough is known. Return JSON {"tool":"name"}. No explanation.'},{"role":"user","content":json.dumps(dict(objective=OBJECTIVES[state["objective"]],
                done=state["log"][-8:],tools=[n for n,_ in valid]))}],temperature=0,max_tokens=60)
        finally:
            provider.close()
        name = data.get("tool")
        return name if name=="finish" or name in {n for n,_ in valid} else None
    except Exception:
        return None


def temporary(exc):
    return isinstance(exc,(OperationalError,TimeoutError,ConnectionError)) or isinstance(exc,GitHubError) and exc.temporary


def run(job):
    """Advance one session until it stops, waits or fails."""
    began = time.monotonic()
    while True:
        with SessionLocal() as db:
            s = db.execute(select(S).where(S.c.id==job.target,S.c.user_id==job.user_id).with_for_update()).first()
            if not s or s.status not in ("queued","running"):
                return
            state = s.state
            p = projects.owned(db,s.user_id,s.project)
            valid = options(state)
            reason = None if valid else "The objective is covered."
            if valid and s.steps>=STEPS:
                valid,reason = [],f"Stopped at the limit of {STEPS} steps."
            elif valid and time.monotonic()-began>SECONDS:
                valid,reason = [],"Stopped at the time limit."
            calls, chosen = s.calls, "policy"
            if len(valid)>1 and s.steps and p.ai and calls<CALLS:
                calls += 1
                pick = model_choice(state,valid)
                # A model may finish early only after the essential first tool of the objective ran.
                if pick=="finish" and s.steps>=3:
                    valid,reason = [],"The mentor had enough information."
                elif pick and pick!="finish":
                    valid.sort(key=lambda v:v[0]!=pick)
                    chosen = "model"
            if not valid:
                finish(db,s,p,state,calls,reason,time.monotonic()-began)
                db.commit()
                return
            name,raw = valid[0]
            step(db,s,state,name,raw,chosen,calls)
            db.commit()
            project_jobs.progress(job.id,state["log"][-1],s.steps+1,STEPS)


def step(db, s, state, name, raw, chosen, calls):
    """Validate, authorize, run with limited retries, and record the outcome."""
    function,schema = TOOLS[name]
    start, output, summary, status, tries = time.monotonic(), None, "", "failed", 0
    while tries<=RETRIES:
        tries += 1
        try:
            with db.begin_nested():
                output,summary = function(Context(db,s.user_id,s.project),schema.model_validate(raw))
                output = json.loads(json.dumps(output,default=str))
            status = "ok"
            break
        except ValidationError:
            summary = "The tool input was not valid."
            break
        except HTTPException as exc:
            summary = str(exc.detail)
            break
        except Exception as exc:
            summary = "This step failed and was skipped." if not temporary(exc) or tries>RETRIES else ""
            if not temporary(exc):
                break
            time.sleep(.2*tries)
    if status=="ok":
        state["seen"][name] = output
        if output.get("proposal"):
            state["proposals"].append(output["proposal"])
    else:
        state["failed"].append(name)
    state["log"].append(f"{name}: {summary}")
    db.execute(insert(L).values(session=s.id,seq=s.steps+1,tool=name,input=raw,output=output,summary=summary,status=status,chosen=chosen,
        attempts=tries,ms=round(1000*(time.monotonic()-start))))
    db.execute(update(S).where(S.c.id==s.id).values(status="running",state=state,steps=s.steps+1,calls=calls,updated=svc.now()))


def compose(state):
    """Turn tool outcomes into advice. Every statement comes from a tool result."""
    seen, objective = state["seen"], state["objective"]
    lines, actions, cited = [], [], seen.get("retrieve_code_evidence",{}).get("passages",[])
    plan, nxt, ev = seen.get("retrieve_project_requirements"), seen.get("suggest_next_milestone"), seen.get("evaluate_milestone")
    repo, gaps = seen.get("inspect_repository"), seen.get("identify_skill_gaps",{}).get("gaps",[])
    if plan and objective in ("next","report","gaps"):
        g = plan["progress"]
        lines.append(f"{g['shown']} of {g['milestones']} milestones are demonstrated by evidence. You marked {g['marked']} as complete.")
    if objective=="ask" and cited:
        top = [c for c in cited if c["source"] in ("code","evidence")] or cited
        lines.append("The most relevant parts of your project for this question are listed below.")
        for c in top[:3]:
            where = f"{c['path']}, {span_text(c['start'],c['end'])}" if c["path"] and c["start"] else c["title"]
            text = c["excerpt"].splitlines()[0][:220] if c["source"]!="code" else (f"defines {c['symbol']}" if c["symbol"] else "contains related code")
            lines.append(f"{where}: {text}")
    if objective in ("ask","debug") and not cited:
        lines.append("Nothing in your stored project information answers this. Link and analyze a repository, allow code indexing, or submit a milestone.")
    if objective=="debug":
        lines += ["Reproduce the problem with the smallest input that still fails, and write down the expected and actual result.",
                  "Check the value at each boundary: input, after each transformation, and output. The first wrong value locates the fault.",
                  "Change one thing at a time. When it is fixed, keep the failing input as a test."]
        for c in [c for c in cited if c["path"]][:2]:
            lines.append(f"Start in {c['path']}"+(f" at line {c['start']}" if c["start"] else "")+", which matches your description best.")
    if ev:
        lines.append(f"{ev['title']}: "+("no submission yet." if not ev["status"] else {"demonstrated":"all requirements are demonstrated.","partial":"partly demonstrated.",
            "needs_improvement":"needs improvement.","insufficient":"there is not enough evidence."}[ev["status"]]))
        lines += [f"Still needed: {m}." for m in ev["missing"][:4]]
        lines += [f"{i['note']}"+(f" ({i['path']}, line {i['line']})" if i.get("path") else "") for i in ev["mistakes"][:3]]
        actions.append(dict(kind="milestone",id=ev["milestone"],label=f"Open {ev['title']}"))
    if nxt:
        if nxt["milestone"]:
            lines.append(f"{'You marked this complete without evidence' if nxt['claimed'] else 'Work on this next'}: {nxt['title']}.")
            lines += [f"It needs: {m}." for m in nxt["missing"][:3]]
            actions.append(dict(kind="milestone",id=nxt["milestone"],label=f"Open {nxt['title']}"))
        elif objective in ("next","gaps"):
            lines.append("All milestones are demonstrated. Take a viva or generate your portfolio.")
    if gaps:
        lines += [f"Prepare {g['skill']}: {g['reason']}." for g in gaps[:3]]
    weak = seen.get("get_knowledge_estimates",{}).get("weak",[])
    if weak and not gaps:
        lines += [f"Revise {w['name']}: {w['correct']} of {w['answers']} answers were correct." for w in weak[:3]]
    if repo and objective in ("report","debug","next","ask","viva"):
        if not repo["linked"]:
            if objective!="ask":
                lines.append("No analyzed repository is linked, so implementation evidence comes from your submissions only.")
                actions.append(dict(kind="github",label="Link a repository"))
        else:
            if objective=="ask":
                lines.append("Your code shows: "+", ".join(f"{c['name']} ({c['level'].lower()})" for c in repo["capabilities"][:6])+".")
            lines += [f"Check {i['path']}, line {i['line']}: {i['note']}" for i in repo["issues"][:3]]
    v = seen.get("generate_viva_questions")
    if v:
        lines += [f"Prepare to explain {phrase(t['topic'])}: {t['where']}." for t in v["topics"][:5]] or ["Submit work or link code first, so that questions can refer to it."]
        actions.append(dict(kind="viva",label="Open the technical viva"))
    report = seen.get("generate_project_report")
    if report:
        lines += [f"{d['label']}: {d['result']}." for d in report["dimensions"]]
        lines += report["improve"][:3]
        actions.append(dict(kind="evaluation",label="Open the evaluation"))
    if state["failed"]:
        lines.append("Some information could not be read, so this advice may be incomplete.")
    return dict(lines=lines[:16],actions=actions[:4],resources=seen.get("retrieve_learning_resources",{}).get("resources",[]),citations=cited[:5],explanation=None)


def finish(db, s, p, state, calls, reason, spent):
    if not state["seen"]:
        db.execute(update(S).where(S.c.id==s.id).values(status="failed",reason="The project could not be read. Try again.",updated=svc.now()))
        return
    result = compose(state)
    if p.ai and calls<CALLS and spent<SECONDS:
        allowed = {r.name for r in db.execute(select(T["repositories"].c.name).where(T["repositories"].c.project==p.id,T["repositories"].c.ai_code.is_(True)))}
        # Code leaves only for repositories with their own permission.
        passages = [dict(c,content=c["excerpt"]) for c in result["citations"] if c["source"]!="code" or c["repository"] in allowed]
        calls += 1
        wording = project_index.explain(state["question"] or OBJECTIVES[s.objective],result["lines"],passages)
        if wording:
            result["explanation"] = dict(text=wording["text"],citations=[passages[n-1]["id"] for n in wording["used"]])
    waiting = db.scalar(select(func.count()).select_from(N).where(N.c.id.in_(state["proposals"]),N.c.status=="proposed")) if state["proposals"] else 0
    stopped = reason.startswith("Stopped")
    db.execute(update(S).where(S.c.id==s.id).values(status="stopped" if stopped else "waiting" if waiting else "done",result=result,reason=reason,calls=calls,updated=svc.now()))
    if s.objective=="ask":
        text = result["explanation"]["text"] if result["explanation"] else "\n".join(result["lines"])
        db.execute(insert(W).values(project=p.id,role="mentor",content=text,citations=result["citations"],basis="AI wording of retrieved evidence" if result["explanation"] else "Retrieved evidence"))


def start(db, uid, pid, data):
    p = projects.owned(db,uid,pid,True)
    if p.status not in ("active","completed"):
        raise HTTPException(409,"Start the project first")
    if data.objective in ("ask","debug") and not data.question:
        raise HTTPException(422,"Describe your question or problem")
    if data.objective=="review":
        projects.milestone(db,uid,pid,data.milestone or 0)
    if db.scalar(select(S.c.id).where(S.c.project==pid,S.c.status.in_(("queued","running")))):
        raise HTTPException(409,"The mentor is still working on your last request")
    if db.scalar(select(func.count()).select_from(S).where(S.c.user_id==uid,S.c.created>svc.now()-timedelta(hours=1)))>=60:
        raise HTTPException(429,"You have asked many questions this hour. Try again later.")
    state = dict(objective=data.objective,question=data.question,milestone=data.milestone,seen={},failed=[],log=[],proposals=[])
    try:
        sid = db.execute(insert(S).values(project=pid,user_id=uid,objective=data.objective,question=data.question,state=state).returning(S.c.id)).scalar_one()
        if data.objective=="ask":
            db.execute(insert(W).values(project=pid,role="candidate",content=data.question,citations=[],basis="You"))
        project_jobs.enqueue(db,uid,"agent",sid,STEPS)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,"The mentor is still working on your last request") from None
    return dict(id=sid)


def view(db, uid, pid, sid):
    projects.owned(db,uid,pid)
    s = db.execute(select(S).where(S.c.id==sid,S.c.project==pid,S.c.user_id==uid)).first()
    if not s:
        raise HTTPException(404,"Mentor session not found")
    return dict(id=s.id,objective=OBJECTIVES[s.objective],question=s.question,status=s.status,reason=s.reason,result=s.result,created=s.created,updated=s.updated,calls=s.calls,
        limits=dict(steps=STEPS,calls=CALLS),steps=[dict(seq=r.seq,tool=r.tool.replace("_"," ").capitalize(),summary=r.summary,status=r.status,chosen=r.chosen,attempts=r.attempts,ms=r.ms)
        for r in db.execute(select(L).where(L.c.session==sid).order_by(L.c.seq))],job=project_jobs.state(db,uid,"agent",sid) if s.status in ("queued","running") else None)


def history(db, uid, pid):
    projects.owned(db,uid,pid)
    return dict(sessions=[dict(id=s.id,objective=OBJECTIVES[s.objective],question=s.question,status=s.status,created=s.created,steps=s.steps)
            for s in db.execute(select(S).where(S.c.project==pid).order_by(S.c.id.desc()).limit(20))],proposals=proposals(db,pid),
        messages=[dict(id=w.id,role=w.role,content=w.content,citations=w.citations,basis=w.basis,created=w.created)
            for w in reversed(db.execute(select(W).where(W.c.project==pid).order_by(W.c.id.desc()).limit(40)).all())])


def stop(db, uid, pid, sid):
    view(db,uid,pid,sid)
    db.execute(update(S).where(S.c.id==sid,S.c.status.in_(("queued","running"))).values(status="stopped",reason="You stopped this session.",updated=svc.now()))
    db.execute(update(T["jobs"]).where(T["jobs"].c.kind=="agent",T["jobs"].c.target==sid,T["jobs"].c.status=="queued").values(status="cancelled",finished=svc.now()))
    db.commit()
    return view(db,uid,pid,sid)


def suggest(db, pid, kind, title, reason, payload):
    """Record a change for approval. The same suggestion is made only once."""
    key = project_index.digest(kind,json.dumps(payload,sort_keys=True))
    new = db.execute(upsert(N).values(project=pid,kind=kind,digest=key,title=title,reason=reason,payload=payload).on_conflict_do_nothing().returning(N.c.id)).scalar_one_or_none()
    return new or db.scalar(select(N.c.id).where(N.c.project==pid,N.c.digest==key,N.c.status=="proposed"))


def proposals(db, pid):
    return [dict(id=n.id,kind=n.kind,title=n.title,reason=n.reason,status=n.status,created=n.created) for n in db.execute(
        select(N).where(N.c.project==pid).order_by((N.c.status=="proposed").desc(),N.c.id.desc()).limit(30))]


def decide(db, uid, pid, nid, accept):
    """Apply an approved change once, or record the refusal."""
    p = projects.owned(db,uid,pid,True)
    n = db.execute(select(N).where(N.c.id==nid,N.c.project==pid).with_for_update()).first()
    if not n:
        raise HTTPException(404,"Suggestion not found")
    wanted = "accepted" if accept else "rejected"
    if n.status!="proposed":
        if n.status==wanted:
            db.commit()
            return dict(status=n.status,message="Already saved.")
        raise HTTPException(409,"You already decided on this suggestion")
    message = "Suggestion dismissed."
    if accept and n.kind=="task":
        m = db.execute(select(T["milestones"]).where(T["milestones"].c.id==n.payload["milestone"],T["milestones"].c.project==pid)).first()
        tasks = m.detail["tasks"]
        if len(tasks)>=20:
            raise HTTPException(409,"This milestone already has 20 tasks. Finish some first.")
        db.execute(update(T["milestones"]).where(T["milestones"].c.id==m.id).values(detail=dict(m.detail,tasks=tasks+[dict(text=n.payload["text"],done=False)])))
        message = f"Added to {m.title}."
    elif accept and n.kind=="revision":
        evidence.lock(db,uid)
        revision.enrol(db,uid,{n.payload["concept"]})
        message = "Added to your Revision Center. An existing schedule was not changed."
    elif accept:
        goal = svc.owned(db,uid,p.goal,True) if p.goal else None
        if not goal:
            raise HTTPException(409,"Link this project to a career goal first")
        have = goal.settings["technologies"]
        if n.payload["skill"] not in have:
            if len(have)>=12:
                raise HTTPException(409,"Your goal already lists 12 technologies. Edit the goal first.")
            goal.settings = dict(goal.settings,technologies=have+[n.payload["skill"]])
            goal.revision += 1
            goal.updated_at = svc.now()
        message = "Added to your career goal. Review the roadmap changes to schedule it."
    db.execute(update(N).where(N.c.id==nid).values(status=wanted,decided=svc.now()))
    # A session that waited for this decision is finished once nothing is left to decide.
    for s in db.execute(select(S).where(S.c.project==pid,S.c.status=="waiting")).all():
        if not db.scalar(select(func.count()).select_from(N).where(N.c.id.in_(s.state["proposals"]),N.c.status=="proposed")):
            db.execute(update(S).where(S.c.id==s.id).values(status="done",updated=svc.now()))
    db.commit()
    return dict(status=wanted,message=message)

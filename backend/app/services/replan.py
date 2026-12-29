"""Evidence-driven roadmap changes. Always previewed, never applied silently.

A proposal stores the exact schedule it shows. Accepting it adds a new plan
version. The earlier version and every completed session stay as they were.
"""
from collections import defaultdict
from copy import deepcopy
from datetime import date, timedelta
from hashlib import sha256
import heapq
import json
import math
from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from app.models import adaptive_tables, knowledge_attempts as quizzes
from app.services import evidence, revision, roadmap as svc
from app.services.roadmap_schedule import schedule

table, sessions = adaptive_tables["changes"], adaptive_tables["sessions"]
SCHEDULE_FIELDS = ("hours","days","target")
SCOPE_FIELDS = ("level","current","excluded","technologies","advanced")
PASS = 60


def scores(db, uid, skills):
    """The candidate's topic scores, newest first. Like evidence, they are shared by every goal
    that has the topic. General practice is not subject evidence."""
    found = defaultdict(list)
    stmt = (select(svc.Topic.skill,quizzes.c.report,quizzes.c.submitted).join(svc.Topic,svc.Topic.id==quizzes.c.milestone)
        .join(svc.Plan,svc.Plan.id==svc.Topic.plan_id).join(svc.Goal,svc.Goal.id==svc.Plan.goal_id)
        .where(svc.Goal.user_id==uid,svc.Topic.skill.in_(skills),quizzes.c.submitted.is_not(None)))
    for r in db.execute(stmt):
        if not r.report["general"]:
            found[r.skill].append((r.submitted,r.report["score"]))
    for r in db.execute(select(sessions).where(sessions.c.user_id==uid,sessions.c.skill.in_(skills),
                                                sessions.c.finished.is_not(None))):
        if r.report["answered"]>=3:
            found[r.skill].append((r.finished,r.report["score"]))
    return {k:[s for _,s in sorted(v,reverse=True)] for k,v in found.items()}


def signals(goal, plan, topics, results, concepts, today):
    """Pure. topics are dicts with name, detail and tasks. Returns what changed and why it matters."""
    out = []
    def add(kind, message, topic=None, **facts):
        out.append(dict(kind=kind,topic=topic,message=message,**facts))
    before = plan["goal"]
    if goal["role"]!=before["role"] or any(goal[f]!=before[f] for f in SCOPE_FIELDS):
        add("scope","Your role, level or skill choices changed. Regenerate the roadmap to rebuild its topics.")
    for field,label in (("hours","study hours per day"),("days","study days per week"),("target","target date")):
        if goal[field]!=before[field]:
            add(field,f"Your {label} changed from {before[field]} to {goal[field]}.")
    by_skill = defaultdict(list)
    for c in concepts.values():
        by_skill[c["skill"]].append(c)
    children = defaultdict(list)
    for t in topics:
        for p in t["detail"]["prerequisites"]:
            children[p].append(t["name"])
    pending = {t["name"] for t in topics if any(x.status!="completed" for x in t["tasks"])}
    missed = early = missed_count = 0
    for t in topics:
        name, detail = t["name"], t["detail"]
        for x in t["tasks"][detail["carried"]:]:
            if x.status!="completed" and x.day<today:
                missed += x.minutes
                missed_count += 1
            elif x.status=="completed" and x.day>today:
                early += x.minutes
        recent = results.get(name,[])[:3]
        failed = [s for s in recent if s<PASS]
        # Extra practice is added once. It can be offered again after it was finished.
        handled = set(detail.get("remedial",[])) if name in pending else set()
        weak = [c for c in by_skill[name] if c["status"]=="Weak" and c["concept"] not in handled]
        known = [c for c in by_skill[name] if c["status"]!="Not enough evidence"]
        labels = ", ".join(c["name"] for c in weak)
        blocked = [n for n in children[name] if n in pending and detail["category"]!="Milestone" and n not in ("Portfolio project","Interview preparation")]
        if weak and blocked:
            add("prerequisite",f"{labels} in {name} is weak, and {', '.join(blocked[:3])} builds on it.",name,
                concepts=[c["concept"] for c in weak])
        elif weak:
            add("weak",f"{labels} in {name} needs more practice.",name,concepts=[c["concept"] for c in weak])
        if len(failed)>=2 and not weak and "topic" not in handled:
            add("failing",f"{name} scored below {PASS}% in {len(failed)} of your last {len(recent)} assessments.",name,concepts=["topic"])
        coverage = len(known)/len(by_skill[name]) if by_skill[name] else 0
        if (coverage>=.75 and all(c["status"]=="Strong" for c in known) and not failed
                and name in pending and not detail.get("shortened")):
            add("strong",f"Strong evidence in {len(known)} of {len(by_skill[name])} {name} concepts. Remaining study can be shorter.",name)
    if missed:
        add("missed",f"{missed_count} sessions ({missed/60:g} h) are past their planned day.",minutes=missed)
    if early:
        add("early",f"You finished {early/60:g} h ahead of schedule.",minutes=early)
    return out


def adjust(topics, found):
    """Return copied topic details with done and remaining minutes after the signals."""
    result = []
    for t in topics:
        d = deepcopy(t["detail"])
        done = [x for x in t["tasks"] if x.status=="completed"]
        active = [x.minutes for x in t["tasks"] if x.status=="in_progress"]
        d["done"] = sum(x.minutes for x in done)
        d["before"] = sum(x.minutes for x in t["tasks"])-d["done"]
        d["left"], d["active"], d["why"], d["boost"] = d["before"], active, [], 0
        for s in found:
            if s["topic"]!=d["name"]:
                continue
            d["why"].append(s["message"])
            if s["kind"] in ("weak","prerequisite","failing"):
                extra = min(240,60*len(s["concepts"]),30*math.ceil(d["minutes"]/60) or 30)
                d["left"] += extra
                d["remedial"] = [*d.get("remedial",[]),*s["concepts"]]
                d["boost"] = 60 if s["kind"]=="prerequisite" else 20
                d["shortened"] = False
            elif s["kind"]=="strong":
                # Keep at least one check. Never cut below work already in progress.
                d["left"] = min(d["left"],max(30,30*math.ceil(d["left"]*.4/30),sum(active)))
                d["shortened"] = True
        result.append(d)
    return result


def reorder(topics):
    """Kahn's algorithm with a priority heap, as in Phase 1. Weak prerequisites rise first."""
    graph = {t["name"]:set(t["prerequisites"]) for t in topics}
    by_name, children = {t["name"]:t for t in topics}, defaultdict(list)
    for name,deps in graph.items():
        if not deps<=set(graph):
            raise ValueError("Unknown prerequisite")
        for d in deps:
            children[d].append(name)
    def rank(name):
        t = by_name[name]
        return -(t["priority"]+t["boost"]+(100 if t["active"] else 0)),name
    ready = [rank(n) for n,deps in graph.items() if not deps]
    heapq.heapify(ready)
    order = []
    while ready:
        name = heapq.heappop(ready)[1]
        order.append(by_name[name])
        for child in children[name]:
            graph[child].discard(name)
            if not graph[child]:
                heapq.heappush(ready,rank(child))
    if len(order)!=len(topics):
        raise ValueError("Circular prerequisites")
    return order


def build(topics, settings, today, anchor, spent):
    """Reschedule only unfinished work. Study days keep the rhythm of the original plan."""
    todo = [dict(name=t["name"],minutes=t["left"]) for t in topics]
    timing,chunks = schedule(todo,settings,today,{t["name"]:(0,t["active"]) for t in topics},anchor=anchor,spent=spent)
    done = sum(t["done"] for t in topics)
    timing.update(start=str(anchor),total=timing["total"]+done)
    return timing,chunks


def feasibility(timing, settings, today):
    """Say what would make a short deadline work instead of squeezing the lessons."""
    if not timing["shortfall"]:
        return None
    span = max(0,(date.fromisoformat(settings["target"])-today).days+1)
    study = max(1,round(span*settings["days"]/7))
    hours = math.ceil(2*timing["remaining"]/60/study)/2
    return dict(shortfall=timing["shortfall"],realistic=timing["finish"],hours=hours if hours<=12 else None)


def load(db, plan):
    topics = {}
    for t,task in svc.rows(db,plan.id):
        topics.setdefault(t.id,dict(name=t.skill,detail=t.detail,tasks=[]))["tasks"].append(task)
    return list(topics.values())


def basis(goal, plan, topics, concepts, today):
    """Fingerprint of everything a preview depends on."""
    facts = [goal.revision,plan.id,str(today),[[x.id,x.status] for t in topics for x in t["tasks"]],
             sorted([c["concept"],c["answers"],c["status"]] for c in concepts.values())]
    return sha256(json.dumps(facts).encode()).hexdigest()


def gather(db, uid, gid, write=False):
    goal = svc.owned(db,uid,gid,write)
    plan = svc.latest(db,gid)
    if not plan:
        raise HTTPException(409,"Generate a roadmap first")
    topics = load(db,plan)
    today = revision.today(db,uid)
    concepts = evidence.summaries(db,uid,{t["name"] for t in topics})
    settings = dict(goal.settings,role=goal.role)
    found = signals(settings,plan.snapshot,topics,scores(db,uid,{t["name"] for t in topics}),concepts,today)
    return goal,plan,topics,today,concepts,settings,found


def describe(row):
    return dict(id=row.id,status=row.status,created=row.created,decided=row.decided,plan=row.plan,applied=row.applied,
                signals=row.signals,summary=row.summary)


def status(db, uid, gid):
    goal,plan,topics,today,concepts,settings,found = gather(db,uid,gid)
    rows = db.execute(select(table).where(table.c.goal==gid).order_by(table.c.id.desc()).limit(30)).all()
    keys = lambda items: sorted([s["kind"],s["topic"] or ""] for s in items)
    # A rejected suggestion stays quiet until something new happens.
    dismissed = bool(rows and rows[0].status=="rejected" and rows[0].plan==plan.id and keys(rows[0].signals)==keys(found))
    current = next((r for r in rows if r.status=="proposed"),None)
    if current and current.basis!=basis(goal,plan,topics,concepts,today):
        current = None
    return dict(signals=found,recommended=bool(found) and not dismissed,dismissed=dismissed,
                proposal=describe(current) if current else None,history=[describe(r) for r in rows if r.status!="proposed"])


def preview(db, uid, gid):
    goal,plan,topics,today,concepts,settings,found = gather(db,uid,gid,True)
    if goal.archived_at:
        raise HTTPException(409,"Archived goals are read-only")
    if any(s["kind"]=="scope" for s in found):
        raise HTTPException(409,"Role or skill choices changed. Use Regenerate roadmap instead.")
    if not found:
        raise HTTPException(409,"Your roadmap already matches your progress. No change is needed.")
    if settings["target"]<str(today):
        raise HTTPException(422,"Edit the goal and choose a future target date")
    anchor = date.fromisoformat(plan.snapshot["timing"]["start"])
    if settings["days"]!=plan.snapshot["goal"]["days"]:
        anchor = today      # A new weekly rhythm starts now.
    spent = sum(x.minutes for t in topics for x in t["tasks"][t["detail"]["carried"]:]
                if x.status=="completed" and revision.local_day(x.updated_at,revision.zone(db,uid))==today)
    old_order = [t["name"] for t in topics if any(x.status!="completed" for x in t["tasks"])]
    old_finish = max((x.day for t in topics for x in t["tasks"] if x.status!="completed"),default=today)
    ordered = reorder(adjust(topics,found))
    timing,chunks = build(ordered,settings,today,anchor,spent)
    new_order = [t["name"] for t in ordered if t["left"]]
    changes = []
    for t in ordered:
        moved = (old_order.index(t["name"])-new_order.index(t["name"])
                 if t["name"] in old_order and t["name"] in new_order else 0)
        if t["left"]!=t["before"] or t["why"] or moved>0:
            changes.append(dict(topic=t["name"],before=t["before"],after=t["left"],completed=t["done"],moved=moved,reasons=t["why"]))
    summary = dict(changes=changes,finish=dict(before=str(old_finish),after=timing["finish"]),
        remaining=dict(before=sum(t["before"] for t in ordered),after=sum(t["left"] for t in ordered)),
        completed=sum(t["done"] for t in ordered),target=settings["target"],feasibility=feasibility(timing,settings,today),
        next=[dict(topic=t["name"],day=str(c[0]["day"]),minutes=c[0]["minutes"]) for t,c in zip(ordered,chunks) if c][:5])
    tasks = {t["name"]:t["tasks"] for t in topics}
    payload = dict(settings=settings,timing=timing,topics=[
        dict({k:v for k,v in t.items() if k not in ("done","before","left","active","why","boost")},
             minutes=t["done"]+t["left"],carried=sum(x.status=="completed" for x in tasks[t["name"]])) for t in ordered],
        tasks=[[dict(day=x.day,minutes=x.minutes,status="completed",updated_at=x.updated_at) for x in tasks[t["name"]]
                if x.status=="completed"]+list(c) for t,c in zip(ordered,chunks)])
    db.execute(update(table).where(table.c.goal==gid,table.c.status=="proposed").values(status="superseded",decided=svc.now()))
    row = db.execute(insert(table).values(goal=gid,plan=plan.id,signals=found,summary=summary,payload=jsonable_encoder(payload),
        basis=basis(goal,plan,topics,concepts,today)).returning(*table.c)).one()
    db.commit()
    return describe(row)


def decide(db, uid, gid, rid, accept):
    goal,plan,topics,today,concepts,settings,found = gather(db,uid,gid,True)
    row = db.execute(select(table).where(table.c.id==rid,table.c.goal==gid).with_for_update()).first()
    if not row:
        raise HTTPException(404,"Proposal not found")
    wanted = "accepted" if accept else "rejected"
    if row.status==wanted:
        db.commit()
        return dict(status=wanted,plan=row.applied)
    if row.status!="proposed":
        raise HTTPException(409,"This proposal was already decided. Refresh the roadmap.")
    applied = None
    if accept:
        if row.basis!=basis(goal,plan,topics,concepts,today):
            raise HTTPException(409,"Your progress changed since this preview. Create a new preview.")
        applied = apply(db,goal,plan,row)
    db.execute(update(table).where(table.c.id==rid).values(status=wanted,decided=svc.now(),applied=applied))
    db.commit()
    return dict(status=wanted,plan=applied)


def apply(db, goal, old, row):
    data = row.payload
    snapshot = dict(old.snapshot,goal=data["settings"],timing=data["timing"],previous=old.id,change=row.id)
    plan = svc.Plan(goal_id=goal.id,goal_revision=goal.revision,version=old.version+1,snapshot=snapshot)
    db.add(plan)
    db.flush()
    milestones = [svc.Topic(plan_id=plan.id,position=i,skill=t["name"],detail=t) for i,t in enumerate(data["topics"])]
    db.add_all(milestones)
    db.flush()
    now = svc.now().isoformat()
    db.bulk_insert_mappings(svc.Task,[dict(milestone_id=m.id,step=i,day=date.fromisoformat(x["day"]),minutes=x["minutes"],
        status=x["status"],updated_at=x.get("updated_at") or now) for m,steps in zip(milestones,data["tasks"]) for i,x in enumerate(steps)])
    return plan.id


def study_day(anchor, day, days):
    return day>=anchor and (day-anchor).days%7<days

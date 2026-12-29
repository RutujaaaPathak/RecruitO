from collections import defaultdict
from datetime import datetime, timezone
from fastapi import HTTPException
from sqlalchemy.exc import OperationalError
from app.models import CareerGoal as Goal, CareerPlan as Plan, CareerMilestone as Topic, CareerTask as Task
from app.services.roadmap_analysis import catalogue, profile, requirements, gaps
from app.services.roadmap_schedule import order_topics, schedule, progress
from app.services.roadmap_coach import enrich


def now():
    return datetime.now(timezone.utc)


def owned(db,uid,gid,write=False):
    query = db.query(Goal).filter_by(id=gid,user_id=uid)
    try:
        goal = (query.with_for_update(nowait=True) if write else query).first()
    except OperationalError as exc:
        if getattr(exc.orig,"pgcode",None)=="55P03" or getattr(exc.orig,"sqlstate",None)=="55P03":
            raise HTTPException(409,"This goal is busy. Refresh in a moment.") from None
        raise
    if not goal:
        raise HTTPException(404,"Goal not found")
    if write and goal.archived_at:
        raise HTTPException(409,"Archived goals are read-only")
    return goal


def save_goal(db,uid,data,gid=None):
    fields = data.model_dump(mode="json")
    revision = fields.pop("revision")
    role = fields.pop("role")
    if gid is None:
        goal=Goal(user_id=uid,role=role,settings=fields)
        db.add(goal)
    else:
        goal=owned(db,uid,gid,True)
        if revision!=goal.revision:
            raise HTTPException(409,"Goal changed. Refresh before editing.")
        goal.role,goal.settings=role,fields
        goal.revision+=1
        goal.updated_at=now()
    db.flush()
    result={"id":goal.id}
    db.commit()
    return result


def analyze(db,user,goal):
    settings = dict(goal.settings,role=goal.role)
    items,paths=catalogue(db)
    if not paths:
        raise HTTPException(503,"Roadmap catalogue is not seeded")
    weights,demand,sample=requirements(db,settings,items,paths)
    evidence=profile(db,user,items,settings)
    try:
        topics=gaps(items,weights,evidence,demand,sample,settings)
        optional=[n for n,t in topics.items() if t["importance"]==1]
        if not settings["advanced"]:
            topics={n:t for n,t in topics.items() if n not in optional}
        ordered=order_topics(topics,settings)
    except (ValueError,KeyError):
        raise HTTPException(422,"Invalid or circular curriculum prerequisites") from None
    return dict(goal=settings,profile=evidence,postings=sample if sample>=3 else 0,
                optional=optional,topics=ordered)


def latest(db,gid):
    return db.query(Plan).filter_by(goal_id=gid).order_by(Plan.version.desc()).first()


def rows(db,pid):
    return db.query(Topic,Task).join(Task,Task.milestone_id==Topic.id).filter(
        Topic.plan_id==pid).order_by(Topic.position,Task.step).all()


def generate(db,user,gid,data):
    goal=owned(db,user.id,gid,True)
    old=latest(db,gid)
    if goal.revision!=data.revision:
        raise HTTPException(409,"Refresh the changed goal first")
    if old and (data.previous is None or old.id!=data.previous):
        if old.goal_revision==data.revision and (data.previous is None or old.snapshot.get("previous")==data.previous):
            db.commit()
            return {"id":old.id}
        raise HTTPException(409,"Confirm regeneration from the current roadmap")
    if not old and data.previous is not None:
        raise HTTPException(409,"No previous roadmap")
    from app.services.revision import today
    start=today(db,user.id)     # The candidate's calendar day. UTC until a zone is known.
    info=analyze(db,user,goal)
    if info["goal"]["target"]<str(start):
        raise HTTPException(422,"Edit the goal and choose a future target date")
    topics=info.pop("topics")
    previous=defaultdict(lambda:[0,[]])
    if old and old.snapshot["goal"]["role"]==goal.role:
        for t,task in rows(db,old.id):
            if task.status=="completed":
                previous[t.skill][0]+=task.minutes
            elif task.status=="in_progress":
                previous[t.skill][1].append(task.minutes)
    timing,chunks=schedule(topics,info["goal"],start,previous)
    info.update(timing=timing,previous=data.previous,coach=enrich(info["goal"],topics))
    plan=Plan(goal_id=gid,goal_revision=goal.revision,version=old.version+1 if old else 1,snapshot=info)
    db.add(plan)
    db.flush()
    milestones=[Topic(plan_id=plan.id,position=i,skill=t["name"],detail=t) for i,t in enumerate(topics)]
    db.add_all(milestones)
    db.flush()
    db.bulk_insert_mappings(Task,[dict(step=i,milestone_id=m.id,**fields)
        for m,steps in zip(milestones,chunks) for i,fields in enumerate(steps)])
    result={"id":plan.id}
    db.commit()
    return result


def activity(topic,step,total,settings):
    name=topic["name"]
    if name=="Portfolio project":
        return (f"Define a deliverable and success metric for this objective: {settings['objective']}", "Build and document a working increment.",
                "Test it with unfamiliar input and record a limitation.", "Revise your README and demo.")[step%4]
    if name=="Interview preparation":
        company=", ".join(settings["companies"]) or settings["role"]
        return (f"Prepare a concise project story for {company}.",
                "Answer a technical follow-up and explain one trade-off.",
                "Record a timed response and note one improvement.")[step%3]
    if step==total-1:
        return "Check your outcome without notes and write down any remaining gaps."
    if step==0 and topic["gap"] in ("Verify","Demonstrated"):
        return f"Attempt an independent {name} challenge before reading examples."
    if step==0 and topic["gap"]=="Improve":
        return "Review your latest practice errors and reproduce one difficult case."
    mode={"Reading":"Read a worked example","Video":"Watch a walkthrough",
          "Hands-on":"Build a small example","Mixed":"Study and reproduce an example"}[settings["format"]]
    return (f"{mode} in {settings['language']}. Summarize one concept.",
            f"Practise {name} on a new input and predict the result.",
            "Change an assumption and check how the result changes.",
            "Explain your approach from memory and revise your notes.")[step%4]


def detail(db,gid,pid):
    plan=db.query(Plan).filter_by(id=pid,goal_id=gid).first()
    if not plan:
        raise HTTPException(404,"Roadmap not found")
    by_topic={}
    tasks=[]
    for t,task in rows(db,pid):
        if t.id not in by_topic:
            by_topic[t.id]=dict(t.detail,tasks=[])
        by_topic[t.id]["tasks"].append(dict(id=task.id,day=task.day,step=task.step,
            minutes=task.minutes,status=task.status))
        tasks.append(task)
    for topic in by_topic.values():
        for row in topic["tasks"]:
            row["carried"]=row["step"]<topic["carried"]
            row["activity"]=activity(topic,row["step"],len(topic["tasks"]),plan.snapshot["goal"])
    return dict(plan.snapshot,id=pid,version=plan.version,revision=plan.goal_revision,
                topics=list(by_topic.values()),progress=progress(tasks))

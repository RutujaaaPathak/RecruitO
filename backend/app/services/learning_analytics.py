"""Learning analytics. Five measures stay separate and nothing is shown without data.

Task completion, resource completion, assessment scores, estimated knowledge and
sandbox-graded code answer different questions, so they are never blended.
"""
from collections import defaultdict
from datetime import timedelta
import math
from sqlalchemy import func, select
from app.models import adaptive_tables, learning_tables
from app.services import evidence, replan, revision, roadmap as svc
from app.services.roadmap_schedule import progress

WINDOW = 28


def studied(db, uid, gid):
    """Minutes completed per local day across versions. Carried copies are not counted again."""
    zone, days = revision.zone(db,uid), defaultdict(int)
    rows = db.query(svc.Topic,svc.Task).join(svc.Task,svc.Task.milestone_id==svc.Topic.id).join(
        svc.Plan,svc.Plan.id==svc.Topic.plan_id).filter(svc.Plan.goal_id==gid,svc.Task.status=="completed")
    for topic,task in rows:
        if task.step>=topic.detail["carried"]:
            days[revision.local_day(task.updated_at,zone)] += task.minutes
    return days


def pace(days, first, today, remaining):
    """Finish date at the observed study rate, or None until a week of data exists."""
    window = min(WINDOW,(today-first).days+1)
    recent = sum(m for d,m in days.items() if (today-d).days<window)
    if window<7 or recent<60:
        return dict(weekly=None,finish=None,reason="Needs at least 7 days and 1 completed hour of study.")
    weekly = recent*7/window
    finish = today+timedelta(days=math.ceil(remaining/weekly*7)) if remaining else today
    return dict(weekly=round(weekly),finish=finish if (finish-today).days<3650 else None,reason=f"Based on the last {window} days.")


def compliance(db, uid, queue, concepts):
    """Reviews done by the day after they were due, out of all that came due."""
    reviews = adaptive_tables["reviews"]
    on_time = late = postponed = 0
    for r in db.execute(select(reviews).where(reviews.c.user_id==uid,reviews.c.concept.in_(concepts),
                                               reviews.c.due_before.is_not(None))):
        if r.kind=="postponed":
            postponed += 1
        elif r.day>=r.due_before:
            if (r.day-r.due_before).days<=1:
                on_time += 1
            else:
                late += 1
    waiting = sum(r["overdue"]>1 for r in queue["overdue"])
    total = on_time+late+waiting
    return dict(on_time=on_time,late=late,waiting=waiting,postponed=postponed,percent=round(100*on_time/total) if total else None)


def weekly(concepts, days, today):
    """Answers, accuracy and study time per seven-day block, oldest first."""
    blocks = defaultdict(lambda:dict(answers=0,correct=0,minutes=0))
    for c in concepts:
        for h in c["history"]:
            block = blocks[(today-h["day"]).days//7]
            block["answers"] += 1
            block["correct"] += h["correct"]
    for d,m in days.items():
        blocks[(today-d).days//7]["minutes"] += m
    return [dict(start=today-timedelta(days=7*k+6),end=today-timedelta(days=7*k),**v,
                 accuracy=round(100*v["correct"]/v["answers"],1) if v["answers"] else None)
            for k,v in sorted(blocks.items(),reverse=True) if 0<=k<12]


def mean(values):
    return sum(values)/len(values) if values else None


def report(db, uid, gid):
    goal = svc.owned(db,uid,gid)
    plan = svc.latest(db,gid)
    if not plan:
        return None
    topics = replan.load(db,plan)
    skills = {t["name"] for t in topics}
    zone, today = revision.zone(db,uid), revision.today(db,uid)
    concepts = evidence.summaries(db,uid,skills)
    for c in concepts.values():
        c["advice"] = evidence.advice(c,concepts)
        for h in c["history"]:
            h["day"] = revision.local_day(h["at"],zone)
    judged = [c for c in concepts.values() if c["answers"]>=evidence.ENOUGH]
    per_skill = []
    for t in topics:
        rows = [c for c in concepts.values() if c["skill"]==t["name"]]
        seen = [c for c in rows if c["answers"]>=evidence.ENOUGH]
        if rows:
            per_skill.append(dict(skill=t["name"],assessed=len(seen),concepts=len(rows),
                probability=round(mean([c["probability"] for c in seen]),4) if seen else None))
    levels = defaultdict(lambda:dict(answers=0,correct=0))
    for c in concepts.values():
        for level,v in c["levels"].items():
            levels[level]["answers"] += v["answers"]
            levels[level]["correct"] += v["correct"]
    tasks = [x for t in topics for x in t["tasks"]]
    done = progress(tasks)
    left = sum(x.minutes for x in tasks if x.status!="completed")
    days = studied(db,uid,gid)
    first = revision.local_day(db.query(func.min(svc.Plan.created_at)).filter_by(goal_id=gid).scalar(),zone)
    queue = revision.queue(db,uid,skills)
    load = defaultdict(int)
    for r in queue["upcoming"]:
        if (r["due"]-today).days<=13:
            load[r["due"]] += 1
    now_due = len(queue["overdue"])+len(queue["due"])
    if now_due:
        load[today] += now_due
    feedback = learning_tables[3]
    resources = db.scalar(select(func.count()).select_from(feedback).where(feedback.c.user_id==uid,
        feedback.c.completed.is_(True),feedback.c.topic.in_(skills)))
    marks = [s for v in replan.scores(db,uid,skills).values() for s in v]
    e = evidence.table
    code = db.execute(select(func.count(),func.count().filter(e.c.correct)).where(e.c.user_id==uid,e.c.kind=="coding",
        e.c.concept.in_(list(concepts)))).one()
    changes = [c["change"] for c in judged if c["change"] is not None]
    trend = [c["accuracy_change"] for c in judged if c["accuracy_change"] is not None]
    ranked = sorted(judged,key=lambda c:(c["probability"],c["concept"]))
    timing = plan.snapshot["timing"]
    return dict(today=today,timezone=zone,model=dict(version=evidence.bkt.load().version,source=evidence.bkt.load().source),
        measures=dict(tasks=done["percent"],minutes=done["completed"],resources=resources,assessments=len(marks),
            score=round(mean(marks),1) if marks else None,
            knowledge=round(mean([c["probability"] for c in judged]),4) if judged else None,judged=len(judged),
            concepts=len(concepts),code_passed=code[1],code_attempts=code[0]),
        skills=per_skill,concepts=list(concepts.values()),
        weakest=[c["concept"] for c in ranked if c["status"]=="Weak"][:5],
        strongest=[c["concept"] for c in reversed(ranked) if c["status"]=="Strong"][:5],
        levels=[dict(level=k,**levels[k],accuracy=round(100*levels[k]["correct"]/levels[k]["answers"],1))
                for k in evidence.bkt.LEVELS if levels[k]["answers"]],
        weeks=weekly(concepts.values(),days,today),compliance=compliance(db,uid,queue,list(concepts)),
        workload=[dict(day=d,count=n) for d,n in sorted(load.items())],
        forecast=dict(planned=timing["finish"],target=goal.settings["target"],remaining=left,**pace(days,first,today,left)),
        improvement=dict(estimate=round(mean(changes),4) if changes else None,concepts=len(changes),
            accuracy=round(mean(trend),1) if trend else None,since=first),
        backfill=evidence.pending(db,uid))

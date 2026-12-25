"""Today's study plan. allocate() is a pure, explained time budget."""
import re
from datetime import date, timedelta
from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from app.concept_catalog_v1 import BY_KEY
from app.models import adaptive_tables, knowledge_attempts as quizzes
from app.services import evidence, replan, revision, roadmap as svc

table, sessions = adaptive_tables["days"], adaptive_tables["sessions"]
LEARNING = .35      # New learning keeps at least this share whenever roadmap work is open.
REVISION, BACKLOG = .35, .5
ORDER = ("revision","foundation","learning","exercise","practice","assessment","mistakes")


def five(minutes):
    return int(minutes//5*5)


def allocate(budget, revisions, tasks, weak, checks, mistakes):
    """Split the budget. Inputs are already sorted by urgency. Returns items and notes."""
    items, notes, left = [], [], five(budget)
    floor = min(left,max(10,five(left*LEARNING))) if tasks else 0
    def add(kind, key, minutes, **fields):
        nonlocal left
        items.append(dict(kind=kind,key=key,minutes=minutes,**fields))
        left -= minutes
    overdue = sum(r["overdue"]>0 for r in revisions)
    cap = min(left-floor,five(budget*(BACKLOG if overdue*10>budget*REVISION else REVISION)))
    taken = revisions[:max(1,cap//10)] if revisions and left-floor>=10 else []
    for r in taken:
        late = f"{r['overdue']} days overdue" if r["overdue"]>1 else "1 day overdue" if r["overdue"] else "Due today"
        add("revision","revision:"+r["concept"],10,concept=r["concept"],topic=r["skill"],title=f"Revise {r['name']}",
            detail=f"Recall how to {r['purpose']}, then answer a short quiz.",
            reason=f"{late}. Estimated knowledge {round(100*r['probability'])}%.")
    if len(revisions)>len(taken):
        notes.append(f"{len(revisions)-len(taken)} more revisions stay in the queue so that new learning keeps its share of the day.")
    chosen = {r["concept"] for r in taken}
    for w in [w for w in weak if w["concept"] not in chosen][:2]:
        minutes = min(30,max(10,five(budget*.2)))
        if left-floor<minutes:
            break
        add("foundation" if w["blocks"] else "practice","practice:"+w["concept"],minutes,concept=w["concept"],topic=w["skill"],
            title=f"Practise {w['name']}",detail=w["exercise"],
            reason=w["advice"]+(f" {', '.join(w['blocks'][:2])} depends on it." if w["blocks"] else ""))
    for c in checks[:1]:
        minutes = 15 if budget>=90 else 10
        if left-floor>=minutes:
            add("assessment","assessment:"+c["topic"],minutes,topic=c["topic"],title=f"Adaptive check on {c['topic']}",
                detail="Answer adaptive questions until the estimate is stable.",reason=c["reason"])
    if mistakes and left-floor>=5:
        add("mistakes","mistakes",min(left-floor,10 if budget>=60 else 5),title="Review recent mistakes",
            detail="Explain each error in one sentence before reading the answer.",
            reason=f"{mistakes} incorrect answer{'s' if mistakes>1 else ''} in the last 14 days.")
    for t in tasks:
        if left<10:
            break
        minutes = min(left,t["minutes"])
        kind = "exercise" if re.search(r"challenge|practise|build|assumption|check your|reproduce one",t["activity"],re.I) else "learning"
        part = f" This covers {minutes} of {t['minutes']} minutes." if minutes<t["minutes"] else ""
        add(kind,f"task:{t['id']}",minutes,task=t["id"],topic=t["topic"],title=f"{t['topic']} session {t['step']+1}",
            detail=t["activity"]+part,reason=t["reason"])
    if left and items:
        grow = next((i for i in items if i["kind"] in ("practice","foundation","assessment")),None)
        if left<10 and grow:
            grow["minutes"] += left
            left = 0
    if left>=5:
        notes.append(f"{left} minutes are free. Nothing else is due today.")
    items.sort(key=lambda i:ORDER.index(i["kind"]))
    return items,notes


def inputs(db, uid, goal, plan, today):
    topics = replan.load(db,plan)
    skills = {t["name"] for t in topics}
    concepts = evidence.summaries(db,uid,skills)
    queue = revision.queue(db,uid,skills)
    settings = plan.snapshot["goal"]
    tasks, children = [], {}
    done, active = {}, {}
    for t in topics:
        for p in t["detail"]["prerequisites"]:
            children.setdefault(p,[]).append(t["name"])
        for x in t["tasks"]:
            done[t["name"]] = done.get(t["name"],0)+(x.status=="completed")
            active[t["name"]] = active.get(t["name"],0)+(x.status!="completed")
            if x.status!="completed":
                reason = ("Already started. Finish it before opening new work." if x.status=="in_progress" else
                    f"Planned for {x.day:%d %b} and still open." if x.day<today else
                    "Scheduled for today." if x.day==today else "Next in your roadmap order.")
                tasks.append(dict(id=x.id,topic=t["name"],step=x.step,minutes=x.minutes,reason=reason,started=x.status=="in_progress",
                    activity=svc.activity(t["detail"],x.step,len(t["tasks"]),settings)))
    tasks.sort(key=lambda t:not t["started"])   # Stable. Roadmap order respects prerequisites.
    weak = []
    for c in concepts.values():
        if c["status"]=="Weak":
            blocks = [n for n in children.get(c["skill"],[]) if active.get(n) and n not in ("Portfolio project","Interview preparation")]
            info = BY_KEY[c["concept"]]
            weak.append(dict(c,blocks=blocks,advice=evidence.advice(c,concepts),
                exercise=f"{info['situation']} Work out a fix on a small example, then compare it with this: {info['fix']}."))
    weak.sort(key=lambda c:(not c["blocks"],c["probability"],c["concept"]))
    open_sessions = {r.skill for r in db.execute(select(sessions.c.skill).where(sessions.c.user_id==uid,
        sessions.c.finished.is_(None),sessions.c.purpose=="adaptive"))}
    checks = [dict(topic=n,reason="You have an open practice session.") for n in sorted(open_sessions&skills)]
    for t in topics:
        rows = [c for c in concepts.values() if c["skill"]==t["name"]]
        unknown = [c for c in rows if c["status"]=="Not enough evidence"]
        if done.get(t["name"]) and unknown and t["name"] not in open_sessions:
            checks.append(dict(topic=t["name"],reason=f"You completed {done[t['name']]} session{'s' if done[t['name']]>1 else ''}, but {len(unknown)} of {len(rows)} concepts have too few answers to judge."))
    wrong = evidence.missed(db,uid,skills,svc.now()-timedelta(days=14))
    return dict(revisions=queue["overdue"]+queue["due"],tasks=tasks,weak=weak,checks=checks,mistakes=wrong)


def completed(db, uid, row, today):
    """Keys finished today, derived from real records. Only mistake review is self-marked."""
    zone, reviews = revision.zone(db,uid), adaptive_tables["reviews"]
    done, postponed = set(row.done), set()
    for r in db.execute(select(reviews.c.concept,reviews.c.kind).where(reviews.c.user_id==uid,reviews.c.day==today)):
        (postponed if r.kind=="postponed" else done).add("revision:"+r.concept)
    since = svc.now()-timedelta(days=2)
    for s in db.execute(select(sessions).where(sessions.c.user_id==uid,sessions.c.finished>=since)):
        if s.report["answered"] and revision.local_day(s.finished,zone)==today:
            done |= {"revision:"+s.concept,"practice:"+s.concept} if s.concept else {"assessment:"+s.skill}
    for r in db.execute(select(quizzes.c.submitted,svc.Topic.skill).join(svc.Topic,svc.Topic.id==quizzes.c.milestone)
            .join(svc.Plan,svc.Plan.id==svc.Topic.plan_id).join(svc.Goal,svc.Goal.id==svc.Plan.goal_id)
            .where(svc.Goal.user_id==uid,quizzes.c.submitted>=since)):
        if revision.local_day(r.submitted,zone)==today:
            done.add("assessment:"+r.skill)
    ids = [i["task"] for i in row.items["list"] if "task" in i]
    done |= {f"task:{i}" for i in db.scalars(select(svc.Task.id).where(svc.Task.id.in_(ids),svc.Task.status=="completed"))}
    return done, postponed-done


def show(db, uid, row, today):
    done,postponed = completed(db,uid,row,today)
    items = [dict(i,done=i["key"] in done) for i in row.items["list"] if i["key"] not in postponed]
    return dict(day=row.day,minutes=row.minutes,rest=row.rest,items=items,notes=row.items["notes"],plan=row.plan,
        planned=sum(i["minutes"] for i in items),finished=sum(i["minutes"] for i in items if i["done"]))


def today_plan(db, uid, gid, minutes=None, rebuild=False):
    goal = svc.owned(db,uid,gid)
    if goal.archived_at:
        raise HTTPException(409,"Archived goals are read-only")
    plan = svc.latest(db,gid)
    if not plan:
        raise HTTPException(409,"Generate a roadmap first")
    evidence.lock(db,uid)
    today = revision.today(db,uid)
    find = select(table).where(table.c.goal==gid,table.c.day==today)
    row = db.execute(find).first()
    if row and row.plan==plan.id and not rebuild and minutes is None:
        return show(db,uid,row,today)
    data = inputs(db,uid,goal,plan,today)
    anchor = date.fromisoformat(plan.snapshot["timing"]["start"])
    rest = minutes is None and not (row and not row.rest) and not replan.study_day(anchor,today,plan.snapshot["goal"]["days"])
    budget = minutes or (row.minutes if row and not row.rest else int(goal.settings["hours"]*60))
    kept = []
    if row:
        finished,_ = completed(db,uid,row,today)
        kept = [i for i in row.items["list"] if i["key"] in finished]
    if rest:
        budget = min(20,10*len(data["revisions"]))
        data.update(tasks=[],weak=[],checks=[],mistakes=0)
    keys = {i["key"] for i in kept}
    data["revisions"] = [r for r in data["revisions"] if "revision:"+r["concept"] not in keys]
    data["weak"] = [w for w in data["weak"] if "practice:"+w["concept"] not in keys]
    data["checks"] = [c for c in data["checks"] if "assessment:"+c["topic"] not in keys]
    data["mistakes"] = 0 if "mistakes" in keys else data["mistakes"]
    items,notes = allocate(max(0,budget-sum(i["minutes"] for i in kept)),**data)
    if rest:
        notes = ["This is a rest day in your weekly rhythm."+(" Only due revisions are listed." if items else "")]
    values = dict(plan=plan.id,minutes=budget,rest=rest,items=dict(list=kept+items,notes=notes),updated=svc.now())
    db.execute(insert(table).values(goal=gid,day=today,done=row.done if row else [],**values)
               .on_conflict_do_update(index_elements=[table.c.goal,table.c.day],set_=values))
    row = db.execute(find).first()
    db.commit()
    return show(db,uid,row,today)


def mark(db, uid, gid, done):
    """Mistake review has no other record, so the candidate marks it."""
    svc.owned(db,uid,gid)
    evidence.lock(db,uid)
    today = revision.today(db,uid)
    where = (table.c.goal==gid,table.c.day==today)
    row = db.execute(select(table).where(*where)).first()
    if not row or all(i["key"]!="mistakes" for i in row.items["list"]):
        raise HTTPException(404,"No mistake review in today's plan")
    db.execute(update(table).where(*where).values(done=["mistakes"] if done else [],updated=svc.now()))
    row = db.execute(select(table).where(*where)).first()
    db.commit()
    return show(db,uid,row,today)

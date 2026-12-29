"""Private roadmap quizzes. All grading uses the stored snapshot."""
from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from app.models import knowledge_attempts as a
from app.services import roadmap as svc, knowledge_bank as bank, code_executor, evidence, revision
from app.services.coding_tests import compute_problem_score

WEIGHT = {"Beginner":.7, "Intermediate":.85, "Advanced":1.0}


def context(db,uid,gid,pid,name,task=None):
    svc.owned(db,uid,gid)
    plan = db.query(svc.Plan).filter_by(id=pid,goal_id=gid).first()
    topic = db.query(svc.Topic).filter_by(plan_id=pid,skill=name).first()
    if not plan or not topic:
        raise HTTPException(404,"Topic not found")
    session = None
    if task is not None:
        session = db.query(svc.Task).filter_by(id=task,milestone_id=topic.id).first()
        if not session:
            raise HTTPException(404,"Session not found")
    return plan,topic,session


def public(row):
    items = []
    for q in row.paper["items"]:
        item = dict(kind=q["kind"],prompt=q["prompt"],options=q.get("options"))
        if "problem" in q:
            item["problem"] = {k:q["problem"][k] for k in
                               ("input_format","output_format","constraints","sample_cases")}
        items.append(item)
    return dict(id=row.id,task=row.task,difficulty=row.difficulty,items=items,
                general=row.paper["general"],generated=row.paper["generated"])


def previous(db,gid,name):
    return db.execute(select(a).join(svc.Topic,svc.Topic.id==a.c.milestone)
                      .join(svc.Plan,svc.Plan.id==svc.Topic.plan_id)
                      .where(svc.Plan.goal_id==gid,svc.Topic.skill==name,a.c.submitted.is_not(None))
                      .order_by(a.c.submitted.desc(),a.c.id.desc())).all()


def history(db,uid,gid,pid,name):
    plan,topic,_ = context(db,uid,gid,pid,name)
    rows = previous(db,gid,name)
    active = db.execute(select(a).where(a.c.milestone==topic.id,a.c.submitted.is_(None))).first()
    recent = [r for r in rows if not r.paper["general"]][:5]
    mastery = round(sum(r.report["score"]*WEIGHT[r.difficulty] for r in recent)/len(recent),1) if recent else None
    return dict(active=public(active) if active else None, mastery=mastery,
                suggested={"Experienced":"Advanced"}.get(plan.snapshot["goal"]["level"],plan.snapshot["goal"]["level"]),
                history=[dict(id=r.id,difficulty=r.difficulty,date=r.submitted,**r.report,
                              change=r.report["score"]-rows[i+1].report["score"] if i+1<len(rows) else None)
                         for i,r in enumerate(rows)])


def start(db,uid,gid,pid,data):
    plan,topic,task = context(db,uid,gid,pid,data.topic,data.task)
    active = select(a).where(a.c.milestone==topic.id,a.c.submitted.is_(None))
    row = db.execute(active).first()
    if row:
        return public(row)
    rows = previous(db,gid,data.topic)
    paper = bank.create(db,topic,plan,task,data.difficulty,rows)
    svc.owned(db,uid,gid,True)
    if svc.latest(db,gid).id!=pid:
        raise HTTPException(409,"Use the current plan")
    row = db.execute(insert(a).values(milestone=topic.id,task=data.task,difficulty=data.difficulty,
                                      paper=paper).on_conflict_do_nothing().returning(*a.c)).first()
    result = public(row or db.execute(active).one())
    db.commit()
    return result


def owned(db,uid,rid,lock=False):
    stmt = (select(a,svc.Topic.skill).join(svc.Topic,svc.Topic.id==a.c.milestone)
            .join(svc.Plan,svc.Plan.id==svc.Topic.plan_id).join(svc.Goal,svc.Goal.id==svc.Plan.goal_id)
            .where(a.c.id==rid,svc.Goal.user_id==uid))
    row = db.execute(stmt.with_for_update(of=a) if lock else stmt).first()
    if not row:
        raise HTTPException(404,"Attempt not found")
    return row


def run(q,language,code,sample):
    p = q["problem"]
    tests = p["sample_cases"] + ([] if sample else p["hidden_cases"])
    try:
        result = code_executor.execute_code(language,code,tests)
    except ValueError:
        raise HTTPException(422,"Check the program length and language") from None
    except Exception:
        raise HTTPException(503,"The code runner is not available right now. Try again in a few minutes.") from None
    if result.error or (not result.compile_error and len(result.test_results)!=len(tests)):
        raise HTTPException(503,"The code runner is not available right now. Try again in a few minutes.")
    if sample:
        return dict(error=result.compile_stderr[:1000] if result.compile_error else "",
                    cases=[dict(status=r.status,output=r.stdout[:500],error=r.stderr[:300]) for r in result.test_results])
    passed = sum(r.passed for r in result.test_results)
    return compute_problem_score(passed,len(tests)), ("Compilation failed" if result.compile_error
            else f"{passed}/{len(tests)} cases passed")


def sample(db,uid,rid,data):
    row = owned(db,uid,rid)
    if row.submitted or "problem" not in row.paper["items"][-1]:
        raise HTTPException(409,"No active coding challenge")
    return run(row.paper["items"][-1],data.language,data.code,True)


def submit(db,uid,rid,data):
    row = owned(db,uid,rid,True)
    if row.submitted:
        return row.report
    review = []
    for q,value in zip(row.paper["items"],data.answers,strict=True):
        key = q.get("key")
        if "problem" in q:
            if value is not None:
                raise HTTPException(422,"Send code separately")
            score,remark = run(q,data.language,data.code,False) if data.code.strip() else (0,"Skipped")
            correct = "Python reference\n"+q["problem"]["reference"]
            given = data.language if data.code.strip() else "Skipped"
        else:
            options = q.get("options")
            if options and value is not None and not 0<=value<len(options):
                raise HTTPException(422,"Invalid choice")
            score = 100 if value==key else 0
            given = "Skipped" if value is None else (options[value] if options else str(value))
            correct = options[key] if options else str(key)
            if score:
                remark = "Correct"
            elif value is None:
                remark = "Unanswered"
            elif options:
                remark = f"Review {q['concept']}. Your choice differs from the expected approach."
            else:
                remark = f"Your result is {abs(value-key)} {'above' if value>key else 'below'} the expected value."
        review.append(dict(prompt=q["prompt"],kind=q["kind"],score=score,given=given,correct=correct,
                           concept=q["concept"],explanation=q["explanation"],analysis=remark))
    report = dict(topic=row.skill,score=round(sum(r["score"] for r in review)/len(review),1),
                  weak=list(dict.fromkeys(r["concept"] for r in review if r["score"]<100)),
                  review=review,sources=row.paper["sources"],general=row.paper["general"])
    done = db.execute(update(a).where(a.c.id==rid).values(submitted=svc.now(),answers=data.model_dump(),
                                                          report=report).returning(*a.c)).one()
    # Same transaction: the report, its evidence and the review schedule all save, or none do.
    rows,_ = evidence.from_quiz(uid,done)
    evidence.record(db,uid,rows)
    results = {}
    for r in rows:
        results.setdefault(r["concept"],[]).append(r["correct"])
    revision.absorb(db,uid,{c:sum(v)/len(v) for c,v in results.items()},"quiz",rid)
    db.commit()
    return report

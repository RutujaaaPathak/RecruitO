"""Adaptive practice. A transparent heuristic over exact BKT information gain.

choose() and finished() are pure, so every decision can be tested and explained.
"""
from collections import Counter
from datetime import timedelta
from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from app.concept_catalog_v1 import BY_KEY, SKILLS
from app.models import adaptive_tables
from app.services import bkt, concept_questions as local, evidence, knowledge_bank, revision, roadmap as svc

sessions, questions = adaptive_tables["sessions"], adaptive_tables["questions"]
EXPOSURE = timedelta(days=30)
GRACE = timedelta(seconds=5)
WEIGHTS = dict(information=.40,need=.20,coverage=.25,mistake=.15)


def ladder(asked, start):
    """Two right in a row move up one level, two wrong move down one."""
    level, run = start, 0
    for a in asked:
        run = max(1,run+1) if a["correct"] else min(-1,run-1)
        if abs(run)==2:
            level = min(2,max(0,level+(1 if run>0 else -1)))
            run = 0
    return level


def starting_level(p, answers, default):
    return default if not answers else 0 if p<.4 else 1 if p<.75 else 2


def struggling(asked):
    """The latest concept, if it was missed at least twice in its last three questions."""
    if not asked or asked[-1]["correct"]:
        return None
    concept = asked[-1]["concept"]
    results = [a["correct"] for a in asked if a["concept"]==concept][-3:]
    return concept if results.count(False)>=2 else None


def choose(pool, known, asked, seen, families, mistaken, default=0, params=None):
    """Return the best question and a record of why it was chosen.

    pool: tagged questions. known: concept -> (probability, answers).
    asked: this session in order. seen: recently served question hashes.
    families: recent count per template. mistaken: concepts with recent misses.
    """
    params = params or bkt.load()
    used = {a["question"] for a in asked}
    options = [q for q in pool if q["question"] not in used]
    if not options:
        return None, None
    start = asked[0]["level_index"] if asked else None
    level = ladder(asked,start) if asked else None
    counts = Counter(a["concept"] for a in asked)
    concepts = {q["concept"] for q in options}
    reason, target = "", None
    missed = struggling(asked)
    if missed:
        ready = [c for c in BY_KEY[missed]["requires"] if c in concepts and not counts[c]]
        if ready:
            concepts, target = set(ready), max(0,level-1)
            reason = f"Diagnostic. You missed {BY_KEY[missed]['name']} twice, so this checks its prerequisite."
    if not reason and len(concepts)>1 and len(asked)>1 and asked[-1]["concept"]==asked[-2]["concept"]:
        concepts.discard(asked[-1]["concept"])
    options = [q for q in options if q["concept"] in concepts]
    if asked:
        # Never jump more than one level between consecutive questions.
        near = [q for q in options if abs(bkt.LEVELS.index(q["level"])-asked[-1]["level_index"])<=1]
        options = near or options
    fresh = [q for q in options if q["question"] not in seen]
    repeated = not fresh
    options = fresh or options
    gains = [bkt.information(known[q["concept"]][0],*params.item(q["kind"],q["level"])) for q in options]
    best = max(gains) or 1
    ranked = []
    for q,gain in zip(options,gains):
        p,answers = known[q["concept"]]
        goal = target if target is not None else level if asked else starting_level(p,answers,default)
        parts = dict(information=gain/best,need=1-p,coverage=1/(1+counts[q["concept"]]),
                     mistake=float(q["concept"] in mistaken))
        score = sum(WEIGHTS[k]*v for k,v in parts.items())
        score -= .5*abs(bkt.LEVELS.index(q["level"])-goal)
        score -= .15*min(3,families[q["family"]]+sum(a["family"]==q["family"] for a in asked))
        score -= .05*(bool(asked) and asked[-1]["kind"]==q["kind"])
        ranked.append((-round(score,9),q["question"],q,gain,parts,goal))
    score,_,q,gain,parts,goal = min(ranked,key=lambda r:r[:2])
    if not reason:
        name = BY_KEY[q["concept"]]["name"]
        previous = asked[-1]["level_index"] if asked else None
        if asked and goal>previous:
            reason = "Harder. You answered two in a row correctly."
        elif asked and goal<previous:
            reason = "Easier. You missed two in a row."
        elif not counts[q["concept"]]:
            reason = f"{name} has not been checked in this session."
        elif parts["mistake"]:
            reason = f"You recently missed {name}."
        else:
            reason = f"This answer says the most about your {name} knowledge."
    if repeated:
        reason += " You have seen this question before, so it is practice only."
    return q, dict(reason=reason,score=-score,bits=round(gain,4),repeat=repeated,
                   parts={k:round(v,3) for k,v in parts.items()})


def finished(policy, asked, known, pool, params=None):
    """Return why to stop, or None."""
    params = params or bkt.load()
    if len(asked)>=policy["maximum"]:
        return "Question limit reached"
    concepts = {q["concept"] for q in pool}
    covered = {a["concept"] for a in asked if a["answered"]}
    if sum(a["answered"] for a in asked)<policy["minimum"] or concepts-covered:
        return None
    left = max((bkt.information(known[q["concept"]][0],*params.item(q["kind"],q["level"])) for q in pool),default=0)
    return "Estimates are stable. Another question would add little" if left<policy["precision"] else None


def history(db, sid):
    return db.execute(select(questions).where(questions.c.session==sid).order_by(questions.c.position)).all()


def as_asked(rows):
    return [dict(concept=r.concept,level_index=bkt.LEVELS.index(r.level),correct=r.correct,family=r.family,
                 question=r.question,kind=r.item["kind"],answered=r.answer is not None) for r in rows]


def bank(session):
    items = local.pool(session.skill,session.id)+session.extra
    return [q for q in items if not session.concept or q["concept"]==session.concept]


def serve(db, session, rows):
    pool = bank(session)
    concepts = sorted({q["concept"] for q in pool})
    known = evidence.beliefs(db,session.user_id,concepts)
    asked = as_asked(rows)
    reason = finished(session.policy,asked,known,pool)
    if reason:
        return finish(db,session,rows,reason)
    recent = db.execute(select(questions.c.question,questions.c.family).join(sessions,sessions.c.id==questions.c.session)
        .where(sessions.c.user_id==session.user_id,sessions.c.id!=session.id,questions.c.served>=svc.now()-EXPOSURE)).all()
    e = evidence.table
    answered = db.scalars(select(e.c.question).where(e.c.user_id==session.user_id,e.c.observed>=svc.now()-EXPOSURE,
                                                     e.c.concept.in_(concepts)))
    seen = {r.question for r in recent}|set(answered)
    mistaken = {c for c,s in evidence.summaries(db,session.user_id,[session.skill]).items() if s["missed"]}
    q,selection = choose(pool,known,asked,seen,Counter(r.family for r in recent),mistaken,session.policy["start"])
    if q is None:
        return finish(db,session,rows,"No unused questions left")
    db.execute(insert(questions).values(session=session.id,position=len(rows),concept=q["concept"],level=q["level"],
        family=q["family"],question=q["question"],item=q,selection=selection))


def finish(db, session, rows, reason):
    rows = [r for r in rows if r.answered]
    totals = {}
    for r in rows:
        totals.setdefault(r.concept,[]).append(bool(r.correct))
    # A skipped question counts against the review grade but is not knowledge evidence.
    revision.absorb(db,session.user_id,{c:sum(v)/len(v) for c,v in totals.items()},"adaptive",session.id)
    known = evidence.beliefs(db,session.user_id,list(totals)) if totals else {}
    before = session.policy["before"]
    report = dict(score=round(100*sum(bool(r.correct) for r in rows)/len(rows),1) if rows else None,
        answered=sum(r.answer is not None for r in rows),skipped=sum(r.answer is None for r in rows),
        concepts=[dict(concept=c,name=BY_KEY[c]["name"],correct=sum(v),answers=len(v),
                       before=round(before[c],4),after=round(known[c][0],4)) for c,v in totals.items()])
    db.execute(update(sessions).where(sessions.c.id==session.id).values(finished=svc.now(),stop=reason,report=report))


def owned(db, uid, sid, write=False):
    stmt = select(sessions).where(sessions.c.id==sid,sessions.c.user_id==uid)
    row = db.execute(stmt.with_for_update() if write else stmt).first()
    if not row:
        raise HTTPException(404,"Practice session not found")
    return row


def expire(db, session):
    """Close a session whose time ran out. An unanswered question stays unanswered."""
    if not session.finished and svc.now()>session.deadline+GRACE:
        finish(db,session,history(db,session.id),"Time limit reached")
        return True
    return False


def view(db, uid, sid):
    s = owned(db,uid,sid)
    rows = history(db,sid)
    def show(r, value):
        options = r.item["options"]
        return "Skipped" if value is None else options[value] if options else str(value)
    question = next((r for r in rows if not r.answered),None) if not s.finished else None
    return dict(id=s.id,goal=s.goal,skill=s.skill,purpose=s.purpose,concept=s.concept,started=s.started,deadline=s.deadline,
        now=svc.now(),maximum=s.policy["maximum"],finished=s.finished,stop=s.stop,report=s.report,
        ai=sum(q["source"]=="ai" for q in s.extra),
        question=dict(position=question.position,prompt=question.item["prompt"],options=question.item["options"],
            kind=question.item["kind"],level=question.level,concept=BY_KEY[question.concept]["name"],
            reason=question.selection["reason"],ai=question.item["source"]=="ai") if question else None,
        answers=[dict(position=r.position,prompt=r.item["prompt"],given=show(r,r.answer),expected=show(r,r.item["key"]),
            explanation=r.item["explanation"],correct=r.correct,level=r.level,concept=BY_KEY[r.concept]["name"],
            key=r.concept,reason=r.selection["reason"],repeat=r.selection["repeat"]) for r in rows if r.answered])


def start(db, uid, gid, data):
    goal = svc.owned(db,uid,gid)
    if data.topic not in SKILLS:
        raise HTTPException(422,"Adaptive practice needs a catalogue topic. Use the fixed quiz for this one.")
    if data.concept and BY_KEY.get(data.concept,{}).get("skill")!=data.topic:
        raise HTTPException(422,"This concept does not belong to the topic")
    purpose = "revision" if data.purpose=="revision" else "adaptive"
    if purpose=="revision" and not data.concept:
        raise HTTPException(422,"Choose a concept to revise")
    active = select(sessions).where(sessions.c.user_id==uid,sessions.c.skill==data.topic,sessions.c.finished.is_(None))
    extra, settings = [], goal.settings
    if purpose=="adaptive" and settings["ai"] and not db.execute(active).first():
        level = {"Experienced":"Advanced"}.get(settings["level"],settings["level"])
        # Call the provider before taking locks. Unmapped or invalid items are dropped.
        items,_ = knowledge_bank.generate(db,data.topic,settings,level,int(settings["hours"]*60))
        extra = local.from_ai(data.topic,level,[q for q in items if q])
    svc.owned(db,uid,gid,True)
    evidence.lock(db,uid)
    row = db.execute(active.with_for_update()).first()
    if row and not expire(db,row):
        if (row.purpose,row.concept)!=(purpose,data.concept):
            raise HTTPException(409,f"Finish or end your open {data.topic} session first.")
        db.commit()
        return view(db,uid,row.id)
    concepts = [data.concept] if data.concept else [r["key"] for r in SKILLS[data.topic]]
    maximum = data.questions or (4 if data.concept else 10)
    policy = dict(maximum=maximum,minimum=min(maximum,3 if data.concept else max(5,len(concepts))),precision=.1,
        minutes=data.minutes,start={"Beginner":0}.get(settings["level"],1),
        before={c:p for c,(p,_) in evidence.beliefs(db,uid,concepts).items()})
    now = svc.now()
    sid = db.scalar(insert(sessions).values(user_id=uid,goal=gid,skill=data.topic,concept=data.concept,purpose=purpose,
        policy=policy,extra=extra,started=now,deadline=now+timedelta(minutes=data.minutes)).returning(sessions.c.id))
    serve(db,owned(db,uid,sid),[])
    db.commit()
    return view(db,uid,sid)


def answer(db, uid, sid, position, value):
    session = owned(db,uid,sid,True)
    if session.finished or expire(db,session):
        db.commit()
        return view(db,uid,sid)
    rows = history(db,sid)
    row = next((r for r in rows if r.position==position),None)
    if not row:
        raise HTTPException(409,"This question is not open. Refresh the session.")
    if not row.answered:      # A repeated submission returns the stored outcome.
        options = row.item["options"]
        if value is not None and options and not 0<=value<len(options):
            raise HTTPException(422,"Invalid choice")
        now, correct = svc.now(), value is not None and value==row.item["key"]
        db.execute(update(questions).where(questions.c.session==sid,questions.c.position==position)
                   .values(answer=value,correct=correct,answered=now))
        if value is not None:
            evidence.record(db,uid,[dict(user_id=uid,concept=row.concept,source="adaptive",source_id=sid,item=position,
                correct=correct,kind=row.item["kind"],level=row.level,question=row.question,observed=now)])
        else:
            evidence.lock(db,uid)
        serve(db,session,history(db,sid))
    db.commit()
    return view(db,uid,sid)


def end(db, uid, sid):
    session = owned(db,uid,sid,True)
    if not session.finished:
        evidence.lock(db,uid)
        # The page also ends the session when its own timer runs out, up to a second early.
        late = svc.now()>=session.deadline-timedelta(seconds=1)
        finish(db,session,history(db,sid),"Time limit reached" if late else "Ended by you")
    db.commit()
    return view(db,uid,sid)


def overview(db, uid, gid):
    svc.owned(db,uid,gid)
    for row in db.execute(select(sessions).where(sessions.c.user_id==uid,sessions.c.finished.is_(None),
                          sessions.c.deadline<svc.now()-GRACE).with_for_update(skip_locked=True)).all():
        expire(db,row)
    db.commit()
    count = select(func.count()).where(questions.c.session==sessions.c.id,questions.c.answered.is_not(None)).scalar_subquery()
    rows = db.execute(select(sessions,count.label("answers")).where(sessions.c.user_id==uid)
                      .order_by(sessions.c.id.desc()).limit(40)).all()
    return [dict(id=r.id,skill=r.skill,purpose=r.purpose,concept=BY_KEY[r.concept]["name"] if r.concept else None,
                 started=r.started,finished=r.finished,stop=r.stop,score=r.report["score"] if r.report else None,
                 answers=r.answers) for r in rows]

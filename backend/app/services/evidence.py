"""Graded answers become immutable evidence. Knowledge states are a projection of it.

Everything derived (probabilities, history, strengths) can be recomputed from
learning_evidence, so a retry, a late backfill or new parameters cannot corrupt it.
"""
from collections import Counter, defaultdict
from datetime import timedelta
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from app.concept_catalog_v1 import BY_KEY, resolve
from app.models import adaptive_tables, knowledge_attempts as quizzes
from app.services import bkt, roadmap as svc
from app.services.concept_questions import digest

table, states = adaptive_tables["evidence"], adaptive_tables["states"]
REPEAT = timedelta(days=14)     # An answer key was shown. Seeing the same prompt again is recall of the key.
ENOUGH, WEAK, STRONG = 3, .5, .85


def lock(db, uid):
    """Serialize one candidate's learning updates. Held until commit or rollback."""
    db.execute(text("select pg_advisory_xact_lock(34, :uid)"),dict(uid=uid))


def from_quiz(uid, row):
    """Split a submitted Phase 3 attempt into eligible evidence and reasons for exclusion."""
    keep, excluded = [], Counter()
    given = row.answers["answers"]
    for i,(q,result) in enumerate(zip(row.paper["items"],row.report["review"])):
        kind = "coding" if "problem" in q else "choice" if q.get("options") else "numeric"
        concept = resolve(row.report["topic"],q["concept"])
        blank = not row.answers.get("code","").strip() if kind=="coding" else given[i] is None
        if row.paper["general"]:
            excluded["general practice"] += 1
        elif blank:
            excluded["unanswered"] += 1
        elif result["analysis"]=="Compilation failed":
            excluded["program did not compile"] += 1
        elif not concept:
            excluded["no catalogue concept"] += 1
        else:
            keep.append(dict(user_id=uid,concept=concept,source="quiz",source_id=row.id,item=i,
                correct=result["score"]==100,kind=kind,level=row.difficulty,question=digest(q["prompt"]),
                observed=row.submitted))
    return keep, excluded


def record(db, uid, rows):
    """Insert once, then refresh the affected states in the same transaction."""
    lock(db,uid)
    if not rows:
        return set()
    added = db.execute(insert(table).values(rows).on_conflict_do_nothing().returning(table.c.concept)).scalars().all()
    project(db,uid,set(added))
    return Counter(added)


def fetch(db, uid, concepts=None):
    stmt = select(table).where(table.c.user_id==uid)
    if concepts is not None:
        stmt = stmt.where(table.c.concept.in_(concepts))
    grouped = defaultdict(list)
    # A total order that does not depend on when a row was backfilled.
    for r in db.execute(stmt.order_by(table.c.observed,table.c.source,table.c.source_id,table.c.item)).mappings():
        grouped[r["concept"]].append(dict(r))
    return grouped


def trace(rows, params=None):
    """Replay one concept in time order, leaving out recently repeated prompts."""
    seen, used, repeats = {}, [], 0
    for r in rows:
        last = seen.get(r["question"])
        seen[r["question"]] = r["observed"]
        if last is not None and r["observed"]-last<REPEAT:
            repeats += 1
        else:
            used.append(r)
    p,steps = bkt.replay(used,params)
    return p,[dict(r,**s) for r,s in zip(used,steps)],repeats


def project(db, uid, concepts):
    params = bkt.load()
    grouped = fetch(db,uid,concepts)
    for concept,rows in grouped.items():
        p,steps,_ = trace(rows,params)
        values = dict(probability=p,answers=len(steps),correct=sum(s["correct"] for s in steps),
                      model=params.version,observed=rows[-1]["observed"],updated=svc.now())
        db.execute(insert(states).values(user_id=uid,concept=concept,**values).on_conflict_do_update(
            index_elements=[states.c.user_id,states.c.concept],set_=values))


def beliefs(db, uid, concepts):
    """Current probability per concept. The prior applies where nothing was observed."""
    params = bkt.load()
    query = select(states).where(states.c.user_id==uid,states.c.concept.in_(concepts))
    rows = db.execute(query).all()
    if any(r.model!=params.version for r in rows):
        lock(db,uid)
        project(db,uid,[r.concept for r in rows])
        rows = db.execute(query).all()
    found = {r.concept:(r.probability,r.answers) for r in rows}
    return {c:found.get(c,(params.prior,0)) for c in concepts}


def summarize(concept, rows, params=None):
    params = params or bkt.load()
    info = BY_KEY[concept]
    p,steps,repeats = trace(rows,params)
    n, right = len(steps), sum(s["correct"] for s in steps)
    levels = {l:dict(answers=0,correct=0) for l in bkt.LEVELS}
    for s in steps:
        levels[s["level"]]["answers"] += 1
        levels[s["level"]]["correct"] += s["correct"]
    recent = steps[-5:]
    missed = [s for s in recent if not s["correct"]]
    # One bad sitting is not a pattern. Require mistakes in separate attempts.
    recurring = len(missed)>=2 and len({(s["source"],s["source_id"]) for s in missed})>=2
    if n<ENOUGH:
        status = "Not enough evidence"
    elif p<WEAK or (recurring and p<STRONG):
        status = "Weak"
    elif p>=STRONG:
        status = "Strong"
    else:
        status = "Developing"
    half = n//2
    return dict(concept=concept,skill=info["skill"],name=info["name"],purpose=info["purpose"],
        requires=info["requires"],probability=round(p,4),answers=n,correct=right,
        accuracy=round(100*right/n,1) if n else None,levels={k:v for k,v in levels.items() if v["answers"]},
        repeats=repeats,recurring=recurring,missed=len(missed),recent=len(recent),status=status,
        change=round(p-steps[0]["after"],4) if n>1 else None,
        accuracy_change=round(100*(sum(s["correct"] for s in steps[-half:])-sum(s["correct"] for s in steps[:half]))/half,1)
            if n>=6 else None,
        last=rows[-1]["observed"] if rows else None,
        history=[dict(at=s["observed"],probability=round(s["after"],4),predicted=round(s["predicted"],4),
                      correct=s["correct"],level=s["level"]) for s in steps])


def summaries(db, uid, skills=None):
    """Every catalogue concept of the given skills, including unassessed ones."""
    concepts = [c for c,r in BY_KEY.items() if skills is None or r["skill"] in skills]
    grouped, params = fetch(db,uid,concepts), bkt.load()
    return {c:summarize(c,grouped.get(c,[]),params) for c in concepts if skills is not None or c in grouped}


def advice(item, everything):
    """Say what to revise and why, using recorded answers only."""
    n, wrong = item["answers"], item["answers"]-item["correct"]
    if item["status"]=="Not enough evidence":
        return f"{n} of {ENOUGH} answers needed before this can be judged. Take a short adaptive practice."
    if item["status"]=="Strong":
        return f"{item['correct']} of {n} correct. Keep it fresh with scheduled reviews."
    why = f"{wrong} of {n} answers were incorrect"
    if item["recurring"]:
        why += f", with misses in {item['missed']} of your last {item['recent']} across separate attempts"
    weak = [everything[c]["name"] for c in item["requires"] if everything.get(c,{}).get("status")=="Weak"]
    unknown = [everything[c]["name"] for c in item["requires"] if everything.get(c,{}).get("status")=="Not enough evidence"]
    step = f"Revise how to {item['purpose']}, then redo a practical exercise."
    if weak:
        step = f"Start with {', '.join(weak)}, a weak prerequisite. {step}"
    elif unknown:
        step = f"Check {', '.join(unknown)} first, because it comes before this and has too few answers to judge. {step}"
    return f"{why}. {step}"


def attempts(db, uid):
    return db.execute(select(quizzes).join(svc.Topic,svc.Topic.id==quizzes.c.milestone)
        .join(svc.Plan,svc.Plan.id==svc.Topic.plan_id).join(svc.Goal,svc.Goal.id==svc.Plan.goal_id)
        .where(svc.Goal.user_id==uid,quizzes.c.submitted.is_not(None))
        .order_by(quizzes.c.submitted,quizzes.c.id)).all()


def backfill(db, uid):
    """Replay submitted Phase 3 attempts. Running it twice changes nothing."""
    from app.services import revision
    lock(db,uid)
    done, excluded, rows = attempts(db,uid), Counter(), []
    for row in done:
        keep,skipped = from_quiz(uid,row)
        rows += keep
        excluded.update(skipped)
    added = record(db,uid,rows)
    revision.enrol(db,uid,set(added))
    db.commit()
    return dict(attempts=len(done),eligible=len(rows),added=sum(added.values()) if added else 0,excluded=dict(excluded))


def pending(db, uid):
    """Submitted attempts that have eligible answers but no evidence yet."""
    known = set(db.scalars(select(table.c.source_id).where(table.c.user_id==uid,table.c.source=="quiz").distinct()))
    return sum(1 for r in attempts(db,uid) if r.id not in known and from_quiz(uid,r)[0])


def wrong(uid, skills, since):
    return (table.c.user_id==uid,table.c.correct.is_(False),table.c.observed>=since,
        table.c.concept.in_([c for c,r in BY_KEY.items() if r["skill"] in skills]))


def missed(db, uid, skills, since):
    """How many recent answers were wrong. mistakes() lists only the latest ones."""
    return db.scalar(select(func.count()).select_from(table).where(*wrong(uid,skills,since)))


def mistakes(db, uid, skills, since):
    """The latest wrong answers with their stored explanations. Only finished items are read."""
    questions = adaptive_tables["questions"]
    rows = db.execute(select(table).where(*wrong(uid,skills,since))
        .order_by(table.c.observed.desc(),table.c.id.desc()).limit(10)).all()
    result = []
    for r in rows:
        base = dict(concept=r.concept,skill=BY_KEY[r.concept]["skill"],name=BY_KEY[r.concept]["name"],at=r.observed,level=r.level)
        if r.source=="quiz":
            item = db.scalar(select(quizzes.c.report).where(quizzes.c.id==r.source_id))["review"][r.item]
            result.append(dict(base,prompt=item["prompt"],given=item["given"],expected=item["correct"],explanation=item["explanation"]))
        else:
            q = db.execute(select(questions.c.item,questions.c.answer).where(
                questions.c.session==r.source_id,questions.c.position==r.item)).one()
            options = q.item["options"]
            show = lambda v: options[v] if options else str(v)
            result.append(dict(base,prompt=q.item["prompt"],given=show(q.answer),expected=show(q.item["key"]),
                               explanation=q.item["explanation"]))
    return result



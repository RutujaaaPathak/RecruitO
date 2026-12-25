"""Plan-scoped retrieval and candidate-owned resource progress."""
import math
import re
import time
from functools import lru_cache
from threading import Lock
from fastapi import HTTPException
from sqlalchemy import select, func, literal_column
from sqlalchemy.dialects.postgresql import insert
from app.models import learning_tables, resource_tables
from app.concept_catalog_v1 import BY_KEY, resolve
from app.learning_catalog_v1 import PRACTICE
from app.services import roadmap as svc, learning_sources as sources
from app.services import resume_retriever as rag, semantic_matcher

resources, links, picks, feedback, _ = learning_tables
details, context = resource_tables["details"], resource_tables["context"]
_lock = Lock()
_retry = 0


@lru_cache(maxsize=128)
def vectors(texts):
    global _retry
    with _lock:
        if time.monotonic() < _retry:
            raise ValueError
        values = rag.embed_texts(rag.get_model(), list(texts))
        if not values:
            _retry = time.monotonic()+300
            raise ValueError
        return values


def rank(rows, settings, topic, minutes, activity):
    level, mode = settings["level"], settings["format"]
    language = settings["language"].strip().lower()
    query = f"{topic} {level} {activity}"
    public_topic = topic if topic in sources.PUBLIC else "Practice"
    texts = [f"{public_topic} {r['title']} {r['kind']} {r['level']}" for r in rows]
    try:
        # Only public library descriptions are cached. Task text stays local.
        docs = vectors(tuple(texts))
        q = rag.embed_texts(rag.get_model(), [query])[0]
        similarities = [max(0, semantic_matcher._cosine(q, d) /
                            max(1e-12, math.hypot(*q)*math.hypot(*d))) for d in docs]
    except Exception:
        similarities = None
    words = set(re.findall(r"[\w+#]+", query.lower()))
    for i,r in enumerate(rows):
        terms = set(re.findall(r"[\w+#]+", texts[i].lower()))
        keyword = len(words & terms) / max(1, len(terms))
        semantic = similarities[i] if similarities else keyword
        fmt = ("Video" if r["kind"] in ("Video","Playlist") else
               "Hands-on" if r["kind"]=="Exercise" else "Reading")
        native = r["language"].lower()==language
        fit = min(1, minutes/r["minutes"])
        score = (.21*semantic + .12*keyword + .13*r["quality"] + .13*(level==r["level"])
                 + .15*(mode in (fmt,"Mixed")) + .16*native + .1*fit)
        if r["source"]=="Curated":
            score += .10
        if r["cost"]==settings["cost"]:
            score += .04
        if r["kind"]=="Exercise" and re.search("practice|challenge|without notes|build",activity,re.I):
            score += .10
        r["score"] = round(score,6)
        r["reason"] = (f"{fmt} practice for {topic}. "
                       + ("Matches your level. " if level==r["level"] else "")
                       + ("Matches your format. " if mode==fmt else "")
                       + ("" if native else "Alternative language or language unknown. ")
                       + (f"Start with {minutes} minutes." if fit<1 else "Fits this study block."))
    rows.sort(key=lambda r:(-r["score"],r["key"]))
    return similarities is not None


def origin(r):
    return {"Curated":"curated","YouTube":"youtube"}.get(r["source"],"recruito")


def present(r, rid, topic, target, progress, reason, facts=None, tip=None, focus=None):
    exercise, concept = PRACTICE.get(r["key"]), BY_KEY.get(focus)
    subject = f"{concept['name']} ({topic})" if concept else topic
    goal = concept["purpose"][0].upper()+concept["purpose"][1:] if concept else target
    return dict(id=rid, topic=topic, reason=reason, facts=facts or [reason], tip=tip,
                concept=concept["name"] if concept else None, origin=origin(r),
                exercise=exercise[3].format(topic=subject,target=goal) if exercise else None,
                checked=str(r["checked"]) if r["checked"] else None,
                **{k:r[k] for k in ("title","kind","url","level","language","minutes","cost","source",
                                    "provider","part","seconds")},
                bookmarked=bool(progress.get("bookmarked")), completed=bool(progress.get("completed")),
                rating=progress.get("rating"))


def discover(db, name, language, concept, rows):
    """Add live search results. Without a key, or on failure, the reviewed library stands alone."""
    subject = BY_KEY[concept]["name"] if concept else None
    hits = sources.cached(db, f"youtube:{name}:{language}"+(":"+concept if concept else ""),
                          lambda:sources.youtube(name,language,subject), 24)
    for hit in sorted(hits,key=lambda h:h["key"]):
        if hit["key"] in rows:
            continue
        values = {k:v for k,v in hit.items() if k not in ("provider","seconds")}
        db.execute(insert(resources).values(**values).on_conflict_do_update(
            index_elements=[resources.c.key],set_=dict(title=hit["title"],language=hit["language"],minutes=hit["minutes"]),
            where=resources.c.source=="YouTube"))
        facts = dict(provider=hit.get("provider"),seconds=hit.get("seconds"))
        row = db.execute(select(resources).where(resources.c.key==hit["key"])).mappings().one()
        if row["source"]=="YouTube":
            db.execute(insert(details).values(resource=hit["key"],**facts).on_conflict_do_update(
                index_elements=[details.c.resource],set_=facts))
        rows[hit["key"]] = dict(row)


def recommend(db, uid, gid, pid, data):
    from app.services import resource_match as match     # The question bank imports this module first.
    svc.owned(db,uid,gid)
    plan = db.query(svc.Plan).filter_by(goal_id=gid,id=pid).first()
    topic = db.query(svc.Topic).filter_by(plan_id=pid,skill=data.topic).first()
    if not plan or not topic:
        raise HTTPException(404,"Topic not found")
    settings = plan.snapshot["goal"]
    minutes = int(settings["hours"]*60)
    activity = topic.detail["objective"]
    if data.task:
        tasks = db.query(svc.Task).filter_by(milestone_id=topic.id)
        task = tasks.filter_by(id=data.task).first()
        if not task:
            raise HTTPException(404,"Task not found")
        minutes = task.minutes
        activity = svc.activity(topic.detail,task.step,tasks.count(),settings)
    name = topic.skill
    # Catalogue wording only. A candidate's own objective text never chooses a concept.
    wording = " ".join((topic.detail["objective"],topic.detail["target"],"" if name in ("Portfolio project","Interview preparation") else activity))
    missed = []
    if data.concept:
        concept = BY_KEY.get(data.concept)
        if not concept or concept["skill"]!=name:
            raise HTTPException(404,"Concept not found in this topic")
        activity = f"Practice {concept['name']} to {concept['purpose']}. "+activity
    if data.attempt:
        from app.models import knowledge_attempts as attempts
        report = db.scalar(select(attempts.c.report).join(svc.Topic,svc.Topic.id==attempts.c.milestone)
                           .join(svc.Plan,svc.Plan.id==svc.Topic.plan_id)
                           .where(svc.Plan.goal_id==gid,svc.Topic.skill==name,attempts.c.id==data.attempt,
                                  attempts.c.submitted.is_not(None)))
        if not report:
            raise HTTPException(404,"Submitted quiz not found")
        if report["weak"]:
            activity = "Practice these concepts from your quiz: "+", ".join(report["weak"])+". "+activity
        missed = [c for c in dict.fromkeys(resolve(name,label) for label in report["weak"]) if c]
    learner = match.Learner(db,uid,name,data.concept,missed,wording)
    ids = select(links.c.resource).where(links.c.topic==name)
    stmt = select(resources).where(resources.c.key.in_(ids) | resources.c.key.in_(list(PRACTICE)))
    rows = {r.key:dict(r) for r in db.execute(stmt.order_by(resources.c.key)).mappings()}
    if name in sources.PUBLIC:
        lang = sources.LANG.get(settings["language"].strip().lower(),"en")
        discover(db,name,lang,data.concept or next(iter(missed),None),rows)
    known = {r.resource:r for r in db.execute(select(details).where(details.c.resource.in_(list(rows))))}
    concepts = match.tags(db,list(rows))
    for k,r in rows.items():
        r.update({f:getattr(known.get(k),f,None) for f in ("provider","part","seconds","checked")})
        r["concepts"] = [c for c in concepts.get(k,[]) if BY_KEY[c]["skill"]==name]
        if r["source"]=="YouTube" and not r["concepts"]:
            r["concepts"] = [c for c in [resolve(name,r["title"])] if c]    # Only when the title names one concept.
    pool = [r for r in rows.values() if settings["cost"]!="Free" or r["cost"]=="Free"]
    counts = {g:sum(match.group(r["kind"])==g for r in pool) for g in match.KINDS}
    if data.kind:
        pool = [r for r in pool if match.group(r["kind"])==data.kind]
    semantic = rank(pool,dict(settings,level=learner.level(settings["level"])),name,minutes,activity) if pool else False
    states = {r.resource:r for r in db.execute(select(feedback).where(
        feedback.c.user_id==uid,feedback.c.topic==name)).mappings()}
    for r in pool:
        learner.adjust(r,states.get(r["key"],{}))
    pool = match.arrange(pool,settings["format"]=="Mixed" and not data.kind,not learner.opened)
    start = data.page*3
    if data.seen or data.explain:
        # Marking an item complete reorders the list, so refer to what was shown instead of a position.
        chosen = set(db.scalars(select(picks.c.resource).where(
            picks.c.id.in_(data.explain or data.seen),picks.c.milestone==topic.id)))
        pool, start = [r for r in pool if (r["key"] in chosen)==bool(data.explain)], 0
    selected = pool[start:start+3]
    for r in selected:
        r["facts"] = learner.facts(r,settings,minutes,states.get(r["key"],{}))
    notes = sources.explain(db,name,settings,selected) if data.explain else {}
    result = {}
    for r in sorted(selected,key=lambda row:row["key"]):
        reason = " ".join(r["facts"])
        values = dict(reason=reason,score=r["score"],updated=svc.now())
        stmt = insert(picks).values(milestone=topic.id, task=data.task, resource=r["key"], **values)
        rid = db.scalar(stmt.on_conflict_do_update(index_elements=[
            picks.c.milestone,func.coalesce(picks.c.task,literal_column("0")),picks.c.resource],
            set_=values).returning(picks.c.id))
        last = db.execute(select(context).where(context.c.recommendation==rid)).first()
        # Earlier AI wording stays only while the evidence it described is unchanged.
        tip = notes.get(r["key"]) or (last.tip if last and last.facts==r["facts"] else None)
        why = dict(concept=r["focus"],facts=r["facts"],tip=tip)
        db.execute(insert(context).values(recommendation=rid,**why).on_conflict_do_update(
            index_elements=[context.c.recommendation],set_=why))
        result[r["key"]] = present(r,rid,name,topic.detail["target"],states.get(r["key"],{}),reason,r["facts"],tip,r["focus"])
    db.commit()
    focus = BY_KEY[learner.focus]["name"] if learner.focus else None
    return dict(items=[result[r["key"]] for r in selected], more=len(pool)>start+3, semantic=semantic,
                activity=activity, focus=focus, counts=counts, ai=bool(settings["ai"]) and name in sources.PUBLIC,
                explained=len(notes) if data.explain else None, discovery=sources.configured())


def save(db,uid,rid,changes):
    stmt = (select(picks.c.resource,svc.Topic.skill).select_from(picks)
            .join(svc.Topic,svc.Topic.id==picks.c.milestone)
            .join(svc.Plan,svc.Plan.id==svc.Topic.plan_id).join(svc.Goal,svc.Goal.id==svc.Plan.goal_id)
            .where(picks.c.id==rid,svc.Goal.user_id==uid))
    row = db.execute(stmt).first()
    if not row:
        raise HTTPException(404,"Recommendation not found")
    values = dict(recommendation=rid,**changes)
    db.execute(insert(feedback).values(user_id=uid,topic=row.skill,resource=row.resource,**values)
               .on_conflict_do_update(index_elements=list(feedback.primary_key),set_=values))
    db.commit()
    return {"saved":True}


def saved(db,uid):
    stmt = (select(resources,feedback.c.topic,feedback.c.recommendation,feedback.c.bookmarked,
                   feedback.c.completed,feedback.c.rating,picks.c.reason,svc.Topic.detail,
                   details.c.provider,details.c.part,details.c.seconds,details.c.checked,
                   context.c.concept,context.c.facts,context.c.tip)
            .select_from(feedback.join(resources).join(picks,picks.c.id==feedback.c.recommendation)
                         .outerjoin(details,details.c.resource==resources.c.key)
                         .outerjoin(context,context.c.recommendation==picks.c.id))
            .join(svc.Topic,svc.Topic.id==picks.c.milestone)
            .where(feedback.c.user_id==uid,feedback.c.bookmarked.is_(True))
            .order_by(feedback.c.topic,resources.c.title))
    return [present(r,r.recommendation,r.topic,r.detail["target"],r,r.reason,r.facts,r.tip,r.concept)
            for r in db.execute(stmt).mappings()]

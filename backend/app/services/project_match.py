"""Transparent project recommendations. Every factor is computed here and shown to the candidate."""
from datetime import date
import json
import re

from fastapi import HTTPException
from sqlalchemy import func, insert, select, update

from app.models import project_tables as T
from app.services import evidence, resume_retriever, roadmap as svc
from app.services.ai.provider import build_company_provider
from app.services.roadmap_analysis import key

WEIGHTS = dict(relevance=.25,gaps=.25,readiness=.2,learning=.1,similarity=.1,time=.1)
LABELS = dict(relevance="Career relevance",gaps="Skill gaps covered",readiness="Your readiness",learning="Level and new skills",
              similarity="Match with your objective",time="Fits your available time")
RANKS = ("Beginner","Intermediate","Advanced")
READY = .4
STATUS = {"Verified":.85,"Partially Verified":.65,"Unverified":.35}
_vectors = {}


def catalogue(db):
    """The curated library with role and skill links."""
    rows = {r.key:dict(r._mapping,roles=[],requires=[],develops=[]) for r in db.execute(select(T["catalog"]).order_by(T["catalog"].c.key))}
    for r in db.execute(select(T["catalog_roles"])):
        rows[r.project]["roles"].append(r.role)
    for r in db.execute(select(T["catalog_skills"]).order_by(T["catalog_skills"].c.skill)):
        rows[r.project][r.kind].append(r.skill)
    return rows


def familiarity(db, user, names, facts, done=()):
    """How prepared the candidate looks per skill, from 0 to 1, with the reason. Not a knowledge estimate."""
    judged = {}
    for c in evidence.summaries(db,user.id,set(names)).values():
        if c["status"]!="Not enough evidence":
            judged.setdefault(c["skill"],[]).append(c["probability"])
    out = {}
    for n in names:
        fact = facts.get(key(n),{})
        if n in judged:
            p = sum(judged[n])/len(judged[n])
            out[n] = (p,f"estimated knowledge {round(100*p)}%")
        elif fact.get("sources"):
            out[n] = (STATUS.get(fact["status"],.45),f"practice evidence: {fact['status'].lower()}")
        elif n in done:
            out[n] = (.6,"roadmap study marked complete")
        elif fact.get("claims"):
            out[n] = (.5,"listed by you, not yet assessed")
        else:
            out[n] = (.15,"no evidence yet")
    return out


def words(text):
    return {w for w in re.findall(r"[a-z][a-z0-9+#.]{2,}",text.lower()) if w not in {"the","and","for","with","that","from","into","are","can","one","who"}}


def similarity(objective, items):
    """Cosine similarity with the shared local model, or word overlap if it is unavailable."""
    docs = {k:" ".join([i["title"],i["data"]["problem"],i["data"]["use"]," ".join(i["data"]["stack"])]) for k,i in items.items()}
    model = resume_retriever.get_model()
    if model is not None:
        missing = [k for k in docs if k not in _vectors]
        vectors = resume_retriever.embed_texts(model,[docs[k] for k in missing]+[objective])
        if vectors:
            _vectors.update(zip(missing,vectors))
            return {k:max(0.,1-resume_retriever._cosine_distance(vectors[-1],_vectors[k])) for k in docs}, "semantic"
    mine = words(objective)
    return {k:len(mine&words(d))/max(1,len(mine)) for k,d in docs.items()}, "keywords"


def score(item, learner):
    """Pure. Returns the parts, the weighted total and the unmet prerequisites."""
    known = lambda s: learner["known"].get(s,(.15,""))[0]
    weight = lambda s: learner["weights"].get(s,0)/5
    develops, requires = item["develops"], item["requires"]
    skills = develops+requires
    overlap = sum(weight(s) for s in skills)/len(skills)
    unmet = [s for s in requires if known(s)<READY]
    level = {"Beginner":0,"Intermediate":1,"Experienced":2}[learner["level"]]
    distance = RANKS.index(item["level"])-level
    fresh = sum(known(s)<.7 for s in develops)/len(develops)
    tools = {key(t) for t in item["data"]["stack"]+item["data"]["alternatives"]}|{key(s) for s in skills}
    wanted = [t for t in learner["technologies"] if key(t) in tools]
    text = min(1.,learner["similarity"].get(item["key"],0)/.6)
    parts = dict(relevance=1. if learner["role"] in item["roles"] else min(.8,overlap),
        gaps=min(1.,sum(weight(s)*(1-known(s)) for s in develops)/len(develops)/.7),
        readiness=sum(min(1.,known(s)/.6) for s in requires)/len(requires),
        learning=.5*(1 if distance==0 else .5 if abs(distance)==1 else 0)+.5*fresh,
        similarity=.5*text+.5*len(wanted)/len(learner["technologies"]) if learner["technologies"] else text,
        time=min(1.,learner["hours"]/item["hours"]) if learner["hours"]>0 else 0.)
    parts = {k:round(v,4) for k,v in parts.items()}
    total = round(sum(WEIGHTS[k]*v for k,v in parts.items()),4)
    # More than one step above the current level, or mostly unprepared, is a stretch.
    stretch = distance>1 or len(unmet)*2>len(requires) or distance==1 and len(unmet)*2>=len(requires)
    return dict(parts=parts,score=total,unmet=unmet,stretch=stretch,wanted=wanted)


def reasons(item, result, learner):
    known = learner["known"]
    lines = []
    if learner["role"] in item["roles"]:
        lines.append(f"It is {'an' if item['level'][0] in 'AI' else 'a'} {item['level'].lower()} project for {learner['role']}.")
    gaps = sorted((s for s in item["develops"] if learner["weights"].get(s) and known.get(s,(.15,""))[0]<.7),key=lambda s:(-learner["weights"][s],s))[:3]
    if gaps:
        lines.append("It builds skills your goal needs: "+", ".join(f"{s} ({known.get(s,(0,'no evidence yet'))[1]})" for s in gaps)+".")
    ready = [s for s in item["requires"] if s not in result["unmet"]]
    if ready:
        lines.append(f"You already have a base in {', '.join(ready)}.")
    if result["unmet"]:
        lines.append(f"{'This is a stretch. ' if result['stretch'] else ''}Learn {', '.join(result['unmet'])} first, because the early milestones depend on it.")
    if result["wanted"]:
        lines.append(f"It uses your preferred {', '.join(result['wanted'])}.")
    if learner["hours"]<item["hours"]:
        lines.append(f"It needs about {item['hours']} hours, and your plan leaves about {max(0,round(learner['hours']))} before your target date.")
    else:
        lines.append(f"Its estimated {item['hours']} hours fit before your target date.")
    return lines


def order(items, learner):
    """Best first. A stretch project loses a little rank and never leads while a ready one for the role exists."""
    pool = [(i,score(i,learner)) for i in items]
    out, families = [], {}
    while pool:
        pick = max(pool,key=lambda p:(not out and not p[1]["stretch"] and learner["role"] in p[0]["roles"],
            p[1]["score"]-.04*p[1]["stretch"]-.03*families.get(p[0]["family"],0),p[0]["key"]))
        pool.remove(pick)
        families[pick[0]["family"]] = families.get(pick[0]["family"],0)+1
        out.append(pick)
    return out


def learner(db, user, goal, items):
    info = svc.analyze(db,user,goal)
    plan = svc.latest(db,goal.id)
    weights = {t["name"]:t["importance"] for t in info["topics"]}
    done, left = set(), 0
    if plan:
        minutes = {}
        for topic,task in svc.rows(db,plan.id):
            minutes.setdefault(topic.skill,[]).append(task.status=="completed")
            if task.status!="completed" and topic.skill!="Portfolio project":
                left += task.minutes
        done = {s for s,v in minutes.items() if all(v)}
    names = {s for i in items.values() for s in i["requires"]+i["develops"]}
    s = goal.settings
    days = max(0,(date.fromisoformat(s["target"])-svc.now().date()).days+1)
    capacity = days*s["days"]/7*s["hours"]
    near,method = similarity(f"{goal.role}. {s['objective']}. {' '.join(s['technologies'])}",items)
    return dict(role=goal.role,level=s["level"],technologies=s["technologies"],weights=weights,similarity=near,method=method,
                hours=capacity-left/60 if capacity>left/60 else capacity*.25,known=familiarity(db,user,names,info["profile"]["skills"],done))


def enrich(goal, item):
    """Optional wording from the configured provider. Only catalogue text and the role leave."""
    if not goal.settings["ai"]:
        return None
    try:
        provider = build_company_provider()
        try:
            data = provider.generate_json([{"role":"system","content":'Return JSON {"twist":"..."}. In at most 60 words suggest one original angle that makes '
                "this portfolio project more specific for the role. Use only the supplied technologies. No numbers, links, dataset names or claims about the learner."},
                {"role":"user","content":json.dumps(dict(role=goal.role,project=item["title"],problem=item["data"]["problem"],stack=item["data"]["stack"]))}],
                temperature=.4,max_tokens=200)
        finally:
            provider.close()
        text = str(data["twist"]).strip()
        return text if 20<=len(text)<=600 and not re.search(r"https?:|www\.|\d",text) else None
    except Exception:
        return None         # Never log prompts or provider output.


def recommend(db, user, gid, fresh):
    goal = svc.owned(db,user.id,gid)
    p = T["picks"]
    evidence.lock(db,user.id)
    last = db.scalar(select(func.max(p.c.batch)).where(p.c.goal==gid)) or 0
    if last and not fresh:
        return listing(db,user,gid)
    items = catalogue(db)
    if not items:
        raise HTTPException(503,"The project library is empty. Run the pending database migration.")
    me = learner(db,user,goal,items)
    taken = set(db.scalars(select(T["projects"].c.catalog).where(T["projects"].c.user_id==user.id,T["projects"].c.catalog.is_not(None),
                                                                  T["projects"].c.status!="archived")))
    shown = db.execute(select(p.c.catalog,func.max(p.c.batch).label("b")).where(p.c.goal==gid).group_by(p.c.catalog)).all()
    ranked = [(i,r) for i,r in order(items.values(),me) if i["key"] not in taken and r["parts"]["relevance"]>=.2]
    seen = {r.catalog:r.b for r in shown}
    unseen = [x for x in ranked if x[0]["key"] not in seen]
    # Alternatives come from unseen projects until none is left, then the oldest suggestions return.
    chosen = (unseen+sorted((x for x in ranked if x[0]["key"] in seen),key=lambda x:seen[x[0]["key"]]))[:3]
    if not chosen:
        raise HTTPException(409,"Every matching project is already in your list. Archive one or create a custom project.")
    for n,(item,result) in enumerate(chosen,1):
        lines = reasons(item,result,me)
        db.execute(insert(p).values(user_id=user.id,goal=gid,catalog=item["key"],batch=last+1,rank=n,score=result["score"],parts=result["parts"],
            reasons=dict(lines=lines,unmet=result["unmet"],stretch=result["stretch"],method=me["method"],twist=None)))
    db.commit()
    first = db.execute(select(p).where(p.c.goal==gid,p.c.batch==last+1,p.c.rank==1)).first()
    if first and (twist := enrich(goal,items[first.catalog])):
        db.execute(update(p).where(p.c.id==first.id).values(reasons=dict(first.reasons,twist=twist)))
        db.commit()
    return listing(db,user,gid)


def listing(db, user, gid):
    svc.owned(db,user.id,gid)
    p = T["picks"]
    last = db.scalar(select(func.max(p.c.batch)).where(p.c.goal==gid,p.c.user_id==user.id))
    items = catalogue(db) if last else {}
    rows = db.execute(select(p).where(p.c.goal==gid,p.c.batch==last).order_by(p.c.rank)).all() if last else []
    mine = {r.catalog:r.id for r in db.execute(select(T["projects"].c.catalog,T["projects"].c.id).where(
        T["projects"].c.user_id==user.id,T["projects"].c.status!="archived"))}
    return dict(batch=last,weights=[dict(key=k,label=LABELS[k],weight=w) for k,w in WEIGHTS.items()],
        items=[dict(id=r.id,score=r.score,parts=r.parts,**r.reasons,project=mine.get(r.catalog),
                    **{k:v for k,v in items[r.catalog].items() if k!="roles"}) for r in rows])

"""Only the authenticated candidate's own practice is evidence for this planner."""
from collections import Counter, defaultdict
from datetime import date
import re

from sqlalchemy import select, func, or_
from app import models as m
from app.services.skill_verification import ALIASES, claims, summarize
from app.services.skill_evidence import practice
from app.services.skill_gap import analyze_skill_gap


def key(value):
    value = " ".join(value.casefold().split())
    return {"nodejs":"node.js","react.js":"react","rest apis":"rest api",
            "powerbi":"power bi","js":"javascript","py":"python",**ALIASES}.get(value,value)


def catalogue(db):
    roles, skills, edges, links = m.career_tables[:4]
    items = {r.name:dict(r._mapping, prerequisites=[]) for r in db.execute(select(skills))}
    for r in db.execute(select(edges).order_by(edges.c.requires)):
        items[r.skill]["prerequisites"].append(r.requires)
    paths = defaultdict(dict)
    for r in db.execute(select(links)):
        paths[r.role][r.skill] = r.importance
    return items, paths


def practice_results(db, uid):
    out = {}
    for label, model, field, factor, conditions in (
        ("Coding",m.CodingTest,"score",1,()),
        ("MCQ",m.McqAssessment,"percentage",1,()),
        ("Aptitude",m.AptitudeTest,"percentage",1,(m.AptitudeTest.practice_type=="aptitude",)),
        ("Technical quiz",m.AptitudeTest,"percentage",1,(m.AptitudeTest.practice_type=="technical",)),
        ("Interview",m.MockInterview,"overall_score",10,()),
        ("Video interview",m.VideoInterview,"overall_score",10,())):
        score = getattr(model,field)
        count, average = db.query(func.count(score),func.avg(score)).filter(
            model.user_id==uid,model.status=="completed",*conditions).one()
        if count:
            out[label] = dict(count=count,average=round(float(average)*factor,1))
    return out


def profile(db, user, names, settings):
    doc = db.query(m.Resume.parsed_text).filter(m.Resume.user_id==user.id).order_by(
        m.Resume.uploaded_at.desc(),m.Resume.id.desc()).limit(1).scalar()
    origins = defaultdict(set)
    for name, labels in claims(user.skills,doc).items():
        origins[key(name)].update(labels)
    for name in user.skills or []:
        if isinstance(name,str) and name.strip():
            origins[key(name)].add("Profile")
    if doc:
        for name in analyze_skill_gap(doc,list(names)).matched_skills:
            origins[key(name)].add("Resume")
    for name in settings.get("current",[]):
        origins[key(name)].add("Self-reported")
    for name in settings.get("excluded",[]):
        origins.pop(key(name),None)
    pool = defaultdict(list)
    practice(db,user.id,set(origins)|{key(n) for n in names},pool)
    evidence = {}
    for term in sorted(set(origins)|set(pool)):
        item = summarize(term,sorted(origins[term]),pool[term],date.today())
        sources = sorted({h["source"] for h in item["history"] if h["weight"]})
        evidence[term] = dict(claims=item["claims"],sources=sources,
            status=item["status"] if sources else "Unknown",suggestion=item["suggestion"])
    return dict(resume=bool(doc), skills=evidence, practice=practice_results(db,user.id))


def requirements(db, settings, items, paths):
    role = settings["role"]
    weights = dict(paths.get(role, paths["Custom"]))
    names = {key(s):s for s in items}
    query = db.query(m.Job.title,m.Job.skills).join(m.Company).filter(
        m.Company.approved.is_(True),m.Job.status=="open",
        or_(m.Job.deadline.is_(None),m.Job.deadline>=date.today()),
        m.Job.title.icontains(role,autoescape=True)).order_by(m.Job.id.desc()).limit(200)
    demand = Counter()
    sample = 0
    for title, tags in query:
        if not re.search(r"(?<!\w)"+re.escape(role)+r"(?!\w)",title,re.I):
            continue
        found = {names[key(t)] for t in tags or [] if isinstance(t,str) and key(t) in names}
        if found:
            sample += 1
            demand.update(found)
    if sample < 3:
        demand.clear()
    for n,count in demand.items():
        if count>=2 and 3*count>=sample:
            weights[n]=max(3,weights.get(n,0))
    for term in settings["technologies"]:
        n = names.get(key(term),term)
        if n not in items:
            items[n]=dict(name=n,category="Specialization",hours=8,difficulty="Foundation",
                description=f"Explore {n} for {role}.",target="Complete a working example",
                objective=f"Use {n} to solve a small {role} task and explain the trade-offs",prerequisites=[])
        weights[n]=max(4,weights.get(n,0))
    return weights,demand,sample


def gaps(items, weights, evidence, demand, sample, settings):
    results = evidence["practice"]
    reinforce = set()
    if results.get("Aptitude",{}).get("average",100)<60:
        weights["Quantitative reasoning"]=4
        reinforce.add("Quantitative reasoning")
    if any(results.get(k,{}).get("average",100)<60 for k in ("Interview","Video interview")):
        reinforce.add("Interview preparation")
    def include(name,level):
        if name not in items:
            raise ValueError("Unknown prerequisite")
        if weights.get(name,0)>=level:
            return
        weights[name]=level
        for dep in items[name]["prerequisites"]:
            include(dep,level)
    for name,w in list(weights.items()):
        for dep in items[name]["prerequisites"]:
            include(dep,1 if w==1 else 4)
    topics = {}
    for n,w in weights.items():
        item = items[n]
        fact = evidence["skills"].get(key(n),{})
        state = fact.get("status")
        if n in reinforce:
            item=dict(item,hours=item["hours"]+4)
            gap="Improve"
        elif w==1:
            gap="Optional advanced"
        elif state in ("Unverified","Partially Verified"):
            gap="Improve"
        elif state=="Verified":
            gap="Demonstrated"
        elif fact:
            gap="Verify"
        else:
            gap="Missing"
        why = f"For {settings['role']}, use {n} to {item['objective'][0].lower()+item['objective'][1:]}."
        if n in reinforce:
            why+=" Extra practice added because a relevant practice average is below 60%."
        elif fact.get("sources"):
            why+=" "+fact["suggestion"]
        topics[n] = dict(item,importance=w,gap=gap,reason=why,demand=demand[n],
                         fraction=demand[n]/sample if sample else 0)
    return topics

"""Explainable evidence policy. No embeddings, employer outcomes or ATS weights."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import re

from app.services import ranking
from app.services.resume_parser import extract_skills_from_text

VERSION = "skill-evidence-v1"
EXCLUDE = {"communication", "leadership", "project management", "teamwork",
           "problem solving", "analytical thinking", "collaboration"}
ALIASES = {"cpp":"c++", "c sharp":"c#", "golang":"go", "k8s":"kubernetes",
           "postgres":"postgresql", "nextjs":"next.js", "scikit learn":"scikit-learn",
           "dotnet":".net", "restful":"rest api"}


def skills(text):
    if not isinstance(text, str):
        return set()
    text = re.sub(r"\bnodejs\b", "node.js", text, flags=re.I)
    terms = set(extract_skills_from_text(text)) - EXCLUDE
    if "go" in terms and not re.search(r"\b(Go|GO|golang)\b", text) and text.strip().lower() != "go":
        terms.remove("go")
    if "r" in terms and not re.search(r"\bR\b", text) and text.strip().lower() != "r":
        terms.remove("r")
    return {ALIASES.get(t,t) for t in terms}


def listed(values):
    return {s for v in (values if isinstance(values,list) else []) for s in skills(v)}


def claims(profile, document, job=None):
    clean = ranking.qualification_text(document or "")
    profile_names, resume_names = listed(profile), skills(clean)
    names = profile_names | resume_names
    if job is not None:
        names &= listed(job.skills) or skills(job.description)
    facts = ranking.evidence(dict(resume=clean,skills=sorted(names),description="")) if names else {}
    projects = listed(facts.get("projects", [])) & resume_names
    return {name:[label for label,group in (("Profile",profile_names),("Resume",resume_names),
                  ("Self-reported project",projects)) if name in group] for name in sorted(names)}


@dataclass(frozen=True)
class Observation:
    kind: str
    attempt: int
    date: datetime
    task: str
    percent: float
    quality: float
    detail: str


def observe(pool, claimed, tags, kind, attempt, date, task, percent, quality, detail):
    # Never infer which of several named tools earned a question's mark.
    if len(tags) != 1 or not tags.intersection(claimed) or not date or not task:
        return
    if percent is None or not 0 <= percent <= 100:
        return
    digest = sha256(" ".join(task.casefold().split()).encode()).hexdigest()
    pool[next(iter(tags))].append(Observation(kind,attempt,date,digest,percent,quality,detail))


def summarize(name, origins, events, today):
    groups = defaultdict(list)
    seen = set()
    for event in sorted(events,key=lambda e:(e.date,e.attempt,e.task,e.quality,e.percent),reverse=True):
        age = (today-event.date.date()).days
        if age < 0:
            continue
        reason = ""
        if event.quality == 0:
            reason = event.detail
        elif event.task in seen:
            reason = "Repeated task, newer result counted"
        else:
            seen.add(event.task)
        groups[event.kind,event.attempt,event.date,reason].append(event)
    history = []
    for (kind,_,date,reason), items in groups.items():
        age = (today-date.date()).days
        mass = sum(i.quality for i in items)
        quality = mass/len(items)
        if kind=="Technical MCQ":
            quality *= min(1,len(items)/3)
        weight = 0 if reason else round(quality * 2**(-age/365), 4)
        performance = round(sum(i.percent*i.quality for i in items)/mass,2) if mass else None
        history.append(dict(source=kind,date=date.date().isoformat(),items=len(items),
                            detail=reason or ", ".join(sorted({i.detail for i in items})),
                            performance=performance,quality=round(quality,4),weight=weight,
                            age_days=age))
    active = [h for h in history if h["weight"]]
    total = sum(h["weight"] for h in active)
    mean = deviation = confidence = None
    recent = [h for h in active if h["age_days"]<=180]
    conflict = any(h["performance"]<50 for h in recent) and any(h["performance"]>=75 for h in recent)
    if total:
        mean = sum(h["performance"]*h["weight"] for h in active)/total
        deviation = sum(abs(h["performance"]-mean)*h["weight"] for h in active)/total
        confidence = round(max(0,mean-deviation/2)*min(1,total/1.6))
        if conflict:
            confidence = min(confidence,59)
    strong = [h for h in active if h["quality"]>=.75 and h["performance"]>=75 and h["age_days"]<=365]
    if not active:
        status = "Insufficient Evidence"
        advice = f"Complete a scored {name} exercise or a focused technical quiz."
    elif conflict:
        status = "Partially Verified" if confidence>=40 else "Unverified"
        advice = f"Recent {name} results disagree. Review the lower result and try a different task independently."
    elif confidence>=75 and len(strong)>=2 and any(h["age_days"]<=180 for h in strong):
        status = "Verified"
        advice = f"Maintain this evidence with a different {name} task and explain your trade-offs."
    elif confidence>=40 and mean>=60:
        status = "Partially Verified"
        advice = f"Add another independent {name} task or a quiz with at least three relevant answers."
    elif mean < 60:
        status = "Unverified"
        advice = f"Review {name} fundamentals and retry a new task after checking your errors."
    else:
        status = "Insufficient Evidence"
        advice = f"Add recent independent {name} results. Limited or assisted evidence carries less weight."
    return dict(skill=name,claims=origins,status=status,confidence=confidence,
                weighted_mean=round(mean,2) if total else None,
                deviation=round(deviation,2) if total else None,conflict=conflict,
                history=history,suggestion=advice)

"""Practical skill evidence, kept apart from quiz scores and knowledge estimates.

It extends the existing skill verification report instead of replacing it. That report
keeps its own scoring. This module adds dated, located records of practical work and
one classification per skill derived by the published rules in classify().
"""
from collections import defaultdict

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from app import models as m
from app.concept_catalog_v1 import SKILLS
from app.models import project_tables as T
from app.services import evidence, project_review
from app.services.capabilities import CAPABILITIES, label
from app.services.project_index import digest
from app.services.roadmap_analysis import key
from app.services.skill_evidence import report as assessed

E = T["skills"]
UNKNOWN = "Authorship is not established, because other people or a fork may have contributed. Explain this code in a viva to support it."
STATIC = "Static analysis shows that the code exists. It was not run, so correctness and results are not established."
RULES = [
    "Self-reported: you list the skill, and nothing else supports it.",
    "Detected: a library or language is used in code, without a meaningful implementation.",
    "Partially demonstrated: an implementation attributed to you, a submitted snippet or a partly successful viva.",
    "Demonstrated: an attributed implementation covered by tests, a strong viva, or two independent partial results.",
    "Assessment-supported: existing coding, quiz or interview results verify the skill fully or partly.",
    "Requires further verification: authorship is unknown, or practical and assessed results disagree.",
    "Insufficient evidence: activity exists, but none of the rules above applies.",
]


def put(db, uid, rows):
    for r in rows:
        db.execute(insert(E).values(user_id=uid,**r).on_conflict_do_nothing())


def from_repository(db, uid, repository, rows, shas):
    """Replace this repository's records. One record per skill, from its strongest file."""
    db.execute(delete(E).where(E.c.user_id==uid,E.c.repository==repository.id))
    rank = {"candidate":2,"sole":1,"unknown":0}
    best = {}
    for r in rows:
        if r["level"]<4:
            continue            # Mentions, declarations and unused imports are not evidence of skill.
        for skill in CAPABILITIES[r["capability"]][1]:
            old = best.get(skill)
            value = r["level"],rank[r["attribution"]]
            if old is None or value>(old["level"],rank[old["attribution"]]):
                best[skill] = r
    out = []
    for skill,r in best.items():
        known = r["attribution"]!="unknown"
        level = "Detected" if r["level"]==4 else "Requires further verification" if not known else "Demonstrated" if r["level"]==6 else "Partially demonstrated"
        out.append(dict(skill=skill,source="repository",project=repository.project,repository=repository.id,classification=level,path=r["path"],start=r["start"],
            end=r["end"],commit=r["commit"],method="Static code analysis",explanation=f"{label(r['capability'])}. {r['note']}",
            limitation=STATIC if known else UNKNOWN+" "+STATIC,
            # The same file in two repositories is one piece of evidence.
            digest=digest("code",skill,shas.get(r["path"],r["path"]))))
    put(db,uid,out)


def from_submission(db, uid, pid, sid, title, content):
    """Pasted code counts once, however often it is resubmitted."""
    found,_ = project_review.snippet_facts(content.get("snippet"),content.get("language","python"))
    best = {}
    for r in found:
        for skill in CAPABILITIES[r["capability"]][1]:
            if r["level"]>=4 and (skill not in best or r["level"]>best[skill]["level"]):
                best[skill] = r
    put(db,uid,[dict(skill=skill,source="submission",project=pid,submission=sid,classification="Partially demonstrated" if r["level"]>=5 else "Detected",
        start=r["start"],end=r["end"],method="Static analysis of a submitted snippet",explanation=f"{title}: {label(r['capability'])}. {r['note']}",
        limitation="The origin of a pasted snippet cannot be checked. "+STATIC,digest=digest("snippet",skill," ".join(content["snippet"].split())))
        for skill,r in best.items()])


def from_viva(db, uid, pid, vid, topics):
    """topics maps a capability to reference-checked marks out of ten."""
    db.execute(delete(E).where(E.c.viva==vid))
    grouped = defaultdict(list)
    for capability,marks in topics.items():
        for skill in CAPABILITIES.get(capability,("",()))[1]:
            grouped[skill] += marks
    out = []
    for skill,marks in grouped.items():
        mean = sum(marks)/len(marks)
        level = "Demonstrated" if mean>=7 and len(marks)>1 else "Partially demonstrated" if mean>=4 else "Requires further verification"
        out.append(dict(skill=skill,source="viva",project=pid,viva=vid,classification=level,method="Technical viva compared locally with reference points",
            explanation=f"{len(marks)} answer{'s' if len(marks)>1 else ''} averaged {mean:.1f} of 10.",
            limitation="Practice viva without identity checks. Correct answers worded very differently can be missed.",digest=digest("viva",skill,vid)))
    put(db,uid,out)


def units(rows):
    """Independent pieces of practical evidence. Two findings from one repository are one unit."""
    order = ["Requires further verification","Detected","Partially demonstrated","Demonstrated"]
    out = {}
    for r in rows:
        unit = (r["source"],r["repository"] or r["submission"] or r["viva"])
        if r["source"]=="viva":
            unit = ("viva",r["project"])        # Retries of one project's viva: the latest counts.
            if unit in out and out[unit]["viva"]>r["viva"]:
                continue
            out[unit] = r
        elif r["source"]=="submission":
            unit = ("submission",r["project"])
            if unit not in out or order.index(r["classification"])>order.index(out[unit]["classification"]):
                out[unit] = r
        else:
            out[unit] = r
    return list(out.values())


def classify(claimed, status, rows, active=False):
    """One label and the reason for it. The first rule that applies wins."""
    group = units(rows)
    levels = [r["classification"] for r in group]
    strong, partial = levels.count("Demonstrated"), levels.count("Partially demonstrated")
    passed = status in ("Verified","Partially Verified")
    viva_failed = any(r["source"]=="viva" and r["classification"]=="Requires further verification" for r in group)
    if (strong or partial) and (status=="Unverified" or viva_failed):
        return "Requires further verification","Practical work and "+("viva answers" if viva_failed else "assessment results")+" disagree. Review the lower result and try again."
    if passed:
        extra = f" {strong+partial} independent practical result{'s' if strong+partial>1 else ''} support it too." if strong+partial else " Practical evidence is optional."
        return "Assessment-supported",f"Your assessments are {status.lower()}."+extra
    if strong or partial>=2:
        return "Demonstrated","A tested, attributed implementation or strong viva shows it." if strong else f"{partial} independent partial results show it."
    if partial:
        return "Partially demonstrated","One practical result shows it. A viva, tests or an assessment would strengthen it."
    if "Requires further verification" in levels:
        return "Requires further verification",next(r["limitation"].split(" Static")[0] if r["source"]=="repository" else r["explanation"] for r in group if r["classification"]=="Requires further verification")
    if "Detected" in levels:
        return "Detected","It appears in your code, but no meaningful implementation was found."
    if claimed:
        return "Self-reported","You list this skill. An assessment, a project submission or a viva can support it."
    return "Insufficient evidence","There is learning activity but no practical or assessed result yet." if active else "Nothing supports this skill yet."


def report(db, user, project=None):
    """Combine sources by reference. Nothing from one source changes another source's figures."""
    from app.services.resume_versions import active_text
    doc = active_text(db,user.id)
    existing = {key(s["skill"]):s for s in assessed(db,user,doc)["skills"]}
    grouped = defaultdict(list)
    names, repos = {}, {r.id:r.name for r in db.execute(select(T["repositories"].c.id,T["repositories"].c.name).where(T["repositories"].c.user_id==user.id))}
    titles = {p.id:p.title for p in db.execute(select(T["projects"].c.id,T["projects"].c.title).where(T["projects"].c.user_id==user.id))}
    for r in db.execute(select(E).where(E.c.user_id==user.id).order_by(E.c.observed.desc(),E.c.id.desc())).mappings():
        grouped[key(r["skill"])].append(dict(r))
        names[key(r["skill"])] = r["skill"]
    states = m.adaptive_tables["states"]
    studied = defaultdict(list)
    for s in evidence.summaries(db,user.id,{names.get(k,k) for k in grouped}|{n for n in SKILLS if key(n) in existing}).values():
        if s["answers"]:
            studied[key(s["skill"])].append(s)
    for skill in {m_["skill"] for v in studied.values() for m_ in v}:
        names.setdefault(key(skill),skill)
    out = []
    for k in sorted(set(existing)|set(grouped)|set(studied)):
        old, rows = existing.get(k,{}), grouped[k]
        if project and not any(r["project"]==project for r in rows):
            continue
        claims = old.get("claims",[])
        sources = sorted({h["source"] for h in old.get("history",[]) if h["weight"]})
        state,why = classify(bool(claims),old.get("status") if sources else None,rows,bool(studied[k]))
        judged = [s for s in studied[k] if s["status"]!="Not enough evidence"]
        out.append(dict(skill=names.get(k) or old["skill"],classification=state,reason=why,claims=claims,
            assessment=dict(status=old["status"],sources=sources) if sources else None,
            knowledge=dict(probability=round(sum(s["probability"] for s in judged)/len(judged),4),concepts=len(judged)) if judged else None,
            independent=len(units(rows)),evidence=[dict(id=r["id"],source=r["source"],classification=r["classification"],project=titles.get(r["project"]),
                repository=repos.get(r["repository"]),path=r["path"],start=r["start"],end=r["end"],commit=r["commit"],method=r["method"],
                observed=r["observed"],explanation=r["explanation"],limitation=r["limitation"]) for r in rows]))
    return dict(rules=RULES,private=True,skills=out)

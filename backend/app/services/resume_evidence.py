"""What a candidate may put in a resume: their own records, each with its source.

    checked      code or submissions that RecruitO analysed and could attribute to them
    unconfirmed  found in a repository, but authorship is not established
    stated       a result or detail the candidate entered and confirmed
"""
from sqlalchemy import delete, insert, select

from fastapi import HTTPException

from app import models as m
from app.models import project_tables as P, resume_tables as T
from app.services import practical_evidence, project_report, resume_structure as structure, resume_terms as terms
from app.services.roadmap_analysis import key

F, C = T["facts"], P["projects"]
PROVEN = ("Demonstrated","Assessment-supported")


def facts(db, uid, project=None):
    query = select(F).where(F.c.user_id==uid).order_by(F.c.id)
    if project:
        query = query.where(F.c.project==project)
    return [dict(id=r.id,project=r.project,text=r.text) for r in db.execute(query)]


def add_fact(db, uid, text, project=None):
    if project and not db.scalar(select(C.c.id).where(C.c.id==project,C.c.user_id==uid)):
        raise HTTPException(404,"Project not found")
    known = next((f for f in facts(db,uid,project) if f["text"]==text and f["project"]==project),None)
    if known:
        return known["id"]
    if len(facts(db,uid))>=200:
        raise HTTPException(409,"You have saved 200 details. Remove one first.")
    return db.execute(insert(F).values(user_id=uid,project=project,text=text).returning(F.c.id)).scalar()


def remove_fact(db, uid, fid):
    if not db.execute(delete(F).where(F.c.id==fid,F.c.user_id==uid)).rowcount:
        raise HTTPException(404,"Saved detail not found")


def project(db, uid, p):
    """One RecruitO project as resume material."""
    data = project_report.portfolio(db,uid,p)
    by = {s["key"]:s["items"] for s in data["sections"]}
    statements = [dict(text=i["text"],state="checked" if i["status"]=="evidenced" else "unconfirmed",source=i["evidence"] or "Project record")
                  for i in by.get("bullets",[]) if i["status"]!="planned"]
    used = [i["text"] for i in by.get("stack",[]) if i["status"]=="evidenced"]
    stack = [t.strip() for line in used for t in line.split(": ",1)[-1].rstrip(".").split(",") if t.strip()]
    names = list(dict.fromkeys(stack))
    links = [r.name for r in db.execute(select(P["repositories"].c.name).where(P["repositories"].c.project==p.id,P["repositories"].c.user_id==uid))]
    return dict(id=p.id,title=p.title,status=p.status,finished=p.finished,problem=p.spec["problem"].strip(),stack=names,statements=statements,
                link="https://github.com/"+links[0] if links else "",facts=facts(db,uid,p.id))


def projects(db, uid):
    rows = db.execute(select(C).where(C.c.user_id==uid,C.c.status.in_(("active","completed"))).order_by((C.c.status=="completed").desc(),C.c.updated.desc()).limit(12)).all()
    return [project(db,uid,p) for p in rows]


def skills(db, user):
    """Skills that RecruitO evidence supports, keyed by the shared spelling."""
    out = {}
    for s in practical_evidence.report(db,user)["skills"]:
        if s["classification"] in PROVEN:
            spots = [e for e in s["evidence"] if e["classification"]=="Demonstrated"][:2]
            out[terms.canonical(s["skill"])] = dict(skill=s["skill"],state=s["classification"],reason=s["reason"],
                excerpts=[(e["explanation"] or "")+(f" ({e['repository']}/{e['path']})" if e["path"] else f" ({e['project']})" if e["project"] else "") for e in spots])
    return out


def learning(db, names):
    """Where to start on a genuine gap: roadmap topic and catalogue projects."""
    known = {key(n):n for n in db.scalars(select(m.career_tables[1].c.name))}
    links, catalog = P["catalog_skills"], P["catalog"]
    out = {}
    for name in names:
        topic = known.get(key(terms.label(name))) or known.get(key(name)) or known.get(dict(joins="joins",etl="etl").get(name,""))
        some = [dict(key=r.key,title=r.title) for r in db.execute(select(catalog.c.key,catalog.c.title).join(links,links.c.project==catalog.c.key)
                .where(links.c.skill==topic,links.c.kind=="develops").order_by(catalog.c.hours,catalog.c.key).limit(2))] if topic else []
        out[name] = dict(topic=topic,projects=some)
    return out


def starting_content(user, items=()):
    """A new resume from the profile, with chosen projects. Empty sections wait for the candidate."""
    section = lambda kind,rows: dict(id=structure.uid(),kind=kind,title=structure.KINDS[kind],items=rows)
    tags = [s for s in user.skills or [] if isinstance(s,str) and s.strip()][:60]
    return dict(contact=dict(name=user.name or "",headline="",email=user.email or "",phone=user.phone or "",location="",links=[]),
        sections=[section("summary",[structure.blank()]),section("education",[]),section("skills",[dict(structure.blank(),tags=tags)] if tags else []),
                  section("experience",[]),section("projects",list(items)),section("certifications",[])])


def entry(p):
    """A project as a resume entry. Only checked or stated material is used."""
    end = p["finished"].strftime("%b %Y") if p["finished"] else ""
    # A bullet names the project in its heading already.
    bullets = [s["text"].replace(f" for {p['title']}.",".") for s in p["statements"] if s["state"]=="checked"][:4]
    return dict(structure.blank(),title=p["title"],end=end,link=p["link"],text="" if bullets else p["problem"][:400],bullets=bullets+[f["text"] for f in p["facts"]][:3],tags=p["stack"][:12])

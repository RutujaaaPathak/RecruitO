"""Resume versions, analysis, job matching, tailoring and exports. Candidate-only, private responses."""
from typing import Annotated, Literal
import os

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import delete, insert, select, update

from app import models as m
from app.models import project_tables as P, resume_tables as T
from app.routes.profile import UPLOAD_DIR, _delete_resume_file
from app.routes.roadmap import DB, Candidate, private, roadmap_capacity
from app.services import resume_bullets, resume_coach, resume_evidence, resume_export, resume_facts, resume_structure as structure, resume_tailor, resume_versions as versions
from app.services.roadmap import now


def available(db: DB):
    if not versions.ready(db):
        raise HTTPException(503,"The resume workspace is not available yet. The database update 0037_resume_intelligence is pending.")


router = APIRouter(prefix="/resume-workspace",tags=["resume workspace"],dependencies=[Depends(roadmap_capacity),Depends(private),Depends(available)])
L, U, E = T["tailorings"], T["suggestions"], T["evidence"]
Name = Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=100)]
Small = Annotated[str,StringConstraints(strip_whitespace=True,max_length=400)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class New(Strict):
    name: Name
    source: Literal["blank","profile"] = "profile"
    projects: list[int] = Field(default_factory=list,max_length=10)


class Save(Strict):
    content: structure.Content
    current: int = Field(ge=1)
    reason: Annotated[str,StringConstraints(strip_whitespace=True,max_length=200)] = "Edited"


class Change(Strict):
    name: Name | None = None
    template: Literal["classic","modern","compact"] | None = None
    status: Literal["active","archived"] | None = None
    default: Literal[True] | None = None


class Restore(Strict):
    number: int = Field(ge=1)
    current: int = Field(ge=1)


class Job(Strict):
    job: int | None = None
    title: Annotated[str,StringConstraints(strip_whitespace=True,max_length=200)] = ""
    company: Annotated[str,StringConstraints(strip_whitespace=True,max_length=200)] = ""
    description: Annotated[str,StringConstraints(strip_whitespace=True,max_length=20000)] = ""
    allow_ai: bool = False

    @model_validator(mode="after")
    def usable(self):
        if self.job is None and (len(self.title)<2 or len(self.description)<40):
            raise ValueError("Add a job title and a description of at least 40 characters")
        return self


class Pair(Strict):
    version: int
    target: int


class Compare(Strict):
    versions: list[int] = Field(min_length=1,max_length=6)
    target: int


class Tailor(Pair):
    allow_ai: bool = False


class Decide(Strict):
    decision: Literal["pending","accepted","rejected"]
    edited: Annotated[str,StringConstraints(strip_whitespace=True,max_length=4000)] | None = None


class Apply(Strict):
    name: Name


class Fact(Strict):
    text: Annotated[str,StringConstraints(strip_whitespace=True,min_length=5,max_length=400)]
    project: int | None = None


class Bullet(Strict):
    format: Literal["action","xyz","star"] = "action"
    project: int | None = None
    statements: list[int] = Field(default_factory=list,max_length=8)
    version: int | None = None
    item: str | None = Field(default=None,max_length=40)
    bullets: list[int] = Field(default_factory=list,max_length=8)
    result: Small = ""
    measure: Small = ""
    situation: Small = ""
    remember: bool = False
    allow_ai: bool = False


def file_response(data, kind, name):
    return Response(data,media_type=resume_export.MEDIA[kind],headers={"Content-Disposition":f'attachment; filename="{resume_export.filename(name,kind)}"',"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff"})


# Versions -------------------------------------------------------------------

@router.get("")
def workspace(user: Candidate, db: DB):
    versions.adopt_all(db,user.id)
    return dict(versions=versions.listing(db,user.id),templates=[dict(key=k,label=t["label"],note=t["note"]) for k,t in resume_export.TEMPLATES.items()],kinds=structure.KINDS,
                formats=resume_bullets.FORMATS,profile=dict(skills=user.skills or []))


@router.post("/versions",status_code=201)
def create(body: New, user: Candidate, db: DB):
    versions.lock(db,user.id)
    chosen = []
    for pid in dict.fromkeys(body.projects):
        p = db.execute(select(P["projects"]).where(P["projects"].c.id==pid,P["projects"].c.user_id==user.id)).first()
        if not p:
            raise HTTPException(404,"Project not found")
        chosen.append(resume_evidence.entry(resume_evidence.project(db,user.id,p)))
    if body.source=="profile":
        content = resume_evidence.starting_content(user,chosen)
    else:
        content = dict(contact={},sections=[dict(kind="projects",title="Projects",items=chosen)] if chosen else [])
    vid = versions.create(db,user.id,body.name,"builder",content,reason="Started from profile" if body.source=="profile" else "Started blank")
    db.commit()
    return versions.detail(db,user.id,vid)


@router.get("/versions/{vid}")
def read(vid: int, user: Candidate, db: DB):
    return versions.detail(db,user.id,vid)


@router.put("/versions/{vid}")
def save(vid: int, body: Save, user: Candidate, db: DB):
    versions.save(db,user.id,vid,body.content.model_dump(),body.current,body.reason or "Edited")
    db.commit()
    return versions.detail(db,user.id,vid)


@router.patch("/versions/{vid}")
def change(vid: int, body: Change, user: Candidate, db: DB):
    versions.lock(db,user.id)
    v = versions.owned(db,user.id,vid,True)
    V = versions.V
    values = {}
    if body.name and body.name!=v.name:
        values["name"] = versions.unique_name(db,user.id,body.name)
    if body.template:
        values["template"] = body.template
    if body.status and body.status!=v.status:
        values["status"] = body.status
        if body.status=="archived":
            values["is_default"] = False
    if body.default:
        if values.get("status",v.status)!="active":
            raise HTTPException(409,"Restore this version before making it the default")
        db.execute(update(V).where(V.c.user_id==user.id,V.c.is_default).values(is_default=False))
        values["is_default"] = True
    if values:
        db.execute(update(V).where(V.c.id==vid).values(**values))
        versions.promote(db,user.id)
    db.commit()
    return versions.detail(db,user.id,vid)


@router.post("/versions/{vid}/duplicate",status_code=201)
def duplicate(vid: int, user: Candidate, db: DB):
    versions.lock(db,user.id)
    v = versions.owned(db,user.id,vid)
    r = versions.revision(db,v)
    new = versions.create(db,user.id,v.name[:90]+" copy","copy",r.content,text=r.text,reason=f"Copied from {v.name}",issues=r.issues,default=False,parent=v.id,template=v.template,target=v.target)
    db.commit()
    return versions.detail(db,user.id,new)


@router.get("/versions/{vid}/revisions/{number}")
def earlier(vid: int, number: int, user: Candidate, db: DB):
    r = versions.revision(db,versions.owned(db,user.id,vid),number)
    return dict(number=r.number,reason=r.reason,created=r.created,content=r.content,text=r.text)


@router.post("/versions/{vid}/restore")
def restore(vid: int, body: Restore, user: Candidate, db: DB):
    versions.restore(db,user.id,vid,body.number,body.current)
    db.commit()
    return versions.detail(db,user.id,vid)


@router.delete("/versions/{vid}",status_code=204)
def remove(vid: int, user: Candidate, db: DB):
    path = versions.remove(db,user.id,vid)
    db.commit()
    if path:        # Only after the rows are gone for good.
        _delete_resume_file(m.Resume(stored_path=path))


@router.get("/versions/{vid}/analysis")
def analysis(vid: int, user: Candidate, db: DB):
    r = versions.revision(db,versions.owned(db,user.id,vid))
    report = versions.analysis(db,r)
    db.commit()
    return dict(report,revision=r.number)


@router.get("/versions/{vid}/export")
def export(vid: int, user: Candidate, db: DB, kind: Literal["pdf","docx"] = "pdf", template: Literal["classic","modern","compact"] | None = None, number: Annotated[int | None,Query(ge=1)] = None):
    v = versions.owned(db,user.id,vid)
    r = versions.revision(db,v,number)
    try:
        data = resume_export.render(r.content,kind,template or v.template,v.name)
    except resume_export.Unsupported as exc:
        raise HTTPException(422,str(exc)) from None
    return file_response(data,kind,v.name)


@router.get("/versions/{vid}/original")
def original(vid: int, user: Candidate, db: DB):
    v = versions.owned(db,user.id,vid)
    row = db.get(m.Resume,v.resume) if v.resume else None
    path = os.path.realpath(row.stored_path) if row and row.stored_path else ""
    # Stored paths are ours, but a damaged row must never serve another file.
    if not path or os.path.commonpath([path,os.path.realpath(UPLOAD_DIR)])!=os.path.realpath(UPLOAD_DIR) or not os.path.isfile(path):
        raise HTTPException(404,"The original file is not available")
    return FileResponse(path,media_type="application/octet-stream",filename=os.path.basename(row.original_filename),headers={"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff"})


# Jobs and matching ----------------------------------------------------------

@router.get("/targets")
def targets(user: Candidate, db: DB):
    G = versions.G
    return [dict(id=g.id,job=g.job,title=g.title,company=g.company,created=g.created) for g in db.execute(select(G).where(G.c.user_id==user.id).order_by(G.c.created.desc(),G.c.id.desc()).limit(50))]


@router.post("/targets",status_code=201)
def add_target(body: Job, user: Candidate, db: DB):
    if body.job is not None:
        tid,notice = versions.job_target(db,user.id,body.job,body.allow_ai)
    else:
        tid,notice = versions.target_for(db,user.id,body.title,body.company or None,body.description,[],None,ai=body.allow_ai)
    db.commit()
    return dict(versions.target_view(db,versions.target(db,user.id,tid)),requirements=versions.requirement_rows(db,tid),notice=notice)


@router.delete("/targets/{tid}",status_code=204)
def remove_target(tid: int, user: Candidate, db: DB):
    if not db.execute(delete(versions.G).where(versions.G.c.id==tid,versions.G.c.user_id==user.id)).rowcount:
        raise HTTPException(404,"Job target not found")
    db.commit()


def elsewhere(db, user, report):
    """RecruitO evidence for requirements this resume does not show."""
    known = resume_evidence.skills(db,user)
    return [dict(requirement=r["text"],skill=known[n]["skill"],state=known[n]["state"],reason=known[n]["reason"],excerpts=known[n]["excerpts"])
            for r in report["requirements"] if r["kind"]=="skill" and r["state"]!="demonstrated" for n in r["skills"] if n in known]


@router.post("/match")
def match(body: Pair, user: Candidate, db: DB):
    v = versions.owned(db,user.id,body.version)
    r = versions.revision(db,v)
    g = versions.target(db,user.id,body.target)
    report = versions.matched(db,r,g)
    lost = {q["skills"][0] for q in report["requirements"] if q["state"]=="missing" and q["kind"]=="skill"}
    out = dict(report,version=dict(id=v.id,name=v.name,revision=r.number),target=versions.target_view(db,g),elsewhere=elsewhere(db,user,report),learning=resume_evidence.learning(db,lost),
        notice="The ATS check is RecruitO's own keyword score. Other systems work differently, and no figure here is a chance of being hired.")
    db.commit()
    return out


@router.post("/compare")
def compare(body: Compare, user: Candidate, db: DB):
    out = resume_coach.compare(db,user.id,list(dict.fromkeys(body.versions)),versions.target(db,user.id,body.target))
    db.commit()
    return out


# Evidence and bullets -------------------------------------------------------

@router.get("/evidence")
def evidence(user: Candidate, db: DB):
    return dict(projects=resume_evidence.projects(db,user.id),skills=list(resume_evidence.skills(db,user).values()),facts=resume_evidence.facts(db,user.id))


@router.post("/facts",status_code=201)
def add_fact(body: Fact, user: Candidate, db: DB):
    fid = resume_evidence.add_fact(db,user.id,body.text,body.project)
    db.commit()
    return dict(id=fid)


@router.delete("/facts/{fid}",status_code=204)
def remove_fact(fid: int, user: Candidate, db: DB):
    resume_evidence.remove_fact(db,user.id,fid)
    db.commit()


@router.post("/bullets")
def bullets(body: Bullet, user: Candidate, db: DB):
    """Drafts from the chosen evidence. The candidate edits and adds them."""
    rows, situation = [], body.situation
    if body.project is not None:
        p = db.execute(select(P["projects"]).where(P["projects"].c.id==body.project,P["projects"].c.user_id==user.id)).first()
        if not p:
            raise HTTPException(404,"Project not found")
        data = resume_evidence.project(db,user.id,p)
        for n in dict.fromkeys(body.statements):
            if not 0<=n<len(data["statements"]):
                raise HTTPException(422,"Choose evidence from this project")
            s = data["statements"][n]
            if s["state"]=="checked":
                rows.append((s["text"].replace(f" for {data['title']}.",""),dict(source="Checked project",label=data["title"],excerpt=f"{s['text']} {s['source']}")))
        if body.statements and not rows:
            raise HTTPException(422,"Authorship of this code is not established, so a bullet cannot claim it. Describe your own part instead.")
        if body.format=="star" and not situation:
            situation = data["problem"]
    elif body.version is not None and body.item:
        r = versions.revision(db,versions.owned(db,user.id,body.version))
        section,item = resume_tailor.find(r.content,body.item)
        if not item:
            raise HTTPException(404,"Resume entry not found")
        for n in dict.fromkeys(body.bullets):
            if not 0<=n<len(item["bullets"]):
                raise HTTPException(422,"Choose a bullet from this entry")
            rows.append((item["bullets"][n],dict(source="Resume",label=item["title"] or section["title"],excerpt=item["bullets"][n])))
    if not rows:
        raise HTTPException(422,"Choose at least one piece of evidence")
    stated = [s for s in (body.result,body.measure,body.situation) if s]
    if body.remember and body.result:
        resume_evidence.add_fact(db,user.id,body.result,body.project)
    db.commit()
    out, notice = [], None
    for text,cite in rows:
        draft,asks = resume_bullets.compose(body.format,text,body.result,body.measure,situation)
        sources = [text,situation,*stated]
        better = resume_bullets.polish(draft,body.format,sources) if body.allow_ai else None
        if body.allow_ai and not better:
            notice = "Some drafts keep the built-in wording, because the AI service was not available or its text added something your evidence does not say."
        out.append(dict(text=better or draft,ai=bool(better),questions=asks,evidence=[cite]+[dict(source="Your statement",label="Confirmed by you",excerpt=s) for s in stated]))
    return dict(drafts=out,notice=notice)


# Tailoring ------------------------------------------------------------------

def session(db, uid, lid, write=False):
    query = select(L).where(L.c.id==lid,L.c.user_id==uid)
    row = db.execute(query.with_for_update() if write else query).first()
    if not row:
        raise HTTPException(404,"Tailoring session not found")
    if write and row.status!="open":
        raise HTTPException(409,"This tailoring session is finished")
    return row


def suggestions(db, lid):
    rows = [dict(r) for r in db.execute(select(U).where(U.c.tailoring==lid).order_by(U.c.position)).mappings()]
    found = {}
    for e in db.execute(select(E).where(E.c.suggestion.in_([r["id"] for r in rows])).order_by(E.c.id)):
        found.setdefault(e.suggestion,[]).append(dict(source=e.source,label=e.label,excerpt=e.excerpt))
    return [dict(r,evidence=found.get(r["id"],[])) for r in rows]


def base(db, row):
    r = db.execute(select(versions.R).where(versions.R.c.id==row.revision)).first()
    return r,db.execute(select(versions.V).where(versions.V.c.id==r.version)).first(),db.execute(select(versions.G).where(versions.G.c.id==row.target)).first()


def view(db, uid, lid):
    row = session(db,uid,lid)
    r,v,g = base(db,row)
    rows = suggestions(db,lid)
    for s in rows:
        s["editable"] = s["change"]["op"] in resume_tailor.TEXT
        s["warnings"] = warnings(r.content,s) if s["edited"] else []
    return dict(id=row.id,status=row.status,ai=row.ai,notes=row.notes,result=row.result,created=row.created,version=dict(id=v.id,name=v.name,revision=r.number,current=v.current),
                target=versions.target_view(db,g),suggestions=[{k:s[k] for k in s if k not in ("change","tailoring")} for s in rows],content=r.content)


def warnings(content, s):
    return resume_facts.problems(s["edited"],[s["before"],s["after"],structure.text(content),*(e["excerpt"] for e in s["evidence"])])


@router.get("/tailorings")
def tailorings(user: Candidate, db: DB):
    out = []
    for row in db.execute(select(L).where(L.c.user_id==user.id).order_by(L.c.id.desc()).limit(20)):
        r,v,g = base(db,row)
        out.append(dict(id=row.id,status=row.status,version=v.name,target=g.title,company=g.company,created=row.created,result=row.result))
    return out


@router.post("/tailorings",status_code=201)
def tailor(body: Tailor, user: Candidate, db: DB):
    v = versions.owned(db,user.id,body.version)
    r = versions.revision(db,v)
    g = versions.target(db,user.id,body.target)
    report = versions.matched(db,r,g)
    library = resume_evidence.skills(db,user)
    projects = resume_evidence.projects(db,user.id)
    job = dict(title=g.title,description=g.description,skills=g.skills)
    lost = {q["skills"][0] for q in report["requirements"] if q["state"]=="missing" and q["kind"]=="skill"}
    rows,notes = resume_tailor.rules(r.content,job,report,library,projects,resume_evidence.learning(db,lost))
    db.commit()         # Do not hold a transaction while the model answers.
    if body.allow_ai:
        found = resume_tailor.reworded(r.content,job,report,projects)
        if found is None:
            notes["ai"] = "The AI service was not available. These suggestions come from the built-in rules."
        else:
            rows += found[0]
            notes["ai"] = f"AI suggested {len(found[0])} rewording{'s'*(len(found[0])!=1)}."+(f" {found[1]} more {'were' if found[1]!=1 else 'was'} dropped, because they added something your resume does not say." if found[1] else "")
    lid = db.execute(insert(L).values(user_id=user.id,revision=r.id,target=g.id,ai=body.allow_ai,notes=notes).returning(L.c.id)).scalar()
    for n,s in enumerate(rows):
        sid = db.execute(insert(U).values(tailoring=lid,position=n,**{k:s[k] for k in ("kind","change","before","after","reason","effect","origin")}).returning(U.c.id)).scalar()
        if s["evidence"]:
            db.execute(insert(E),[dict(suggestion=sid,**e) for e in s["evidence"]])
    db.commit()
    return view(db,user.id,lid)


@router.get("/tailorings/{lid}")
def tailoring(lid: int, user: Candidate, db: DB):
    return view(db,user.id,lid)


@router.put("/tailorings/{lid}/suggestions/{sid}")
def decide(lid: int, sid: int, body: Decide, user: Candidate, db: DB):
    session(db,user.id,lid,True)
    s = db.execute(select(U).where(U.c.id==sid,U.c.tailoring==lid)).first()
    if not s:
        raise HTTPException(404,"Suggestion not found")
    edited = body.edited
    if edited is not None:
        if s.change["op"] not in resume_tailor.TEXT or not edited:
            raise HTTPException(422,"This suggestion can be accepted or rejected, but not reworded")
        if len(edited)>(120 if s.change["op"] in ("tag_text","add_tag") else 1200 if s.change["op"]=="bullet" else 4000):
            raise HTTPException(422,"This text is too long")
        edited = None if edited==s.after else edited
    db.execute(update(U).where(U.c.id==sid).values(decision=body.decision,edited=edited))
    if body.decision=="accepted":
        # Two suggestions for the same words cannot both apply. The later choice wins.
        place = lambda c: (c["op"],c.get("item"),c.get("index"))
        if s.change["op"] in ("bullet","summary","tag_text","remove"):
            for other in db.execute(select(U).where(U.c.tailoring==lid,U.c.id!=sid,U.c.decision=="accepted")):
                if place(other.change)==place(s.change) or {other.change["op"],s.change["op"]}=={"bullet","remove"} and place(other.change)[1:]==place(s.change)[1:]:
                    db.execute(update(U).where(U.c.id==other.id).values(decision="pending"))
    db.commit()
    return view(db,user.id,lid)


def accepted(db, lid):
    return [s for s in suggestions(db,lid) if s["decision"]=="accepted"]


@router.post("/tailorings/{lid}/simulate")
def simulate(lid: int, user: Candidate, db: DB):
    row = session(db,user.id,lid)
    r,_,g = base(db,row)
    return resume_tailor.simulate(r.content,r.text,dict(description=g.description,skills=g.skills),versions.requirement_rows(db,g.id),accepted(db,lid))


@router.post("/tailorings/{lid}/apply",status_code=201)
def finish(lid: int, body: Apply, user: Candidate, db: DB):
    """A new version. The original resume is not changed."""
    versions.lock(db,user.id)
    row = session(db,user.id,lid,True)
    r,v,g = base(db,row)
    chosen = accepted(db,lid)
    if not chosen:
        raise HTTPException(422,"Accept at least one suggestion first")
    content = resume_tailor.apply(r.content,chosen)
    vid = versions.create(db,user.id,body.name,"tailored",content,reason=f"Tailored for {g.title}: {len(chosen)} accepted change{'s'*(len(chosen)!=1)}"[:200],default=False,parent=v.id,target=g.id,template=v.template)
    db.execute(update(L).where(L.c.id==lid).values(status="applied",result=vid,finished=now()))
    db.commit()
    return versions.detail(db,user.id,vid)


@router.post("/tailorings/{lid}/discard")
def discard(lid: int, user: Candidate, db: DB):
    session(db,user.id,lid,True)
    db.execute(update(L).where(L.c.id==lid).values(status="discarded",finished=now()))
    db.commit()
    return view(db,user.id,lid)

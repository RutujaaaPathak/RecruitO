"""Consent to be discovered, and the only material that discovery may use.

Nothing is discoverable until a candidate chooses an audience. `material` reads just what they selected and
removes contact details. Search, answers and profile pages read the result of `material`, never the source
records, so private records cannot reach a company through them. Applications are separate: what a candidate
submitted with one is not part of discovery, and stopping discovery does not touch it.
"""
from datetime import date, timedelta
from hashlib import sha256
import json
import re

from fastapi import HTTPException
from sqlalchemy import and_, bindparam, delete, func, insert, or_, select, update
from sqlalchemy.dialects.postgresql import insert as upsert

from app import models as m
from app.models import project_tables, resume_tables, talent_tables as T, team_tables
from app.services import job_fields as fields, project_index, resume_evidence, resume_retriever, resume_structure as structure, resume_terms as terms, resume_versions as versions
from app.services.roadmap import now

P, K, I, S, N, L = T["profiles"], T["companies"], T["index"], T["passages"], T["invitations"], T["consent"]
AGE = timedelta(hours=1)
STATED = ("headline","summary","roles","technologies","locations","modes","employment","salary_min","salary_max","currency","period","available","notice_days","graduation","years","relocate","show_name","invites","external_ai","resume","projects","skills")
BLANK = dict(audience="private",headline="",summary="",roles=[],technologies=[],locations=[],modes=[],employment=[],salary_min=None,salary_max=None,currency=None,period=None,available=None,notice_days=None,
    graduation=None,years=None,relocate=None,show_name=True,invites=True,external_ai=False,resume=None,projects=[],skills=[],version=0,consented=None)
CONTACT = [re.compile(p,re.I) for p in (r"[\w.+-]+\s?@\s?[\w-]+(?:\.[\w-]+)+",r"(?:https?://|www\.)\S+",r"\b(?:linkedin|github|gitlab|t|wa|twitter|instagram|facebook)\.(?:com|me|io)/\S*",r"(?<![\w.])\+?\d[\d\s().-]{8,16}\d(?!\w)")]
HIDDEN = "[contact hidden]"


def scrub(text, name=None):
    """Contact details stay private until the candidate shares them. Dates and ordinary numbers are kept."""
    for p in CONTACT[:3]:
        text = p.sub(HIDDEN,text)
    text = CONTACT[3].sub(lambda m_: HIDDEN if len(re.sub(r"\D","",m_[0]))>=10 and not re.fullmatch(r"(?:19|20)\d\d\s*[-–]\s*(?:19|20)\d\d",m_[0]) else m_[0],text)
    if name:
        for part in {name,*[w for w in name.split() if len(w)>2]}:
            text = re.sub(rf"(?<!\w){re.escape(part)}(?!\w)","the candidate",text,flags=re.I)
    return text


def get(db, uid):
    row = db.execute(select(P).where(P.c.user_id==uid)).mappings().first()
    return dict(BLANK,**row) if row else dict(BLANK,user_id=uid)


def rules(db, uid):
    rows = db.execute(select(K.c.company,K.c.rule,m.Company.name).join(m.Company,m.Company.id==K.c.company).where(K.c.user_id==uid).order_by(m.Company.name)).all()
    return {r:[dict(id=x.company,name=x.name) for x in rows if x.rule==r] for r in ("allow","block")}


def choices(db, user):
    """What this candidate could share, for the settings page. Seen only by them."""
    V, C = resume_tables["versions"], project_tables["projects"]
    return dict(resumes=[dict(id=r.id,name=r.name) for r in db.execute(select(V.c.id,V.c.name).where(V.c.user_id==user.id,V.c.status=="active").order_by(V.c.id.desc()))],
        projects=[dict(id=r.id,title=r.title,status=r.status) for r in db.execute(select(C.c.id,C.c.title,C.c.status).where(C.c.user_id==user.id,C.c.status.in_(("active","completed"))).order_by(C.c.id.desc()))],
        skills=[dict(key=k,label=terms.label(k),reason=proof(v)) for k,v in sorted(resume_evidence.skills(db,user).items())])


def proof(entry):
    """How a skill was checked. No score, no weakness and no company's result."""
    return "Demonstrated in project work that RecruitO checked." if entry["state"]=="Demonstrated" else "Supported by the candidate's own practice assessments in RecruitO."


def save(db, user, data, version, audience, allow, block):
    """Store choices and rebuild the shared copy at once, so a narrower choice takes effect immediately."""
    uid = user.id
    db.execute(select(m.User.id).where(m.User.id==uid).with_for_update())
    old = get(db,uid)
    if version!=old["version"]:
        raise HTTPException(409,"Your discovery settings changed in another window. Reload them first.")
    if data["resume"]:
        versions.owned(db,uid,data["resume"])
    C = project_tables["projects"]
    if data["projects"] and len(set(data["projects"]))!=db.scalar(select(func.count()).select_from(C).where(C.c.id.in_(data["projects"]),C.c.user_id==uid)):
        raise HTTPException(422,"Choose your own projects.")
    data["skills"] = [terms.canonical(s) for s in data["skills"]]
    if data["skills"] and set(data["skills"])-set(resume_evidence.skills(db,user)):
        raise HTTPException(422,"Choose skills that RecruitO has evidence for.")
    data["technologies"] = list(dict.fromkeys(filter(None,(terms.canonical(t) for t in data["technologies"]))))
    data["locations"] = list(dict.fromkeys(p for x in data["locations"] for p in fields.places(x)))
    ids = {*allow,*block}
    if set(allow)&set(block) or len(ids)!=db.scalar(select(func.count()).select_from(m.Company).where(m.Company.id.in_(ids or {0}))):
        raise HTTPException(422,"Choose existing companies, and either allow or block each one.")
    if audience=="selected" and not allow:
        raise HTTPException(422,"Choose at least one company, or pick another audience.")
    started = audience!="private" and old["audience"]=="private"
    values = dict({k:data[k] for k in STATED},audience=audience,version=old["version"]+1,consented=now() if started else old["consented"] if audience!="private" else None,updated=now())
    db.execute(upsert(P).values(user_id=uid,**values).on_conflict_do_update(index_elements=["user_id"],set_=values))
    newly = set(block)-{b["id"] for b in rules(db,uid)["block"]}
    db.execute(delete(K).where(K.c.user_id==uid))
    if ids:
        db.execute(insert(K),[dict(user_id=uid,company=x,rule="allow" if x in allow else "block") for x in ids])
    for company in newly:
        refuse(db,uid,company)
    changed = [k for k in STATED if data[k]!=old[k]]
    db.execute(insert(L).values(user_id=uid,action="started" if started else "stopped" if audience=="private" and old["audience"]!="private" else "changed",details=dict(audience=audience,fields=changed,allowed=sorted(allow),blocked=sorted(block))))
    if audience=="private":
        withdraw(db,uid)
    else:
        rebuild(db,user)


def refuse(db, uid, company):
    """Blocking a company ends its open invitations and takes back contact details shared through one."""
    db.execute(update(N).where(N.c.user_id==uid,N.c.company==company,N.c.status=="pending").values(status="declined",responded=now()))
    db.execute(update(N).where(N.c.user_id==uid,N.c.company==company).values(contact=False))


def block(db, user, company):
    if not db.get(m.Company,company):
        raise HTTPException(404,"Company not found")
    if db.scalar(select(P.c.user_id).where(P.c.user_id==user.id)) is None:
        db.execute(insert(P).values(user_id=user.id))
    db.execute(upsert(K).values(user_id=user.id,company=company,rule="block").on_conflict_do_update(index_elements=["user_id","company"],set_=dict(rule="block")))
    refuse(db,user.id,company)
    db.execute(insert(L).values(user_id=user.id,action="blocked",details=dict(company=company)))


def withdraw(db, uid):
    """Remove every shared copy. Applications, and invitations that led to one, stay as they are."""
    db.execute(delete(I).where(I.c.user_id==uid))           # Passages go with it.
    db.execute(delete(T["hits"]).where(T["hits"].c.user_id==uid))
    db.execute(delete(T["views"]).where(T["views"].c.user_id==uid))
    db.execute(update(N).where(N.c.user_id==uid,N.c.application.is_(None)).values(contact=False))


def purge(db, uid):
    """An account is being closed."""
    withdraw(db,uid)
    db.execute(delete(T["entries"]).where(T["entries"].c.user_id==uid))
    db.execute(delete(T["messages"]).where(T["messages"].c.invitation.in_(select(N.c.id).where(N.c.user_id==uid))))
    db.execute(delete(N).where(N.c.user_id==uid,N.c.application.is_(None)))
    db.execute(update(N).where(N.c.user_id==uid).values(contact=False,message=""))
    for t in (K,L,P):
        db.execute(delete(t).where(t.c.user_id==uid))


# The shared copy ------------------------------------------------------------

def material(db, user, p):
    """(content, evidence, passages, names) from the selected records only."""
    hide = None if p["show_name"] else user.name
    clean = lambda t: scrub(t,hide)
    sections = []
    if p["resume"]:
        V = resume_tables["versions"]
        version = db.execute(select(V).where(V.c.id==p["resume"],V.c.user_id==user.id,V.c.status=="active")).first()
        if version:
            for s in versions.revision(db,version).content["sections"]:
                if s["visible"]:
                    sections.append(dict(s,title=clean(s["title"]),items=[dict(i,link="",**{k:clean(i[k]) for k in ("title","subtitle","place","text")},bullets=[clean(b) for b in i["bullets"]],tags=[clean(t) for t in i["tags"]]) for i in s["items"]]))
    evidence, passages = {}, []
    C = project_tables["projects"]
    shared = db.execute(select(C).where(C.c.id.in_(p["projects"] or [0]),C.c.user_id==user.id,C.c.status.in_(("active","completed")))).all()
    items = []
    for row in shared:
        x = resume_evidence.project(db,user.id,row)
        checked = [clean(s["text"]) for s in x["statements"] if s["state"]=="checked"]
        items.append(dict(structure.blank(),id=f"project{row.id}",title=clean(x["title"]),end=x["finished"].strftime("%b %Y") if x["finished"] else "",text=clean(x["problem"][:600]),bullets=checked,tags=x["stack"][:20]))
        passages.append(dict(source="project",label=clean(x["title"]),text=clean(x["problem"][:600]),observed=x["finished"]))
        passages += [dict(source="project",label=clean(x["title"])+" (checked by RecruitO)",text=t,observed=x["finished"]) for t in checked]
        if x["stack"]:
            passages.append(dict(source="project",label=clean(x["title"]),text="Technologies in the checked code: "+", ".join(x["stack"])+".",observed=x["finished"]))
    if items:
        sections.append(dict(id="recruito",kind="projects",title="RecruitO projects",visible=True,items=items))
    content = dict(contact={},sections=sections)
    known = resume_evidence.skills(db,user) if p["skills"] else {}
    for s in p["skills"]:
        if s in known:
            evidence[s] = dict(reason=proof(known[s]))
            passages.append(dict(source="skill",label=terms.label(s),text=f"{terms.label(s)}: {proof(known[s])}",observed=None))
    for u in structure.units(content):
        if not u["item"].startswith("project") and u["part"]!="tag":
            passages.append(dict(source="resume",label=" · ".join(filter(None,(u["heading"],u["title"] if u["part"]!="title" else ""))),text=u["text"],observed=None))
    for s in sections:
        tags = list(dict.fromkeys(t for i in s["items"] for t in i["tags"])) if s["id"]!="recruito" else []
        if tags:
            passages.append(dict(source="resume",label=s["title"] or structure.KINDS[s["kind"]],text=", ".join(tags),observed=None))
    said = [clean(p["headline"]),clean(p["summary"]),"Looking for: "+", ".join(p["roles"]) if p["roles"] else "","Technologies: "+", ".join(terms.label(t) for t in p["technologies"]) if p["technologies"] else ""]
    passages = [dict(source="profile",label="Public summary",text=t,observed=None) for t in said if t.strip()]+passages
    names = set(p["technologies"])|set(evidence)|{n for x in passages for n in terms.names(x["text"])}
    return content,evidence,[dict(x,text=x["text"][:1200]) for x in passages if x["text"].strip()][:300],sorted(names)


def rebuild(db, user):
    """Refresh the shared copy. Embeddings follow from the worker, and keyword search works until then."""
    p = get(db,user.id)
    if p["audience"]=="private" or not user.is_active or user.deleted_at:
        withdraw(db,user.id)
        return
    content,evidence,passages,names = material(db,user,p)
    document = ". ".join(dict.fromkeys(x["text"].rstrip(". ") for x in passages))[:20000]
    digest = sha256(json.dumps([content,evidence,[(x["source"],x["label"],x["text"]) for x in passages],names],sort_keys=True).encode()).hexdigest()
    if digest==db.scalar(select(I.c.digest).where(I.c.user_id==user.id)):
        db.execute(update(I).where(I.c.user_id==user.id).values(updated=now()))
        return
    values = dict(digest=digest,names=names,shown=sorted(evidence),evidence=evidence,content=content,document=document,embedding=None,updated=now())
    db.execute(upsert(I).values(user_id=user.id,**values).on_conflict_do_update(index_elements=["user_id"],set_=values))
    db.execute(delete(S).where(S.c.user_id==user.id))
    if passages:
        db.execute(insert(S),[dict(user_id=user.id,**x) for x in passages])


def embed(db, most=32):
    """Add missing embeddings with the local model. Shared text never leaves this computer for it."""
    rows = db.execute(select(I.c.user_id,I.c.digest,I.c.document).where(I.c.embedding.is_(None),I.c.document!="").order_by(I.c.updated).limit(most)).all()
    model = resume_retriever.get_model() if rows else None
    if model is None:
        return 0
    found = resume_retriever.embed_texts(model,[r.document[:2500] for r in rows])
    for r,v in zip(rows,found or []):
        parts = db.execute(select(S.c.id,S.c.text).where(S.c.user_id==r.user_id)).all()
        vectors = resume_retriever.embed_texts(model,[x.text for x in parts]) if parts else []
        # Only while the text is still the one that was embedded.
        if db.execute(update(I).where(I.c.user_id==r.user_id,I.c.digest==r.digest).values(embedding=v)).rowcount and vectors:
            db.execute(update(S).where(S.c.id==bindparam("row")).values(embedding=bindparam("vector")),[dict(row=x.id,vector=e) for x,e in zip(parts,vectors)])
    return len(rows) if found else 0


def refresh_due(db, most=20):
    """Follow changes in the shared records, such as an edited resume or a deleted project."""
    ids = list(db.scalars(select(P.c.user_id).outerjoin(I,I.c.user_id==P.c.user_id).where(P.c.audience!="private",or_(I.c.user_id.is_(None),I.c.updated<now()-AGE)).order_by(I.c.updated.asc().nulls_first()).limit(most)))
    for user in db.query(m.User).filter(m.User.id.in_(ids or [0])):
        rebuild(db,user)
    return len(ids)


# What a company may see -----------------------------------------------------

def permitted(company):
    """The single rule for access. Every read of another person's shared copy includes it."""
    rule = lambda r: select(K.c.company).where(K.c.user_id==P.c.user_id,K.c.company==company,K.c.rule==r).exists()
    return and_(or_(P.c.audience=="approved",and_(P.c.audience=="selected",rule("allow"))),~rule("block"),m.User.role==m.RoleEnum.user,m.User.is_active.is_(True),m.User.deleted_at.is_(None))


def source(company, *columns):
    return select(*columns).select_from(P.join(I,I.c.user_id==P.c.user_id).join(m.User.__table__,m.User.id==P.c.user_id)).where(permitted(company))


FIELDS = [c for c in P.c if c.name not in ("resume","projects","skills","consented","updated","external_ai")]


def load(db, company, ids):
    """{id: row} of the candidates this company may see now."""
    q = source(company,*FIELDS,P.c.external_ai,P.c.resume,I.c.names,I.c.shown,I.c.evidence,I.c.content,I.c.embedding,I.c.updated,m.User.name.label("real_name")).where(P.c.user_id.in_(list(ids) or [0]))
    return {r["user_id"]:dict(r) for r in db.execute(q).mappings()}


def one(db, company, uid):
    row = load(db,company,[uid]).get(uid)
    if not row:
        raise HTTPException(404,"This candidate is not available to your company.")
    return row


def title(row):
    return row["real_name"] if row["show_name"] else f"Candidate {row['user_id']}"


def pay(row):
    if row["salary_min"] is None and row["salary_max"] is None:
        return None
    return fields.pay({k:row[k] for k in ("salary_min","salary_max","currency","period")})


def card(row):
    return dict(id=row["user_id"],name=title(row),headline=scrub(row["headline"],None if row["show_name"] else row["real_name"]),summary=scrub(row["summary"],None if row["show_name"] else row["real_name"]),roles=row["roles"],
        technologies=[terms.label(t) for t in row["technologies"]],locations=[x.title() for x in row["locations"]],modes=[fields.MODES[x] for x in row["modes"]],employment=[fields.EMPLOYMENT[x] for x in row["employment"]],
        pay=pay(row),available=row["available"],notice_days=row["notice_days"],graduation=row["graduation"],years=row["years"],relocate=row["relocate"],invites=row["invites"],
        shared=dict(resume=any(s["id"]!="recruito" for s in row["content"]["sections"]),projects=[i["title"] for s in row["content"]["sections"] if s["id"]=="recruito" for i in s["items"]],skills=[terms.label(s) for s in row["shown"]]),updated=row["updated"])


def full(row):
    """The profile page. Sections come from the shared copy, which has no contact details."""
    return dict(card(row),evidence=[dict(skill=terms.label(k),reason=v["reason"]) for k,v in sorted(row["evidence"].items())],
        sections=[dict(title=s["title"] or structure.KINDS[s["kind"]],kind=s["kind"],items=[dict({k:i[k] for k in ("title","subtitle","place","start","end","text","bullets","tags")}) for i in s["items"]]) for s in row["content"]["sections"]],
        withheld=["Email address, phone number and links are hidden until the candidate shares them."])


def preview(db, user):
    """Exactly what an allowed company receives, from the same functions."""
    p = get(db,user.id)
    content,evidence,_,names = material(db,user,p)
    return full(dict(p,user_id=user.id,real_name=user.name,content=content,evidence=evidence,shown=sorted(evidence),names=names,updated=now()))


def contact(db, company, uid):
    """Email and phone, only while the candidate shares them with this company through an accepted invitation."""
    if db.scalar(select(N.c.id).where(N.c.company==company,N.c.user_id==uid,N.c.status=="accepted",N.c.contact.is_(True)).limit(1)) is None:
        return None
    user = db.get(m.User,uid)
    return dict(email=user.email,phone=user.phone) if user and user.is_active and not user.deleted_at else None


def seen(db, c, uid):
    v = T["views"]
    db.execute(upsert(v).values(company=c.company.id,viewer=c.user.id,user_id=uid).on_conflict_do_update(index_elements=["company","viewer","user_id"],set_=dict(times=v.c.times+1,viewed=now())))


def history(db, uid, most=50):
    return [dict(action=r.action,details=r.details,at=r.created) for r in db.execute(select(L).where(L.c.user_id==uid).order_by(L.c.id.desc()).limit(most))]


def companies(db, text, most=20):
    """Approved companies, for the allow and block lists."""
    like = "%"+text.replace("\\","\\\\").replace("%","\\%").replace("_","\\_")+"%"
    return [dict(id=r.id,name=r.name) for r in db.execute(select(m.Company.id,m.Company.name).join(m.User,m.User.id==m.Company.user_id).where(m.Company.approved.is_(True),m.User.deleted_at.is_(None),m.Company.name.ilike(like)).order_by(m.Company.name).limit(most))]

"""Recommendations for one candidate: which jobs to look at, their order, and the sections of the feed.

The result is cached with a digest of everything it depends on. When the candidate, a listing,
an application or feedback changes, the digest differs and the feed is computed again.
"""
from datetime import timedelta, timezone
from hashlib import sha256
import json
from zoneinfo import ZoneInfo

from fastapi import HTTPException
import numpy as np
from sqlalchemy import and_, func, literal, or_, select, text as sql
from sqlalchemy.dialects.postgresql import array, insert as upsert

from app import models as m
from app.models import discovery_tables as T
from app.services import deadlines, job_candidate, job_fields, job_index, job_score as scoring, resume_evidence, resume_retriever, resume_terms as terms
from app.services.resume_versions import utc
from app.services.roadmap import now

J, I, C, A = m.Job.__table__, T["index"], m.Company.__table__, m.Application.__table__
S, F, H, W = T["saved"], T["feedback"], T["hidden"], T["views"]
POOL, PAGE = 300, 20
# Feed order, heading and what puts a job there.
SECTIONS = dict(recommended=("Recommended for You","The best overall fit, with some variety."),
    strong=("Strong Skill Matches","You cover at least 70% of the skills they ask for."),
    projects=("Opportunities Based on Your Projects","Your own project work supports skills they ask for."),
    internships=("Internships for You","Only listings that say they are internships."),
    prepare=("Jobs You Can Prepare For","A few skills away, with a way to learn them."),
    recent=("Recently Posted","Posted in the last 14 days."),
    remote=("Remote Opportunities","The listing says the work is remote."),
    similar=("Similar Jobs","Close to jobs you saved, liked, applied to or viewed."))
FILL = ("recommended","internships","projects","strong","prepare","similar","remote","recent")


def open_now(db):
    return and_(J.c.status==m.JobStatusEnum.open,deadlines.running(db))


def wanted(db, uid):
    """Open, not expired, not applied to, not dismissed and not from a hidden company."""
    return and_(open_now(db),~select(A.c.id).where(A.c.job_id==J.c.id,A.c.user_id==uid).exists(),
        ~select(H.c.company).where(H.c.company==J.c.company_id,H.c.user_id==uid).exists(),
        ~select(F.c.job).where(F.c.job==J.c.id,F.c.user_id==uid,F.c.verdict.in_(("bad","hidden"))).exists())


def prepare(db):
    """Index new listings before they are read. The language model is left to the worker."""
    ids = job_index.missing(db)
    if ids:
        job_index.refresh(db,ids)


def signals(db, uid):
    """What the candidate did, as (job, kind), newest first."""
    rows = [(r.job,"saved",r.created) for r in db.execute(select(S.c.job,S.c.created).where(S.c.user_id==uid))]
    rows += [(r.job,dict(good="liked",bad="disliked").get(r.verdict),r.updated) for r in db.execute(select(F).where(F.c.user_id==uid)) if r.verdict!="hidden"]
    rows += [(r.job_id,"applied",r.created_at) for r in db.execute(select(A.c.job_id,A.c.created_at).where(A.c.user_id==uid))]
    # Applications store UTC without saying so.
    rows = [(j,k,utc(at)) for j,k,at in rows]
    return sorted(rows,key=lambda r:r[2],reverse=True)


def basis(db, uid, who, acts, today):
    stamp = db.execute(select(func.count(),func.max(I.c.updated),func.count(I.c.embedding))).one()
    live = db.scalar(select(func.count()).select_from(J).where(open_now(db)))
    hidden = sorted(db.scalars(select(H.c.company).where(H.c.user_id==uid)))
    gone = sorted(db.scalars(select(F.c.job).where(F.c.user_id==uid,F.c.verdict=="hidden")))
    mine = {k:who[k] for k in ("content","listed","proven","partial","studied","projects","prefs","graduation","roles","technologies")}
    raw = json.dumps([scoring.ALGORITHM,scoring.WEIGHTS,mine,sorted(who["conflicts"]),[(j,k) for j,k,_ in acts],hidden,gone,[str(x) for x in stamp],live,str(today)],sort_keys=True,default=str)
    return sha256(raw.encode()).hexdigest()


def known_skills(who):
    named = {n for u in who["units"] for n in terms.names(u["text"])}
    return sorted(set(who["proven"])|set(who["partial"])|set(who["listed"])|named|set(who["technologies"]))


def candidates(db, uid, who, today):
    """Job ids worth scoring. Everything when the market is small, else a union of four retrievers."""
    here = wanted(db,uid)
    base = select(J.c.id).join(I,I.c.job==J.c.id).where(here)
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    if total<=POOL:
        return list(db.scalars(base))
    out = {}
    def add(query):
        for x in db.scalars(query):
            out.setdefault(x)
    if who["vector"] is not None:
        db.execute(sql("set local hnsw.ef_search = 400"))
        add(base.where(I.c.embedding.is_not(None)).order_by(I.c.embedding.cosine_distance(who["vector"])).limit(120))
    names = known_skills(who)
    if names:
        shared = select(func.count()).select_from(func.unnest(I.c.skills).alias("s")).where(sql("s = any(:names)").bindparams(names=names)).scalar_subquery()
        add(base.where(I.c.skills.overlap(array(names,type_=sql_text()))).order_by((shared/func.sqrt(func.greatest(func.cardinality(I.c.skills),1))).desc(),J.c.posted_on.desc()).limit(120))
    add(base.where(I.c.employment=="internship").order_by(J.c.posted_on.desc()).limit(30))
    add(base.where(I.c.mode=="remote").order_by(J.c.posted_on.desc()).limit(20))
    add(base.order_by(J.c.posted_on.desc()).limit(POOL))
    return list(out)[:POOL]


def sql_text():
    from sqlalchemy import Text
    return Text()


def records(db, ids, uid, today):
    """The jobs as the scorer reads them."""
    if not ids:
        return []
    times = dict(db.execute(select(W.c.job,W.c.times).where(W.c.user_id==uid,W.c.job.in_(ids))).all())
    rows = db.execute(select(I,J.c.title,J.c.company_id,J.c.posted_on).join(J,J.c.id==I.c.job).where(I.c.job.in_(ids))).mappings()
    return [dict(id=r["job"],company=r["company_id"],title=r["title"],age=max(0,(today-r["posted_on"].date()).days),views=times.get(r["job"],0),
                 embedding=r["embedding"],facts={k:r[k] for k in (*job_fields.FACTS,"monthly_min","monthly_max","places","skills","requirements","notes")}) for r in rows]


def embeddings(db, ids):
    return {r.job:r.embedding for r in db.execute(select(I.c.job,I.c.embedding).where(I.c.job.in_(ids),I.c.embedding.is_not(None)))} if ids else {}


def attach(db, uid, who, acts):
    """Add what needs the language model: the profile vector and the centres of liked and disliked jobs."""
    who["vector"] = job_candidate.vector(who) if who["prefs"]["personalise"] else None
    if who["prefs"]["personalise"] and who["prefs"]["use_feedback"]:
        good,bad = [j for j,k,_ in acts if k!="disliked"][:20],[j for j,k,_ in acts if k=="disliked"][:20]
        found = embeddings(db,good+bad)
        centre = lambda ids: np.mean([found[i] for i in ids if i in found],axis=0) if any(i in found for i in ids) else None
        a,b = centre(good),centre(bad)
        who["taste"] = (a,b) if a is not None or b is not None else None
    return who


def role_vector(who):
    model = resume_retriever.get_model() if who["roles"] else None
    found = resume_retriever.embed_texts(model,[who["roles"][0]]) if model is not None else None
    return found[0] if found else None


def sections_of(who, job, result, anchor):
    f,rows,v = job["facts"],result["rows"],result["values"]
    must = [r for r in rows if r["importance"]=="mandatory"]
    gaps = [r for r in must if r["state"] in ("missing","studied","unsettled")]
    share = result["share"]
    out = []
    if result["eligible"]!="blocked":
        if share is not None and share>=.7 and (result["proof"] or 0)>0:
            out.append("strong")
        if any(r["state"] in job_candidate.KNOWN and any(e["source"]=="RecruitO" or "project" in e["label"].lower() for e in r["evidence"]) for r in rows):
            out.append("projects")
        if share is not None and .2<=share<.7 and 1<=len(gaps)<=4:
            out.append("prepare")
    if f["employment"]=="internship":
        out.append("internships")
    if job["age"]<=14:
        out.append("recent")
    if f["mode"]=="remote":
        out.append("remote")
    if anchor:
        out.append("similar")
    return out


def compute(db, uid, who, acts, today):
    attach(db,uid,who,acts)
    jobs = records(db,candidates(db,uid,who,today),uid,today)
    aim = role_vector(who)
    # Similar jobs start from what the candidate chose, else from what they viewed last.
    seeds = [j for j,k,_ in acts if k!="disliked"][:3] or list(db.scalars(select(W.c.job).where(W.c.user_id==uid).order_by(W.c.viewed.desc()).limit(2)))
    near = embeddings(db,seeds) if who["prefs"]["personalise"] else {}
    names = dict(db.execute(select(J.c.id,J.c.title).where(J.c.id.in_(seeds))).all()) if seeds else {}
    items = []
    for job in jobs:
        r = scoring.score(who,job,job["embedding"],scoring.cosine(aim,job["embedding"]))
        close = max(((scoring.cosine(near[s],job["embedding"]),s) for s in near if s!=job["id"] and job["embedding"] is not None),default=(0,None))
        anchor = close[1] if close[0]>=.55 else None
        rows = r["rows"]
        items.append(dict(job=job["id"],company=job["company"],views=job["views"],score=r["score"],values=r["values"],share=r["share"],eligible=r["eligible"],
            why=scoring.reasons(who,r,job),have=[x["text"] for x in rows if x["state"] in job_candidate.KNOWN][:8],
            partly=[x["text"] for x in rows if x["state"] in ("listed","related","studied")][:8],lack=[x["text"] for x in rows if x["state"] in ("missing","unsettled")][:8],
            sections=sections_of(who,job,r,anchor),like=names.get(anchor)))
    # A job the candidate cannot take under its stated rules stays out of the main list.
    order = scoring.diversify(items,{j["id"]:j["embedding"] for j in jobs})
    for i in order:
        if i["eligible"]!="blocked":
            i["sections"].insert(0,"recommended")
    return order


def ranked(db, user, today=None):
    """(candidate, items in order, computed when). Reads the cache when nothing changed."""
    today = today or now().date()
    prepare(db)
    who = job_candidate.load(db,user,today)
    acts = signals(db,user.id) if who["prefs"]["personalise"] else []
    key = basis(db,user.id,who,acts,today)
    row = db.execute(select(T["feeds"]).where(T["feeds"].c.user_id==user.id)).first()
    if row and row.basis==key:
        return who,row.items,utc(row.created).astimezone(timezone.utc)
    items = compute(db,user.id,who,acts,today)
    at = now()
    values = dict(basis=key,items=items,context={},created=at)
    db.execute(upsert(T["feeds"]).values(user_id=user.id,**values).on_conflict_do_update(index_elements=["user_id"],set_=values))
    return who,items,at


def cards(db, uid, ids, extra=None):
    """What a listing shows, in the given order."""
    if not ids:
        return []
    rows = {r["id"]:r for r in db.execute(select(J.c.id,J.c.title,J.c.location,J.c.type,J.c.experience,J.c.salary,J.c.skills,J.c.vacancies,J.c.description,J.c.deadline,deadlines.moment(db).label("closes_at"),deadlines.zone(db).label("deadline_timezone"),J.c.status,J.c.posted_on,
        J.c.company_id,C.c.name.label("company"),*[I.c[k] for k in (*job_fields.FACTS,"monthly_min","monthly_max","places","notes","sources")]).join(I,I.c.job==J.c.id).outerjoin(C,C.c.id==J.c.company_id).where(J.c.id.in_(ids))).mappings()}
    saved = {r.job:r.collection for r in db.execute(select(S.c.job,S.c.collection).where(S.c.user_id==uid,S.c.job.in_(ids)))}
    said = dict(db.execute(select(F.c.job,F.c.verdict).where(F.c.user_id==uid,F.c.job.in_(ids))).all())
    applied = set(db.scalars(select(A.c.job_id).where(A.c.user_id==uid,A.c.job_id.in_(ids))))
    moment = now()
    out = []
    for i in ids:
        r = rows.get(i)
        if r is None:
            continue
        ended = r["closes_at"] is not None and r["closes_at"]<=moment
        out.append(dict(id=i,title=r["title"],company=r["company"],company_id=r["company_id"],location=r["location"],experience=r["experience"],salary=r["salary"],skills=r["skills"] or [],
            vacancies=r["vacancies"],preview=(r["description"] or "")[:280],deadline=r["deadline"],closes_at=r["closes_at"] and r["closes_at"].astimezone(timezone.utc),deadline_timezone=r["deadline_timezone"],posted=r["posted_on"],state="closed" if r["status"]!=m.JobStatusEnum.open else "expired" if ended else "open",
            facts=job_fields.public(r),saved=i in saved,collection=saved.get(i),feedback=said.get(i),applied=i in applied,**(extra or {}).get(i,{})))
    return out


def shown(items):
    return {i["job"]:dict(match={k:i[k] for k in ("score","values","eligible","why","have","partly","lack")},like=i["like"]) for i in items}


def allocate(items):
    """Fill the sections so that a job appears once on the page. `total` still counts every job that belongs."""
    used, out = set(),{}
    belongs = {k:[i for i in items if k in i["sections"]] for k in SECTIONS}
    for k in FILL:
        room = min(6,max(2,-(-len(belongs[k])*2//5))) if k=="recommended" else 4
        out[k] = [i for i in belongs[k] if i["job"] not in used][:room]
        used |= {i["job"] for i in out[k]}
    return belongs,out


def tips(who):
    """What would make the recommendations better, only for what is missing."""
    if not who["prefs"]["personalise"]:
        return [dict(text="Personalisation is off. Jobs are ordered by your stated preferences and date only.",link="preferences")]
    out = []
    if not who["units"]:
        out.append(dict(text="Add a resume so that requirements can be checked against your work.",link="/dashboard/resume"))
    if not who["roles"]:
        out.append(dict(text="Set a target role in your preferences or your Career Roadmap.",link="preferences"))
    if not who["listed"] and not who["proven"]:
        out.append(dict(text="Add skills to your profile.",link="/dashboard/profile"))
    p = who["prefs"]
    if not (p["locations"] or p["modes"] or p["salary"]):
        out.append(dict(text="Tell RecruitO your preferred location, work mode or pay.",link="preferences"))
    return out[:3]


def feed(db, user):
    who,items,at = ranked(db,user)
    belongs,chosen = allocate(items)
    ids = [i["job"] for k in SECTIONS for i in chosen[k]]
    found = {c["id"]:c for c in cards(db,user.id,ids,shown(items))}
    out = []
    for k,(title,why) in SECTIONS.items():
        like = next((i["like"] for i in chosen[k] if i["like"]),None) if k=="similar" else None
        out.append(dict(key=k,title=title,why=f"Close to {like}, which you chose or viewed." if like else why,total=len(belongs[k]),jobs=[found[i["job"]] for i in chosen[k] if i["job"] in found]))
    return dict(sections=out,cold=job_candidate.empty(who),personalised=who["prefs"]["personalise"],tips=tips(who),computed=at,algorithm=scoring.ALGORITHM,
        weights=[dict(key=k,label=scoring.LABELS[k],weight=w) for k,w in scoring.WEIGHTS.items()],goal=who["goal"],resume=who["resume"],
        notice="The fit is a transparent ordering score. It is not an ATS score and not a chance of being hired.")


def section(db, user, key, page):
    if key not in SECTIONS:
        raise HTTPException(404,"Section not found")
    _,items,_ = ranked(db,user)
    some = [i for i in items if key in i["sections"]]
    part = some[(page-1)*PAGE:page*PAGE]
    return dict(key=key,title=SECTIONS[key][0],why=SECTIONS[key][1],total=len(some),page=page,size=PAGE,jobs=cards(db,user.id,[i["job"] for i in part],shown(part)))


def visible(db, uid, jid, today=None):
    """An open job, or one the candidate already has a relation with."""
    row = db.execute(select(J.c.id,J.c.status).where(J.c.id==jid)).first()
    if row and (row.status==m.JobStatusEnum.open or db.scalar(select(A.c.id).where(A.c.job_id==jid,A.c.user_id==uid)) or db.scalar(select(S.c.job).where(S.c.job==jid,S.c.user_id==uid))):
        return
    raise HTTPException(404,"Job not found")


def one(db, user, jid):
    """(candidate, record, result) for a single job, computed the same way as the feed."""
    visible(db,user.id,jid)
    if not db.scalar(select(I.c.job).where(I.c.job==jid)):
        job_index.refresh(db,[jid])
    today = now().date()
    who = job_candidate.load(db,user,today)
    attach(db,user.id,who,signals(db,user.id) if who["prefs"]["personalise"] else [])
    job = records(db,[jid],user.id,today)[0]
    return who,job,scoring.score(who,job,job["embedding"],scoring.cosine(role_vector(who),job["embedding"]))


def similar(db, user, jid, most=6):
    visible(db,user.id,jid)
    mine = embeddings(db,[jid]).get(jid)
    if mine is None:
        return []
    db.execute(sql("set local hnsw.ef_search = 200"))
    far = I.c.embedding.cosine_distance(mine)
    rows = db.execute(select(J.c.id,(literal(1)-far).label("near")).join(I,I.c.job==J.c.id).where(wanted(db,user.id),J.c.id!=jid,I.c.embedding.is_not(None)).order_by(far).limit(most)).all()
    return cards(db,user.id,[r.id for r in rows if r.near>=.4])


def viewed(db, uid, jid):
    visible(db,uid,jid)
    db.execute(upsert(W).values(user_id=uid,job=jid,viewed=now()).on_conflict_do_update(index_elements=["user_id","job"],set_=dict(times=W.c.times+1,viewed=now())))
    old = select(W.c.job).where(W.c.user_id==uid).order_by(W.c.viewed.desc()).offset(100)
    db.execute(W.delete().where(W.c.user_id==uid,W.c.job.in_(old)))


# Explanations, preparation and simulation -----------------------------------

def preparation(db, rows, checks=()):
    """Concrete next steps for each gap, taken from the roadmap and project library."""
    gaps = [r for r in rows if r["kind"]=="skill" and r["state"] not in job_candidate.KNOWN and r["importance"]!="mentioned" or r["kind"]=="skill" and r["state"] in ("missing","unsettled")]
    known = resume_evidence.learning(db,list(dict.fromkeys(n for r in gaps for n in r["skills"][:1]))) if gaps else {}
    out = []
    for r in gaps[:12]:
        k = known.get(r["skills"][0],dict(topic=None,projects=[]))
        steps = []
        if r["state"] in ("listed","related","studied","unsettled"):
            steps.append("You may already know this. Show it with an assessment, a project or a resume entry that says how you used it.")
        if k["topic"]:
            steps += [f"Study {k['topic']} in your Career Roadmap.",f"Take a {k['topic']} practice assessment."]
        if k["projects"]:
            steps.append("Build "+" or ".join(p["title"] for p in k["projects"])+".")
        if not steps:
            steps.append("RecruitO has no material for this yet. Use the official documentation and build something small with it.")
        out.append(dict(requirement=r["text"],importance=r["importance"],state=r["state"],skill=r["skills"][0],topic=k["topic"],projects=k["projects"],steps=steps))
    return out


def detail(db, user, jid):
    who,job,result = one(db,user,jid)
    rows = [job_candidate.judge(who,r) for r in job["facts"]["requirements"]]
    card = cards(db,user.id,[jid],{jid:dict(match=dict(score=result["score"],values=result["values"],eligible=result["eligible"],why=scoring.reasons(who,result,job)))})[0]
    proof = {}
    for r in rows:
        for e in r["evidence"]:
            if r["state"] in job_candidate.KNOWN and (e["source"]=="RecruitO" or "project" in e["label"].lower()):
                proof.setdefault((e["source"],e["label"]),dict(source=e["source"],label=e["label"],text=e["text"],supports=[]))["supports"].append(r["text"])
    description = db.scalar(select(J.c.description).where(J.c.id==jid))
    return dict(card,description=description or "",requirements=rows,counts=tally(rows),eligibility=dict(status=result["eligible"],checks=result["checks"]),
        preferences=[dict(name=k,fits=None if v is None else v>=.5) for k,v in result["preferences"].items()],
        parts=[dict(key=k,label=scoring.LABELS[k],weight=w,value=result["values"][k],counted=result["counted"][k],points=round(100*w*result["counted"][k],1)) for k,w in scoring.WEIGHTS.items()],
        factor=result["factor"],projects=list(proof.values()),preparation=preparation(db,rows),states=job_candidate.STATES,
        notice="This explains how RecruitO ordered the job. It is not an ATS score and not a chance of being hired.")


def tally(rows):
    out = {}
    for level in scoring.ASKED:
        some = [r for r in rows if r["kind"]=="skill" and r["importance"]==level]
        out[level] = dict(total=len(some),shown=sum(r["state"] in job_candidate.KNOWN for r in some),partly=sum(r["state"] in ("related","listed","studied") for r in some))
    return out


def simulate(db, user, jid, study, prove, projects):
    """Coverage now, and coverage if the chosen work were done. Nothing is stored."""
    who,job,result = one(db,user,jid)
    asked = [r for r in job["facts"]["requirements"] if r["kind"]=="skill"]
    library = {r.key:r for r in db.execute(select(m.project_tables["catalog"]).where(m.project_tables["catalog"].c.key.in_(projects or [""])))}
    if set(projects)-set(library):
        raise HTTPException(422,"Choose projects from the library")
    links = m.project_tables["catalog_skills"]
    builds = {k:[terms.canonical(s) for s in db.scalars(select(links.c.skill).where(links.c.project==k,links.c.kind=="develops").order_by(links.c.skill))] for k in library}
    names = {n for r in asked for n in r["skills"]}
    study,prove = {terms.canonical(s) for s in study},{terms.canonical(s) for s in prove}
    if (study|prove)-names:
        raise HTTPException(422,"Choose skills that this job asks for")
    # Studying makes a skill something you can claim. Only checked work or a project counts as shown.
    after = {**{n:"listed" for n in study},**{n:"proven" for n in prove},**{n:"shown" for v in builds.values() for n in v if n in names and n not in prove}}
    now_rows, then_rows, changes = [],[],[]
    for r in asked:
        row = job_candidate.judge(who,r)
        best = max((after[n] for n in r["skills"] if n in after),key=lambda s:job_candidate.CREDIT[s],default=None)
        state = best if best and job_candidate.CREDIT[best]>job_candidate.CREDIT[row["state"]] else row["state"]
        now_rows.append(row)
        then_rows.append(dict(row,state=state))
        if state!=row["state"]:
            changes.append(dict(requirement=r["text"],importance=r["importance"],before=row["state"],after=state))
    show = lambda rows: dict(coverage=round(scoring.coverage(rows)*100) if rows else None,counts=tally(rows),states={r["text"]:r["state"] for r in rows})
    left = [r["text"] for r in then_rows if r["importance"]=="mandatory" and r["state"] not in job_candidate.KNOWN]
    return dict(current=show(now_rows),hypothetical=show(then_rows),changes=changes,remaining=left,projects=[dict(key=k,title=v.title,hours=v.hours,builds=[terms.label(n) for n in builds[k]]) for k,v in library.items()],
        eligibility=dict(status=result["eligible"],checks=result["checks"]),
        notice="Hypothetical. It assumes the work is finished and successful. Your skill evidence was not changed, eligibility rules still apply, and this does not predict a hiring decision.")


# Comparison -----------------------------------------------------------------

CRITERIA = dict(compensation="Pay",location="Location and work mode",skills="Skills you cover",eligibility="Eligibility",experience="Experience asked",deadline="Time left to apply",preparation="Little preparation needed")


def compare(db, user, ids, weights):
    """Side by side facts. The total uses the candidate's own weights, and an unknown value counts as PRIOR."""
    data = [one(db,user,i) for i in ids]
    view = {c["id"]:c for c in cards(db,user.id,ids)}
    top = max((x for _,j,_ in data for x in (j["facts"]["monthly_max"],j["facts"]["monthly_min"]) if x is not None),default=None)
    total = sum(weights.values()) or 1
    out = []
    for who,job,r in data:
        f,card = job["facts"],view[job["id"]]
        gaps = [x for x in r["rows"] if x["state"] not in job_candidate.KNOWN]
        best = f["monthly_max"] if f["monthly_max"] is not None else f["monthly_min"]
        days = None if not card["deadline"] else -1 if card["state"]=="expired" else (card["deadline"]-now().astimezone(ZoneInfo(card["deadline_timezone"] or deadlines.DEFAULT)).date()).days
        place = {k:v for k,v in r["preferences"].items() if k in ("Location","Work mode")}
        placed = [v for v in place.values() if v is not None]
        need,have = f["years_min"],who["months"]/12
        cells = dict(
            compensation=(scoring.clip(best/top) if best is not None and top else None,card["facts"]["pay"] or "Not stated"),
            location=(sum(placed)/len(placed) if placed else None," · ".join(dict.fromkeys(filter(None,(card["location"],card["facts"]["mode_label"])))) or "Not stated"),
            skills=(r["share"],"Not stated" if not r["rows"] else f"{sum(x['state'] in job_candidate.KNOWN for x in r['rows'])} of {len(r['rows'])} shown"),
            eligibility=(dict(ok=1.,unclear=.5,blocked=0.)[r["eligible"]],dict(ok="No conflict found",unclear="Check the details",blocked="A stated rule is not met")[r["eligible"]]),
            experience=(None if need is None else 1. if have>=need else scoring.clip(1-(need-have)/3),"Not stated" if need is None else "No experience needed" if need==0 else f"{need:g} or more years"),
            deadline=(None if days is None else scoring.clip(days/21),"Not stated" if days is None else "Passed" if days<0 else f"{days} day{'s'*(days!=1)} left"),
            preparation=(None if not r["rows"] else scoring.clip(1-len(gaps)/5),"Unknown" if not r["rows"] else f"{len(gaps)} skill{'s'*(len(gaps)!=1)} to show or learn"))
        score = sum(weights[k]*(scoring.PRIOR if v is None else v) for k,(v,_) in cells.items())/total
        parts = sorted(((weights[k]*(scoring.PRIOR if v is None else v)/total,k) for k,(v,_) in cells.items()),reverse=True)
        out.append(dict(job=card,score=round(100*score),cells={k:dict(value=None if v is None else round(v,3),text=t,points=round(100*weights[k]*(scoring.PRIOR if v is None else v)/total,1)) for k,(v,t) in cells.items()},
            have=[x["text"] for x in r["rows"] if x["state"] in job_candidate.KNOWN],gaps=[x["text"] for x in gaps],checks=r["checks"],strongest=[CRITERIA[k] for p,k in parts[:2] if p>0],preparation=preparation(db,r["rows"])[:5]))
    order = sorted(out,key=lambda x:-x["score"])
    lead = None
    if len(order)>1 and order[0]["score"]>order[1]["score"]:
        a,b = order[0],order[1]
        gain = sorted(((a["cells"][k]["points"]-b["cells"][k]["points"],CRITERIA[k]) for k in CRITERIA),reverse=True)
        lead = f"With your weights, {a['job']['title']} comes first, mainly for {scoring.join([n.lower() for g,n in gain[:2] if g>0])}."
    unknown = sorted({CRITERIA[k] for x in out for k,c in x["cells"].items() if c["value"] is None and weights[k]})
    return dict(jobs=out,criteria=CRITERIA,weights=weights,explanation=lead or "With your weights, no job is clearly ahead.",
        unknown=f"Unknown for at least one job, because the listing or your preferences do not say: {', '.join(unknown).lower()}. An unknown value counts as {round(100*scoring.PRIOR)}%, below average." if unknown else None)

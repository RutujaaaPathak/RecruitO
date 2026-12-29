"""Personal job discovery. Candidate-only, private responses. Employers never see any of it."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.exc import IntegrityError

from app import models as m
from app.models import discovery_tables as T
from app.rate_limit import check_cost
from app.routes.roadmap import DB, Candidate, private, roadmap_capacity
from app.services import job_alerts, job_candidate, job_feed as feed, job_index, job_score as scoring, job_search
from app.services.roadmap import now


def available(db: DB):
    if not job_index.ready(db):
        raise HTTPException(503,"Personal recommendations are not available yet. The database update 0038_job_discovery is pending.")


router = APIRouter(prefix="/discovery",tags=["job discovery"],dependencies=[Depends(roadmap_capacity),Depends(private),Depends(available)])
P, G, S, F, H, W, Q = (T[k] for k in ("preferences","collections","saved","feedback","hidden","views","searches"))
Word = Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=80)]
Name = Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=60)]
Mode = Literal["remote","hybrid","onsite"]
Kind = Literal["full_time","part_time","internship","contract"]
Page = Annotated[int,Query(ge=1,le=500)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Filters(Strict):
    role: Word | None = None
    skills: list[Word] = Field(default_factory=list,max_length=15)
    locations: list[Word] = Field(default_factory=list,max_length=5)
    salary: float | None = Field(None,ge=0,le=1e8)
    experience: float | None = Field(None,ge=0,le=50)
    graduation: int | None = Field(None,ge=1980,le=2100)
    employment: list[Kind] = Field(default_factory=list,max_length=4)
    modes: list[Mode] = Field(default_factory=list,max_length=3)


class Search(Strict):
    query: Annotated[str,StringConstraints(strip_whitespace=True,max_length=400)] = ""
    filters: Filters | None = None
    allow_ai: bool = False
    page: int = Field(1,ge=1,le=40)


class Alerts(Strict):
    matching: bool = True
    companies: bool = True
    internships: bool = False
    deadlines: bool = True
    eligible: bool = True
    demonstrated: bool = True


class Preferences(Strict):
    roles: list[Word] = Field(default_factory=list,max_length=5)
    locations: list[Word] = Field(default_factory=list,max_length=8)
    modes: list[Mode] = Field(default_factory=list,max_length=3)
    employment: list[Kind] = Field(default_factory=list,max_length=4)
    salary: float | None = Field(None,ge=0,le=1e8)
    graduation: int | None = Field(None,ge=1980,le=2100)
    companies: list[int] = Field(default_factory=list,max_length=50)
    personalise: bool = True
    use_feedback: bool = True
    alerts: Alerts = Alerts()
    alerts_on: bool | None = None


class Save(Strict):
    collection: int | None = None
    note: Annotated[str,StringConstraints(strip_whitespace=True,max_length=500)] = ""


class Collection(Strict):
    name: Name


class Verdict(Strict):
    verdict: Literal["good","bad","hidden"]
    reason: Annotated[str,StringConstraints(strip_whitespace=True,max_length=200)] | None = None


class Simulation(Strict):
    study: list[Word] = Field(default_factory=list,max_length=15)
    prove: list[Word] = Field(default_factory=list,max_length=15)
    projects: list[Word] = Field(default_factory=list,max_length=5)


class Weights(Strict):
    compensation: int = Field(3,ge=0,le=5)
    location: int = Field(3,ge=0,le=5)
    skills: int = Field(4,ge=0,le=5)
    eligibility: int = Field(4,ge=0,le=5)
    experience: int = Field(2,ge=0,le=5)
    deadline: int = Field(1,ge=0,le=5)
    preparation: int = Field(3,ge=0,le=5)


class Compare(Strict):
    jobs: list[int] = Field(min_length=2,max_length=4)
    weights: Weights | None = None

    @model_validator(mode="after")
    def usable(self):
        if len(set(self.jobs))!=len(self.jobs):
            raise ValueError("Choose different jobs")
        if self.weights and not any(self.weights.model_dump().values()):
            raise ValueError("Give at least one criterion some weight")
        return self


class SavedSearch(Strict):
    name: Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=80)]
    query: Annotated[str,StringConstraints(strip_whitespace=True,max_length=400)] = ""
    filters: Filters
    alert: bool = False


class SearchAlert(Strict):
    alert: bool


def commit(db, out=None):
    db.commit()
    return out if out is not None else dict(ok=True)


# Feed and search ------------------------------------------------------------

@router.get("/feed")
def home(db: DB, user: Candidate):
    return commit(db,feed.feed(db,user))


@router.get("/sections/{key}")
def one_section(key: str, db: DB, user: Candidate, page: Page = 1):
    return commit(db,feed.section(db,user,key,page))


@router.post("/search")
def search(data: Search, db: DB, user: Candidate):
    check_cost("search",user.id)
    if not data.query and data.filters is None:
        raise HTTPException(422,"Type what you are looking for or choose a filter")
    return commit(db,job_search.find(db,user,data.query,data.filters.model_dump() if data.filters else None,data.allow_ai,data.page))


@router.get("/jobs/{jid}")
def job(jid: int, db: DB, user: Candidate):
    out = feed.detail(db,user,jid)
    feed.viewed(db,user.id,jid)
    return commit(db,out)


@router.get("/jobs/{jid}/similar")
def like(jid: int, db: DB, user: Candidate):
    return dict(jobs=feed.similar(db,user,jid))


@router.post("/jobs/{jid}/simulate")
def simulate(jid: int, data: Simulation, db: DB, user: Candidate):
    if not (data.study or data.prove or data.projects):
        raise HTTPException(422,"Choose at least one skill or project")
    out = feed.simulate(db,user,jid,data.study,data.prove,data.projects)
    db.rollback()       # A simulation never changes anything.
    return out


@router.post("/compare")
def compare(data: Compare, db: DB, user: Candidate):
    weights = data.weights.model_dump() if data.weights else Weights(**job_candidate.preferences(db,user.id)["weights"]).model_dump()
    out = feed.compare(db,user,data.jobs,weights)
    if data.weights:
        write(db,user.id,weights=weights)
    return commit(db,out)


# Preferences ----------------------------------------------------------------

def write(db, uid, **values):
    first = dict(job_candidate.EMPTY,alerts=job_candidate.DEFAULT_ALERTS,**{})
    db.execute(upsert(P).values(user_id=uid,**dict(first,**values),updated=now()).on_conflict_do_update(index_elements=["user_id"],set_=dict(values,updated=now())))


@router.get("/preferences")
def preferences(db: DB, user: Candidate):
    p = job_candidate.preferences(db,user.id)
    chosen = [dict(id=c.id,name=c.name) for c in db.query(m.Company).filter(m.Company.id.in_(p["companies"]))] if p["companies"] else []
    who = job_candidate.load(db,user)
    return dict({k:v for k,v in p.items() if k!="weights"},companies=chosen,alerts_on=job_alerts.on(user),email=bool((user.account_preferences or {}).get("email_notifications")),alert_kinds=job_alerts.KINDS,
        read=dict(graduation=who["graduation"] if who["graduation_from"]=="resume" else None,goal=who["goal"]["role"] if who["goal"] else None))


@router.put("/preferences")
def set_preferences(data: Preferences, db: DB, user: Candidate):
    values = data.model_dump(exclude={"alerts_on"})
    values["companies"] = sorted(set(values["companies"]))
    if db.query(m.Company.id).filter(m.Company.id.in_(values["companies"])).count()!=len(values["companies"]):
        raise HTTPException(422,"Choose companies from the list")
    write(db,user.id,**values)
    if data.alerts_on is not None and data.alerts_on!=job_alerts.on(user):
        user = db.merge(user)
        user.account_preferences = dict(user.account_preferences or {},job_alerts=data.alerts_on)
    job_alerts.soon(db,user.id)
    db.commit()
    return preferences(db,user)


@router.get("/companies")
def companies(db: DB, user: Candidate, q: Annotated[str,Query(max_length=60)] = ""):
    """Companies with a listing, for choosing preferred ones."""
    word = q.strip().replace("\\","\\\\").replace("%","\\%").replace("_","\\_")
    rows = db.query(m.Company.id,m.Company.name).filter(m.Company.name.ilike(f"%{word}%"),m.Company.id.in_(select(m.Job.company_id))).order_by(m.Company.name).limit(20)
    return [dict(id=r.id,name=r.name) for r in rows]


@router.get("/signals")
def signals(db: DB, user: Candidate):
    """Everything that shapes the recommendations, so the candidate can check and remove it."""
    who = job_candidate.load(db,user)
    acts = feed.signals(db,user.id)
    names = dict(db.execute(select(m.Job.id,m.Job.title).where(m.Job.id.in_([j for j,_,_ in acts]))).all()) if acts else {}
    label = job_candidate.terms.label
    return dict(personalise=who["prefs"]["personalise"],use_feedback=who["prefs"]["use_feedback"],resume=who["resume"],goal=who["goal"],roles=who["roles"],proven=[label(n) for n in who["proven"]],partial=[label(n) for n in who["partial"]],
        listed=[label(n) for n in who["listed"]],studied=[label(n) for n in who["studied"]],months=who["months"],graduation=who["graduation"],
        actions=[dict(job=j,title=names.get(j),kind=k,at=at) for j,k,at in acts][:100],notused=["Name, gender, photo, age and college name are never used.","Mock interview, proctoring and warning records are never used."])


# Saved jobs, feedback and history -------------------------------------------

def exists(db, jid):
    if not db.scalar(select(m.Job.id).where(m.Job.id==jid)):
        raise HTTPException(404,"Job not found")


def own_collection(db, uid, cid):
    if not db.scalar(select(G.c.id).where(G.c.id==cid,G.c.user_id==uid)):
        raise HTTPException(404,"Collection not found")


@router.get("/saved")
def saved(db: DB, user: Candidate):
    feed.prepare(db)
    rows = db.execute(select(S).where(S.c.user_id==user.id).order_by(S.c.created.desc(),S.c.job.desc()).limit(200)).all()
    job_index.refresh(db,[r.job for r in rows if not db.scalar(select(T["index"].c.job).where(T["index"].c.job==r.job))])
    extra = {r.job:dict(note=r.note,saved_at=r.created) for r in rows}
    counts = dict(db.execute(select(S.c.collection,func.count()).where(S.c.user_id==user.id).group_by(S.c.collection)).all())
    return commit(db,dict(jobs=feed.cards(db,user.id,[r.job for r in rows],extra),
        collections=[dict(id=g.id,name=g.name,jobs=counts.get(g.id,0)) for g in db.execute(select(G).where(G.c.user_id==user.id).order_by(G.c.name))]))


@router.put("/saved/{jid}")
def save(jid: int, data: Save, db: DB, user: Candidate):
    feed.visible(db,user.id,jid)
    if data.collection:
        own_collection(db,user.id,data.collection)
    if db.scalar(select(func.count()).select_from(S).where(S.c.user_id==user.id,S.c.job!=jid))>=200:
        raise HTTPException(409,"You have saved 200 jobs. Remove one first.")
    values = data.model_dump(exclude_unset=True)          # Only what was sent changes, so a note never undoes a collection.
    row = upsert(S).values(user_id=user.id,job=jid,collection=data.collection,note=data.note)
    keys = ["user_id","job"]
    db.execute(row.on_conflict_do_update(index_elements=keys,set_=values) if values else row.on_conflict_do_nothing(index_elements=keys))
    return commit(db)


@router.delete("/saved/{jid}")
def unsave(jid: int, db: DB, user: Candidate):
    db.execute(delete(S).where(S.c.user_id==user.id,S.c.job==jid))
    return commit(db)


@router.post("/collections",status_code=201)
def add_collection(data: Collection, db: DB, user: Candidate):
    if db.scalar(select(func.count()).select_from(G).where(G.c.user_id==user.id))>=30:
        raise HTTPException(409,"You have 30 collections. Delete one first.")
    try:
        cid = db.execute(insert(G).values(user_id=user.id,name=data.name).returning(G.c.id)).scalar()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,"You already have a collection with this name") from None
    return commit(db,dict(id=cid,name=data.name,jobs=0))


@router.patch("/collections/{cid}")
def rename_collection(cid: int, data: Collection, db: DB, user: Candidate):
    own_collection(db,user.id,cid)
    try:
        db.execute(update(G).where(G.c.id==cid).values(name=data.name))
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,"You already have a collection with this name") from None
    return commit(db)


@router.delete("/collections/{cid}")
def remove_collection(cid: int, db: DB, user: Candidate):
    """The jobs stay saved, without a collection."""
    own_collection(db,user.id,cid)
    db.execute(delete(G).where(G.c.id==cid))
    return commit(db)


@router.put("/feedback/{jid}")
def give_feedback(jid: int, data: Verdict, db: DB, user: Candidate):
    feed.visible(db,user.id,jid)
    values = dict(verdict=data.verdict,reason=data.reason,updated=now())
    db.execute(upsert(F).values(user_id=user.id,job=jid,**values).on_conflict_do_update(index_elements=["user_id","job"],set_=values))
    return commit(db)


@router.delete("/feedback/{jid}")
def remove_feedback(jid: int, db: DB, user: Candidate):
    db.execute(delete(F).where(F.c.user_id==user.id,F.c.job==jid))
    return commit(db)


@router.delete("/feedback")
def reset_feedback(db: DB, user: Candidate):
    db.execute(delete(F).where(F.c.user_id==user.id))
    return commit(db)


@router.get("/dismissed")
def dismissed(db: DB, user: Candidate):
    """Jobs and companies the candidate hid, so that every choice can be undone."""
    rows = db.execute(select(F.c.job,F.c.verdict,F.c.reason,m.Job.title).join(m.Job,m.Job.id==F.c.job).where(F.c.user_id==user.id,F.c.verdict!="good").order_by(F.c.updated.desc()).limit(200))
    firms = db.execute(select(H.c.company,m.Company.name).join(m.Company,m.Company.id==H.c.company).where(H.c.user_id==user.id).order_by(m.Company.name))
    return dict(jobs=[dict(id=r.job,title=r.title,verdict=r.verdict,reason=r.reason) for r in rows],companies=[dict(id=r.company,name=r.name) for r in firms])


@router.put("/hidden/{cid}")
def hide(cid: int, db: DB, user: Candidate):
    if not db.scalar(select(m.Company.id).where(m.Company.id==cid)):
        raise HTTPException(404,"Company not found")
    db.execute(upsert(H).values(user_id=user.id,company=cid).on_conflict_do_nothing())
    return commit(db)


@router.delete("/hidden/{cid}")
def unhide(cid: int, db: DB, user: Candidate):
    db.execute(delete(H).where(H.c.user_id==user.id,H.c.company==cid))
    return commit(db)


@router.get("/recent")
def recent(db: DB, user: Candidate):
    rows = db.execute(select(W.c.job,W.c.viewed).join(m.Job,m.Job.id==W.c.job).where(W.c.user_id==user.id).order_by(W.c.viewed.desc()).limit(20)).all()
    return dict(jobs=feed.cards(db,user.id,[r.job for r in rows],{r.job:dict(viewed_at=r.viewed) for r in rows}))


@router.delete("/recent")
def clear_recent(db: DB, user: Candidate):
    db.execute(delete(W).where(W.c.user_id==user.id))
    return commit(db)


# Saved searches and alerts --------------------------------------------------

@router.get("/searches")
def searches(db: DB, user: Candidate):
    rows = db.execute(select(Q).where(Q.c.user_id==user.id).order_by(Q.c.created.desc(),Q.c.id.desc())).all()
    return [dict(id=r.id,name=r.name,query=r.query,filters=r.filters,alert=r.alert,created=r.created,reading=job_search.describe(r.filters)) for r in rows]


@router.post("/searches",status_code=201)
def add_search(data: SavedSearch, db: DB, user: Candidate):
    if db.scalar(select(func.count()).select_from(Q).where(Q.c.user_id==user.id))>=20:
        raise HTTPException(409,"You have saved 20 searches. Delete one first.")
    sid = db.execute(insert(Q).values(user_id=user.id,**data.model_dump()).returning(Q.c.id)).scalar()
    return commit(db,dict(id=sid))


@router.patch("/searches/{sid}")
def change_search(sid: int, data: SearchAlert, db: DB, user: Candidate):
    if not db.execute(update(Q).where(Q.c.id==sid,Q.c.user_id==user.id).values(alert=data.alert)).rowcount:
        raise HTTPException(404,"Saved search not found")
    return commit(db)


@router.delete("/searches/{sid}")
def remove_search(sid: int, db: DB, user: Candidate):
    if not db.execute(delete(Q).where(Q.c.id==sid,Q.c.user_id==user.id)).rowcount:
        raise HTTPException(404,"Saved search not found")
    return commit(db)


@router.get("/alerts")
def alerts(db: DB, user: Candidate):
    return dict(on=job_alerts.on(user),kinds=job_alerts.KINDS|dict(searches="Saved searches"),items=job_alerts.listing(db,user.id))

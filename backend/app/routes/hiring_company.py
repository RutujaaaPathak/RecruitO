"""Company endpoints for discovery, teams, workflows, interviews, feedback, offers and analytics.

Every endpoint names the permission it needs. The company always comes from the signed-in account, never from
the request.
"""
from datetime import date, datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.routing import APIRoute
from pydantic import AwareDatetime, BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator, model_validator
from sqlalchemy.exc import IntegrityError

from app.rate_limit import check_cost
from app.routes.job_discovery import Kind, Mode, Name, Page, Word
from app.routes.roadmap import DB, private, roadmap_capacity
from app.services import scheduling
from app.services.hiring import analytics, assistant, events, invitations, offers, optimizer, planner, pools, quality, rounds, scorecards, stage_tests, talent, talent_search as search, teams, tracking, workflow
from app.auth import get_current_user


class Guarded(APIRoute):
    """Two people doing the same thing at once end in a unique constraint. That is a conflict, not a crash."""
    def get_route_handler(self):
        work = super().get_route_handler()

        async def handler(request):
            try:
                return await work(request)
            except IntegrityError:
                raise HTTPException(409,"Someone else changed this at the same time. Reload and try again.") from None
        return handler


router = APIRouter(prefix="/hiring",tags=["hiring"],dependencies=[Depends(roadmap_capacity),Depends(private)],route_class=Guarded)
A = teams.allow
Long = Annotated[str,StringConstraints(strip_whitespace=True,max_length=4000)]
Note = Annotated[str,StringConstraints(strip_whitespace=True,max_length=1000)]
Said = Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=4000)]
Key = Annotated[str,StringConstraints(strip_whitespace=True,min_length=8,max_length=60)]
Id = Annotated[int,Field(gt=0,lt=2**31)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def done(db, value=None):
    db.commit()
    return {"ok":True} if value is None else value


# Access and team ---------------------------------------------------------------

@router.get("/access")
def access(db: DB, user=Depends(get_current_user)):
    """What this account may do. The page uses it for navigation, the server checks again on every request."""
    c = teams.context(db,user,False)
    return dict(company=dict(id=c.company.id,name=c.company.name,active=teams.running(c.company)),role=c.role,label=teams.LABELS[c.role],permissions=sorted(c.can))


class Token(Strict):
    token: Annotated[str,StringConstraints(strip_whitespace=True,min_length=20,max_length=100)]


@router.post("/team/join")
def join(data: Token, db: DB, user=Depends(get_current_user)):
    company = teams.accept(db,user,data.token)
    return done(db,dict(company=company))


@router.post("/team/leave")
def leave(db: DB, user=Depends(get_current_user)):
    teams.require(db)
    row = teams.membership(db,user)
    if not row:
        raise HTTPException(409,"You are not a member of a team.")
    teams.end(db,row)
    teams.audit(db,row.company,user.id,"left","team",row.id)
    return done(db)


@router.get("/team")
def team(db: DB, c=Depends(A("view","evaluate"))):
    data = teams.team(db,c)
    if "team" not in c.can:         # Colleagues are listed by name and role only.
        data["owner"].pop("email")
        for x in data["members"]:
            x.pop("email")
        data["members"] = [x for x in data["members"] if x["status"]=="active"]
    return data


class Invite(Strict):
    email: EmailStr
    role: Literal["hiring_manager","recruiter","technical_interviewer","hr_interviewer","viewer"]


@router.post("/team/invites",status_code=201)
def invite_member(data: Invite, db: DB, c=Depends(A("team"))):
    return done(db,teams.invite(db,c,data.email,data.role))


@router.delete("/team/invites/{iid}")
def revoke(iid: int, db: DB, c=Depends(A("team"))):
    teams.revoke_invite(db,c,iid)
    return done(db)


class Role(Strict):
    role: Literal["hiring_manager","recruiter","technical_interviewer","hr_interviewer","viewer"]


@router.put("/team/members/{mid}")
def change_role(mid: int, data: Role, db: DB, c=Depends(A("team"))):
    teams.change(db,c,mid,data.role)
    return done(db)


@router.delete("/team/members/{mid}")
def remove_member(mid: int, db: DB, c=Depends(A("team"))):
    teams.remove(db,c,mid)
    return done(db)


@router.get("/audit")
def audit(db: DB, page: Page=1, c=Depends(A("team"))):
    return teams.trail(db,c,page)


@router.get("/failures")
def failures(db: DB, c=Depends(A("team"))):
    return events.failures(db,c.company.id)


@router.post("/failures/{eid}/retry")
def retry(eid: int, db: DB, c=Depends(A("team"))):
    if not events.retry(db,c.company.id,eid):
        raise HTTPException(404,"Failed event not found")
    return done(db)


# Discover talent ----------------------------------------------------------------

class Filters(Strict):
    role: Word | None = None
    about: Annotated[str,StringConstraints(strip_whitespace=True,max_length=300)] | None = None
    required: list[Word] = Field(default_factory=list,max_length=20)
    preferred: list[Word] = Field(default_factory=list,max_length=20)
    modes: list[Mode] = Field(default_factory=list,max_length=3)
    locations: list[Word] = Field(default_factory=list,max_length=5)
    employment: list[Kind] = Field(default_factory=list,max_length=4)
    experience: float | None = Field(None,ge=0,le=50)
    graduation_from: int | None = Field(None,ge=1980,le=2100)
    graduation_to: int | None = Field(None,ge=1980,le=2100)
    available: date | None = None
    notice: int | None = Field(None,ge=0,le=365)
    budget: float | None = Field(None,ge=0,le=1e8)
    domains: list[Literal[*search.DOMAINS]] = Field(default_factory=list,max_length=5)
    proven: bool = False

    def plain(self):
        return self.model_dump(mode="json")


class Search(Strict):
    query: Annotated[str,StringConstraints(strip_whitespace=True,max_length=400)] = ""
    filters: Filters | None = None
    job: Id | None = None
    sort: Literal["match","recent","experience"] = "match"
    page: int = Field(1,ge=1,le=40)


@router.post("/talent/search")
def find(data: Search, db: DB, c=Depends(A("discover"))):
    """Words become filters once. After that the page sends the filters, so an edit is never re-read as words."""
    check_cost("search",c.user.id)
    notes, rows, words, meaning = [],None,"",None
    job = pools.own_job(db,c,data.job)
    if data.filters is not None:
        f = data.filters.plain()
    elif job:
        f = None
    else:
        f,notes = search.parse(data.query)
    if job:
        own,rows,words,meaning = search.for_job(db,job)
        f = f or own
    return done(db,dict(search.search(db,c,f,rows,words,meaning,data.page,data.sort),notes=notes,job=dict(id=job.id,title=job.title) if job else None))


@router.get("/talent/recommended")
def recommended(db: DB, c=Depends(A("discover"))):
    """The best few for each open vacancy."""
    from app import models as m
    jobs = db.query(m.Job).filter(m.Job.company_id==c.company.id,m.Job.status==m.JobStatusEnum.open).order_by(m.Job.id.desc()).limit(4).all()
    out = []
    for job in jobs:
        f,rows,words,meaning = search.for_job(db,job)
        got = search.search(db,c,f,rows,words,meaning,size=3)
        out.append(dict(job=dict(id=job.id,title=job.title),total=got["total"],candidates=got["candidates"]))
    return done(db,out)


@router.get("/talent/recent")
def recent(db: DB, c=Depends(A("discover"))):
    return pools.viewed(db,c)


class Several(Strict):
    candidates: list[Id] = Field(min_length=2,max_length=4)
    job: Id

    @field_validator("candidates")
    @classmethod
    def different(cls, v):
        if len(set(v))!=len(v):
            raise ValueError("Choose different candidates.")
        return v


@router.post("/talent/compare")
def compare(data: Several, db: DB, c=Depends(A("discover"))):
    return done(db,search.compare(db,c,data.candidates,pools.own_job(db,c,data.job)))


@router.get("/talent/{uid}")
def profile(uid: int, db: DB, job: int | None=None, c=Depends(A("discover"))):
    data = search.explain(db,c,uid,pools.own_job(db,c,job))
    talent.seen(db,c,uid)
    return done(db,dict(data,contact=talent.contact(db,c.company.id,uid),pools=pools.holding(db,c,uid)))


class Question(Strict):
    question: Annotated[str,StringConstraints(strip_whitespace=True,min_length=3,max_length=400)]
    job: Id | None = None


@router.post("/talent/{uid}/ask")
def ask_about(uid: int, data: Question, db: DB, c=Depends(A("discover"))):
    return done(db,search.answer(db,c,uid,data.question,pools.own_job(db,c,data.job)))


class Pool(Strict):
    name: Name
    note: Note = ""
    job: Id | None = None


@router.get("/pools")
def list_pools(db: DB, c=Depends(A("pools"))):
    pools.saved(db,c)
    return done(db,pools.listing(db,c))


@router.post("/pools",status_code=201)
def new_pool(data: Pool, db: DB, c=Depends(A("pools"))):
    return done(db,dict(id=pools.write(db,c,data.name,data.note,data.job)))


@router.put("/pools/{pid}")
def edit_pool(pid: int, data: Pool, db: DB, c=Depends(A("pools"))):
    pools.write(db,c,data.name,data.note,data.job,pid)
    return done(db)


@router.delete("/pools/{pid}")
def delete_pool(pid: int, db: DB, c=Depends(A("pools"))):
    pools.remove(db,c,pid)
    return done(db)


@router.get("/pools/{pid}")
def show_pool(pid: int, db: DB, tag: str | None=Query(None,max_length=30), text: str=Query("",max_length=80), page: Page=1, c=Depends(A("pools"))):
    return pools.detail(db,c,pid,tag,text,page)


class Entry(Strict):
    note: Note | None = None
    tags: list[Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=30)]] | None = Field(None,max_length=10)


@router.put("/pools/{pid}/candidates/{uid}")
def put(pid: int, uid: int, data: Entry, db: DB, c=Depends(A("pools"))):
    return done(db,dict(added=pools.put(db,c,pid,uid,data.note,data.tags)))


@router.delete("/pools/{pid}/candidates/{uid}")
def take(pid: int, uid: int, db: DB, c=Depends(A("pools"))):
    pools.take(db,c,pid,uid)
    return done(db)


@router.put("/saved/{uid}")
def save(uid: int, db: DB, c=Depends(A("pools"))):
    return done(db,dict(added=pools.put(db,c,pools.saved(db,c),uid)))


@router.delete("/saved/{uid}")
def unsave(uid: int, db: DB, c=Depends(A("pools"))):
    pools.take(db,c,pools.saved(db,c),uid)
    return done(db)


class Keep(Strict):
    name: Name
    query: Annotated[str,StringConstraints(strip_whitespace=True,max_length=400)] = ""
    filters: Filters
    job: Id | None = None
    alert: bool = False


class Switch(Strict):
    on: bool


@router.get("/searches")
def searches(db: DB, c=Depends(A("discover"))):
    return pools.searches(db,c)


@router.post("/searches",status_code=201)
def keep(data: Keep, db: DB, c=Depends(A("discover"))):
    return done(db,dict(id=pools.keep(db,c,data.name,data.query,data.filters.plain(),data.job,data.alert)))


@router.put("/searches/{sid}/alert")
def alert(sid: int, data: Switch, db: DB, c=Depends(A("discover"))):
    pools.alert(db,c,sid,data.on)
    return done(db)


@router.delete("/searches/{sid}")
def drop(sid: int, db: DB, c=Depends(A("discover"))):
    pools.drop(db,c,sid)
    return done(db)


# Invitations ---------------------------------------------------------------------

class Send(Strict):
    candidate: Id
    job: Id
    message: Annotated[str,StringConstraints(strip_whitespace=True,min_length=10,max_length=2000)]
    days: int = Field(14,ge=1,le=60)


class Message(Strict):
    body: Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=1000)]


@router.get("/invitations/draft")
def draft(candidate: int, job: int, db: DB, c=Depends(A("invite"))):
    return done(db,dict(text=invitations.draft(db,c,candidate,pools.own_job(db,c,job))))


@router.get("/invitations")
def sent(db: DB, status: Literal["pending","accepted","declined","withdrawn","expired"] | None=None, job: int | None=None, page: Page=1, c=Depends(A("invite"))):
    return invitations.company_list(db,c,status,job,page)


@router.post("/invitations",status_code=201)
def send(data: Send, db: DB, c=Depends(A("invite"))):
    return done(db,dict(id=invitations.send(db,c,data.candidate,data.job,data.message,data.days)))


@router.post("/invitations/{iid}/messages",status_code=201)
def write(iid: int, data: Message, db: DB, c=Depends(A("invite"))):
    invitations.write(db,iid,data.body,c=c)
    return done(db)


@router.post("/invitations/{iid}/withdraw")
def recall(iid: int, db: DB, c=Depends(A("invite"))):
    invitations.recall(db,c,iid)
    return done(db)


# Job descriptions ------------------------------------------------------------------

class Listing(Strict):
    title: Annotated[str,StringConstraints(strip_whitespace=True,max_length=200)] = ""
    description: Annotated[str,StringConstraints(max_length=20000)] = ""
    skills: list[Word] = Field(default_factory=list,max_length=60)
    experience: str | None = Field(None,max_length=120)
    location: str | None = Field(None,max_length=200)
    salary: str | None = Field(None,max_length=120)
    type: str | None = Field(None,max_length=60)
    details: dict = Field(default_factory=dict)


@router.post("/jobs/check")
def check_listing(data: Listing, db: DB, c=Depends(A("jobs"))):
    from app import schemas
    from pydantic import ValidationError
    try:
        details = schemas.JobDetails.model_validate(data.details).model_dump(exclude_none=True) if data.details else {}
    except ValidationError:
        raise HTTPException(422,"Check the job details in the form first.") from None
    out = quality.check(data.title,data.description,data.skills,data.experience,details,data.location,data.salary,data.type)
    f = dict(required=[r for s in data.skills for r in [s]],modes=[details["mode"]] if details.get("mode") else [],employment=[details["employment"]] if details.get("employment") else [])
    return dict(out,audience=quality.audience(db,c.company.id,f) if data.skills else None)


# Workflows --------------------------------------------------------------------------

class Stage(Strict):
    name: Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=80)]
    kind: Literal[*workflow.KINDS]
    days: int | None = Field(None,ge=1,le=365)
    optional: bool = False
    requires: list[Literal[*workflow.NEEDS]] = Field(default_factory=list,max_length=4)
    instructions: Note = ""
    assessment: Id | None = None
    rubric: Id | None = None
    reviewers: list[Id] = Field(default_factory=list,max_length=12)


class Flow(Strict):
    name: Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=100)]
    note: Note = ""
    stages: list[Stage] = Field(min_length=1,max_length=20)
    archived: bool = False


@router.get("/workflows")
def flows(db: DB, c=Depends(A("view"))):
    return dict(workflows=workflow.listing(db,c),examples=workflow.EXAMPLES,kinds=workflow.KINDS,needs=workflow.NEEDS)


@router.post("/workflows",status_code=201)
def new_flow(data: Flow, db: DB, c=Depends(A("workflows"))):
    return done(db,dict(id=workflow.create(db,c,data.name,data.note,[s.model_dump() for s in data.stages])))


@router.put("/workflows/{tid}")
def edit_flow(tid: int, data: Flow, db: DB, c=Depends(A("workflows"))):
    workflow.edit(db,c,tid,data.name,data.note,[s.model_dump() for s in data.stages],data.archived)
    return done(db)


@router.post("/workflows/{tid}/publish")
def publish_flow(tid: int, db: DB, c=Depends(A("workflows"))):
    return done(db,dict(version=workflow.publish(db,c,tid)))


@router.put("/jobs/{jid}/workflow/{tid}")
def use_flow(jid: int, tid: int, db: DB, c=Depends(A("workflows"))):
    return done(db,dict(version=workflow.assign(db,c,jid,tid)))


@router.post("/jobs/{jid}/enrol")
def enrol(jid: int, db: DB, c=Depends(A("move"))):
    return done(db,dict(started=workflow.enrol(db,c,jid)))


@router.get("/pipeline/{jid}")
def board(jid: int, db: DB, text: str=Query("",max_length=80), stage: int | None=None, state: Literal["active","on_hold","selected","rejected","withdrawn","completed"] | None=None, reviewer: int | None=None, late: bool=False,
        sort: Literal["entered","due","name","applied"]="entered", page: Page=1, size: int=Query(50,ge=1,le=100), c=Depends(A("applications"))):
    return tracking.board(db,c,jid,text,stage,state,reviewer,late,sort,page,size)


@router.get("/applications/{aid}")
def application(aid: int, db: DB, c=Depends(A("applications"))):
    return tracking.detail(db,c,aid)


Action = Literal["advance","return","hold","resume","skip","select","reject","reopen"]


class Move(Strict):
    action: Action
    reason: Note = ""
    to: Id | None = None
    key: Key
    revision: int
    override: bool = False


class Bulk(Strict):
    ids: list[Id] = Field(min_length=1,max_length=100)
    action: Action
    reason: Note = ""
    key: Key
    apply: bool = False


@router.post("/instances/{iid}/move")
def move(iid: int, data: Move, db: DB, c=Depends(A("move","decide"))):
    return done(db,dict(id=workflow.move(db,c,iid,data.action,data.reason,data.to,data.key,data.revision,data.override)))


@router.post("/instances/bulk")
def bulk(data: Bulk, db: DB, c=Depends(A("move","decide"))):
    out = workflow.bulk(db,c,data.ids,data.action,data.reason,data.key,data.apply)
    if data.apply:
        db.commit()
    else:
        db.rollback()
    return out


class People(Strict):
    users: list[Id] = Field(max_length=12)


@router.put("/instances/{iid}/reviewers")
def reviewers(iid: int, data: People, db: DB, c=Depends(A("move"))):
    workflow.set_reviewers(db,c,iid,data.users)
    return done(db)


class NoteInput(Strict):
    body: Said
    shared: bool = False


@router.post("/applications/{aid}/notes",status_code=201)
def note(aid: int, data: NoteInput, db: DB, c=Depends(A("applications"))):
    return done(db,dict(id=workflow.note(db,c,aid,data.body,data.shared)))


# Assessments inside a stage -----------------------------------------------------------

class Verdict(Strict):
    passed: bool
    note: Note = ""


class Extend(Strict):
    closes: AwareDatetime
    reason: Annotated[str,StringConstraints(strip_whitespace=True,min_length=3,max_length=500)]


class Retake(Extend):
    assessment: Id
    closes: AwareDatetime | None = None


class Assign(Strict):
    assessment: Id | None = None
    opens: AwareDatetime | None = None
    closes: AwareDatetime | None = None


@router.post("/instances/{iid}/assessment",status_code=201)
def assign_test(iid: int, data: Assign, db: DB, c=Depends(A("assessments"))):
    inst = workflow.held(db,c,iid)
    if inst.state!="active":
        raise HTTPException(409,"This application is not active.")
    return done(db,dict(id=stage_tests.assign(db,inst,inst.stage,data.assessment,data.opens,data.closes)))


@router.post("/tests/{tid}/review")
def review_test(tid: int, data: Verdict, db: DB, c=Depends(A("assessments"))):
    stage_tests.review(db,c,tid,data.passed,data.note)
    return done(db)


@router.post("/tests/{tid}/extend")
def extend_test(tid: int, data: Extend, db: DB, c=Depends(A("assessments"))):
    stage_tests.extend(db,c,tid,data.closes,data.reason)
    return done(db)


@router.post("/instances/{iid}/retake",status_code=201)
def retake(iid: int, data: Retake, db: DB, c=Depends(A("decide"))):
    return done(db,dict(id=stage_tests.retake(db,c,iid,data.assessment,data.closes,data.reason)))


# My work: reviews, scorecards, hours ----------------------------------------------------

@router.get("/mine")
def mine(db: DB, c=Depends(A("evaluate","applications"))):
    return tracking.mine(db,c)


@router.get("/mine/applications/{aid}")
def packet(aid: int, db: DB, c=Depends(A("evaluate","applications"))):
    return tracking.packet(db,c,aid)


@router.post("/reviews/{rid}")
def finish_review(rid: int, data: Message, db: DB, c=Depends(A("evaluate"))):
    workflow.finish_review(db,c,rid,data.body)
    return done(db)


@router.put("/mine/hours")
def hours(data: scheduling.Calendar, db: DB, c=Depends(A("evaluate"))):
    rounds.save_hours(db,c,data)
    return done(db)


class Score(Strict):
    criterion: Id
    score: int = Field(ge=1,le=5)
    evidence: Note = ""


class Card(Strict):
    scores: list[Score] = Field(max_length=20)
    recommendation: Literal[*scorecards.RECOMMEND] | None = None
    confidence: Literal["low","medium","high"] | None = None
    strengths: Note = ""
    clarify: Note = ""
    improve: Note = ""
    revision: int
    submit: bool = False


@router.put("/scorecards/{cid}")
def save_card(cid: int, data: Card, db: DB, c=Depends(A("evaluate"))):
    d = data.model_dump()
    scorecards.save(db,c,cid,d,d.pop("submit"))
    return done(db)


class Criterion(Strict):
    name: Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=100)]
    guidance: Annotated[str,StringConstraints(strip_whitespace=True,max_length=500)] = ""
    weight: int = Field(ge=1,le=100)


class Rubric(Strict):
    name: Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=100)]
    criteria: list[Criterion] = Field(min_length=1,max_length=15)


@router.get("/rubrics")
def rubrics(db: DB, c=Depends(A("applications","evaluate"))):
    return dict(rubrics=scorecards.rubrics(db,c),starter=[dict(name=n,guidance=g,weight=w) for n,g,w in scorecards.STARTER])


@router.post("/rubrics",status_code=201)
def save_rubric(data: Rubric, db: DB, c=Depends(A("scorecards"))):
    return done(db,dict(id=scorecards.save_rubric(db,c,data.name,[x.model_dump() for x in data.criteria])))


@router.delete("/rubrics/{rid}")
def archive_rubric(rid: int, db: DB, c=Depends(A("scorecards"))):
    scorecards.archive(db,c,rid)
    return done(db)


# Interviews ---------------------------------------------------------------------------

class RoundBase(Strict):
    kind: Literal[*rounds.KINDS] = "technical_interview"
    mode: Literal["online","onsite","phone"] = "online"
    link: Annotated[str,StringConstraints(strip_whitespace=True,max_length=500)] | None = None
    venue: Annotated[str,StringConstraints(strip_whitespace=True,max_length=300)] | None = None
    instructions: Note = ""
    timezone: Annotated[str,StringConstraints(max_length=80)] = "UTC"
    rubric: Id | None = None
    minutes: int = Field(45,ge=5,le=480)
    buffer: int = Field(0,ge=0,le=120)

    @field_validator("link")
    @classmethod
    def web(cls, v):
        if v and (urlsplit(v).scheme!="https" or not urlsplit(v).hostname):
            raise ValueError("Use a full https link from your meeting tool.")
        return v or None

    @field_validator("timezone")
    @classmethod
    def zone(cls, v):
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError,ValueError):
            raise ValueError("Use a valid time zone") from None
        return v

    @property
    def details(self):
        return {k:getattr(self,k) for k in ("kind","mode","link","venue","instructions","timezone","rubric")}


class Round(RoundBase):
    application: Id
    start: AwareDatetime
    panel: list[Id] = Field(min_length=1,max_length=12)
    room: Id | None = None
    interview: Id | None = None
    version: int = Field(0,ge=0)
    key: Key


@router.post("/rounds")
def book(data: Round, db: DB, c=Depends(A("interviews"))):
    if data.start.year>2100:
        raise HTTPException(422,"Choose an earlier date.")
    row = rounds.schedule(db,c,rounds.application(db,c,data.application),data.start,data.minutes,data.buffer,data.panel,dict(data.details,room=data.room,stage=None),data.key,data.interview,data.version)
    out = dict(id=row.id)
    return done(db,out)


@router.get("/rounds")
def upcoming(db: DB, c=Depends(A("interviews"))):
    from app import models as m
    rows = db.query(m.Interview).join(m.Job,m.Job.id==m.Interview.job_id).filter(m.Job.company_id==c.company.id).order_by(m.Interview.scheduled_at.desc().nulls_last(),m.Interview.id.desc()).limit(200).all()
    ready = rounds.calendars(db,c)
    who = teams.people(db,c.company.id,"evaluate")
    names = teams.names(db,who)
    return dict(interviews=rounds.views(db,rows),rooms=rounds.rooms(db,c),interviewers=[dict(id=u,name=names[u],role=teams.LABELS[r],hours=u in ready) for u,r in who.items()])


class Finish(Strict):
    attendance: Literal["attended","candidate_absent","interviewer_absent"]
    version: int


class Cancel(Strict):
    reason: Annotated[str,StringConstraints(strip_whitespace=True,min_length=3,max_length=500)]
    version: int


@router.post("/rounds/{iid}/finish")
def finish(iid: int, data: Finish, db: DB, c=Depends(A("interviews","evaluate"))):
    rounds.finish(db,c,iid,data.attendance,data.version)
    return done(db)


@router.post("/rounds/{iid}/cancel")
def cancel(iid: int, data: Cancel, db: DB, c=Depends(A("interviews"))):
    rounds.cancel(db,c,iid,data.reason,data.version)
    return done(db)


class RoomInput(Strict):
    name: Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=80)]


@router.post("/rooms",status_code=201)
def add_room(data: RoomInput, db: DB, c=Depends(A("interviews"))):
    return done(db,dict(id=rounds.add_room(db,c,data.name)))


@router.delete("/rooms/{rid}")
def drop_room(rid: int, db: DB, c=Depends(A("interviews"))):
    rounds.drop_room(db,c,rid)
    return done(db)


class PlanInput(RoundBase):
    applications: list[Id] = Field(min_length=1,max_length=planner.MOST)
    interviewers: list[Id] = Field(min_length=1,max_length=12)
    panel: int = Field(1,ge=1,le=4)
    rooms: list[Id] = Field(default_factory=list,max_length=10)
    after: AwareDatetime
    before: AwareDatetime
    move: bool = False


@router.post("/plans",status_code=201)
def make_plan(data: PlanInput, db: DB, c=Depends(A("interviews"))):
    if data.before.year>2100:
        raise HTTPException(422,"Choose an earlier date.")
    spec = dict(data.model_dump(exclude={"after","before"}),after=data.after,before=data.before)
    return done(db,planner.plan(db,c,spec))


class Apply(Strict):
    applications: list[Id] | None = None


@router.post("/plans/{pid}/apply")
def apply_plan(pid: int, data: Apply, db: DB, c=Depends(A("interviews"))):
    return done(db,planner.apply(db,c,pid,data.applications))


@router.delete("/plans/{pid}")
def discard_plan(pid: int, db: DB, c=Depends(A("interviews"))):
    planner.discard(db,c,pid)
    return done(db)


# Offers and joining ---------------------------------------------------------------------

class Terms(Strict):
    position: Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=160)]
    employment: Kind | None = None
    amount: float | None = Field(None,gt=0,le=1e10)
    currency: Annotated[str,StringConstraints(pattern=r"^[A-Z]{3}$")] | None = None
    period: Literal["month","year","hour"] | None = None
    variable: Note = ""
    benefits: list[Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=200)]] = Field(default_factory=list,max_length=20)
    start: date | None = None
    location: Annotated[str,StringConstraints(strip_whitespace=True,max_length=200)] = ""
    mode: Mode | None = None
    probation: Annotated[str,StringConstraints(strip_whitespace=True,max_length=200)] = ""
    notice: Annotated[str,StringConstraints(strip_whitespace=True,max_length=200)] = ""
    conditions: Long = ""
    note: Long = ""

    @model_validator(mode="after")
    def paid(self):
        if self.amount is not None and not (self.currency and self.period):
            raise ValueError("Give the currency and the period of the pay.")
        return self


class NewOffer(Strict):
    application: Id
    terms: Terms


class EditOffer(Strict):
    terms: Terms
    reason: Note = ""
    revision: int


class Decide(Strict):
    approve: bool
    note: Note = ""


class Issue(Strict):
    days: int = Field(7,ge=1,le=90)


class Reason(Strict):
    reason: Note = ""


@router.get("/offers")
def list_offers(db: DB, c=Depends(A("offers","approve"))):
    return offers.listing(db,company=c.company.id)


@router.post("/offers",status_code=201)
def new_offer(data: NewOffer, db: DB, c=Depends(A("offers"))):
    return done(db,dict(id=offers.create(db,c,data.application,data.terms.model_dump(mode="json"))))


@router.put("/offers/{oid}")
def edit_offer(oid: int, data: EditOffer, db: DB, c=Depends(A("offers"))):
    offers.edit(db,c,oid,data.terms.model_dump(mode="json"),data.reason,data.revision)
    return done(db)


@router.post("/offers/{oid}/submit")
def submit_offer(oid: int, db: DB, c=Depends(A("offers"))):
    offers.submit(db,c,oid)
    return done(db)


@router.post("/offers/{oid}/decide")
def decide_offer(oid: int, data: Decide, db: DB, c=Depends(A("approve"))):
    offers.decide(db,c,oid,data.approve,data.note)
    return done(db)


@router.post("/offers/{oid}/issue")
def issue_offer(oid: int, data: Issue, db: DB, c=Depends(A("offers"))):
    offers.issue(db,c,oid,data.days)
    return done(db)


@router.post("/offers/{oid}/withdraw")
def withdraw_offer(oid: int, data: Reason, db: DB, c=Depends(A("offers"))):
    offers.withdraw(db,c,oid,data.reason)
    return done(db)


@router.post("/offers/{oid}/messages",status_code=201)
def reply(oid: int, data: Message, db: DB, c=Depends(A("offers"))):
    offers.reply(db,c,oid,data.body)
    return done(db)


FILES = dict(pdf="application/pdf",docx="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


def attachment(body, name, kind):
    return Response(body,media_type=FILES[kind],headers={"Content-Disposition":f'attachment; filename="{name}.{kind}"',"X-Content-Type-Options":"nosniff","Cache-Control":"private, no-store"})


@router.get("/offers/{oid}/versions/{number}/{kind}")
def offer_file(oid: int, number: int, kind: Literal["pdf","docx"], db: DB, c=Depends(A("offers","approve"))):
    return attachment(offers.document(db,offers.held(db,oid,offers.O.c.company==c.company.id),number,kind,"company"),f"offer-{oid}-v{number}",kind)


@router.get("/joining")
def joining(db: DB, c=Depends(A("offers"))):
    return offers.joining(db,company=c.company.id)


class First(Strict):
    day: date


class Came(Strict):
    joined: bool


class Item(Strict):
    title: Annotated[str,StringConstraints(strip_whitespace=True,min_length=2,max_length=160)]
    note: Note = ""
    side: Literal["candidate","company"] = "candidate"
    required: bool = True


class Tick(Strict):
    status: Literal["open","done","accepted","returned"]
    reply: Note = ""


@router.put("/joining/{aid}/date")
def set_date(aid: int, data: First, db: DB, c=Depends(A("offers"))):
    if data.day<date.today():
        raise HTTPException(422,"Choose today or a later date.")
    offers.plan(db,c,aid,data.day)
    return done(db)


@router.post("/joining/{aid}/close")
def joined(aid: int, data: Came, db: DB, c=Depends(A("offers"))):
    offers.joined(db,c,aid,data.joined)
    return done(db)


@router.post("/joining/{aid}/items",status_code=201)
def add_item(aid: int, data: Item, db: DB, c=Depends(A("offers"))):
    offers.add_item(db,c,aid,data.model_dump())
    return done(db)


@router.put("/joining/{aid}/items/{iid}")
def tick_item(aid: int, iid: int, data: Tick, db: DB, c=Depends(A("offers"))):
    offers.tick(db,aid,iid,data.status,data.reply,c=c)
    return done(db)


# Analytics and assistant -------------------------------------------------------------------

def numbers(db, c, job, since, until, stage):
    if since and until and since>=until:
        raise HTTPException(422,"The start must be before the end.")
    pools.own_job(db,c,job)
    return analytics.report(db,c,job,since,until,stage)


Since = Annotated[AwareDatetime | None,Query()]
StageName = Annotated[str | None,Query(max_length=80)]


@router.get("/analytics")
def report(db: DB, job: int | None=None, since: Since=None, until: Since=None, stage: StageName=None, c=Depends(A("analytics"))):
    return numbers(db,c,job,since,until,stage)


@router.get("/analytics.csv")
def report_file(db: DB, job: int | None=None, since: Since=None, until: Since=None, stage: StageName=None, c=Depends(A("analytics"))):
    body = analytics.export(numbers(db,c,job,since,until,stage))
    teams.log(db,c,"exported","analytics")
    db.commit()
    return Response(body,media_type="text/csv; charset=utf-8",headers={"Content-Disposition":'attachment; filename="hiring-analytics.csv"',"Cache-Control":"private, no-store"})


class Ask(Strict):
    question: Annotated[str,StringConstraints(strip_whitespace=True,min_length=2,max_length=400)]
    chat: Id | None = None
    job: Id | None = None
    candidate: Id | None = None
    application: Id | None = None
    allow_ai: bool = False


@router.post("/assistant")
def ask(data: Ask, db: DB, c=Depends(A("assistant"))):
    return done(db,assistant.ask(db,c,**data.model_dump()))


@router.get("/assistant")
def chats(db: DB, c=Depends(A("assistant"))):
    return assistant.chats(db,c)


@router.get("/assistant/{chat}")
def conversation(chat: int, db: DB, c=Depends(A("assistant"))):
    return assistant.view(db,c,chat)


@router.delete("/assistant/{chat}")
def forget(chat: int, db: DB, c=Depends(A("assistant"))):
    assistant.forget(db,c,chat)
    return done(db)

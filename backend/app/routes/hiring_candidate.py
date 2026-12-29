"""The candidate's side of hiring: what they share, who invited them, where they stand and what they were offered."""
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, StringConstraints, field_validator, model_validator

from app import models as m
from app.routes.hiring_company import Guarded, Id, Key, Message, Note, Strict, Tick, attachment, done
from app.routes.job_discovery import Kind, Mode, Word
from app.routes.roadmap import DB, Candidate, private, roadmap_capacity
from app.services.hiring import invitations, offers, talent, teams, tracking, workflow


def available(db: DB):
    teams.require(db)


router = APIRouter(prefix="/hiring/me",tags=["hiring for candidates"],dependencies=[Depends(roadmap_capacity),Depends(private),Depends(available)],route_class=Guarded)


class Settings(Strict):
    version: int
    audience: Literal["private","selected","approved"]
    allow: list[Id] = Field(default_factory=list,max_length=100)
    block: list[Id] = Field(default_factory=list,max_length=200)
    headline: Annotated[str,StringConstraints(strip_whitespace=True,max_length=160)] = ""
    summary: Annotated[str,StringConstraints(strip_whitespace=True,max_length=1500)] = ""
    roles: list[Word] = Field(default_factory=list,max_length=8)
    technologies: list[Word] = Field(default_factory=list,max_length=30)
    locations: list[Word] = Field(default_factory=list,max_length=8)
    modes: list[Mode] = Field(default_factory=list,max_length=3)
    employment: list[Kind] = Field(default_factory=list,max_length=4)
    salary_min: float | None = Field(None,ge=0,le=1e10)
    salary_max: float | None = Field(None,ge=0,le=1e10)
    currency: Annotated[str,StringConstraints(pattern=r"^[A-Z]{3}$")] | None = None
    period: Literal["month","year","hour"] | None = None
    available: date | None = None
    notice_days: int | None = Field(None,ge=0,le=365)
    graduation: int | None = Field(None,ge=1980,le=2100)
    years: float | None = Field(None,ge=0,le=50)
    relocate: bool | None = None
    show_name: bool = True
    invites: bool = True
    external_ai: bool = False
    resume: Id | None = None
    projects: list[Id] = Field(default_factory=list,max_length=20)
    skills: list[Word] = Field(default_factory=list,max_length=40)

    @model_validator(mode="after")
    def pay(self):
        low, high = self.salary_min,self.salary_max
        if low is not None and high is not None and low>high:
            raise ValueError("The lower pay must not be above the higher pay.")
        if (low is not None or high is not None) and not (self.currency and self.period):
            raise ValueError("Give the currency and the period of the pay.")
        return self


def settings(db, user):
    p = talent.get(db,user.id)
    return dict({k:p[k] for k in ("audience","version","consented",*talent.STATED)},**talent.rules(db,user.id),choices=talent.choices(db,user),history=talent.history(db,user.id))


@router.get("/discovery")
def show(db: DB, user: Candidate):
    return settings(db,user)


@router.put("/discovery")
def save(data: Settings, db: DB, user: Candidate):
    d = data.model_dump()
    talent.save(db,user,d,d.pop("version"),d.pop("audience"),d.pop("allow"),d.pop("block"))
    db.commit()
    return settings(db,user)


@router.get("/discovery/preview")
def preview(db: DB, user: Candidate):
    """What a permitted company sees, built by the same code."""
    return talent.preview(db,user)


@router.get("/companies")
def companies(db: DB, user: Candidate, text: str=Query("",max_length=80)):
    return talent.companies(db,text.strip())


@router.post("/companies/{cid}/block")
def block(cid: int, db: DB, user: Candidate):
    talent.block(db,user,cid)
    return done(db)


@router.get("/invitations")
def mine(db: DB, user: Candidate):
    return invitations.mine(db,user)


@router.post("/invitations/{iid}/view")
def opened(iid: int, db: DB, user: Candidate):
    invitations.opened(db,user,iid)
    return done(db)


class Answer(Strict):
    accept: bool
    contact: bool = False
    resume: Id | None = None


@router.post("/invitations/{iid}/answer")
def answer(iid: int, data: Answer, db: DB, user: Candidate):
    invitations.answer(db,user,iid,data.accept,data.contact,data.resume)
    return done(db)


class Share(Strict):
    on: bool


@router.put("/invitations/{iid}/contact")
def share(iid: int, data: Share, db: DB, user: Candidate):
    invitations.share(db,user,iid,data.on)
    return done(db)


@router.post("/invitations/{iid}/messages",status_code=201)
def write(iid: int, data: Message, db: DB, user: Candidate):
    invitations.write(db,iid,data.body,user=user)
    return done(db)


@router.get("/applications/{aid}")
def timeline(aid: int, db: DB, user: Candidate):
    return tracking.candidate(db,user,aid)


@router.get("/interviews")
def interviews(db: DB, user: Candidate):
    from app.services.hiring import rounds
    return rounds.views(db,db.query(m.Interview).filter_by(user_id=user.id).order_by(m.Interview.scheduled_at.desc()).limit(200).all(),True)


@router.get("/offers")
def list_offers(db: DB, user: Candidate):
    return offers.listing(db,user=user.id)


class Reply(Strict):
    action: Literal["accept","decline","negotiate","ask"]
    version: int
    note: Annotated[str,StringConstraints(strip_whitespace=True,max_length=2000)] = ""
    key: Key


@router.post("/offers/{oid}/answer")
def respond(oid: int, data: Reply, db: DB, user: Candidate):
    offers.answer(db,user,oid,data.action,data.version,data.note,data.key)
    return done(db)


@router.get("/offers/{oid}/versions/{number}/{kind}")
def offer_file(oid: int, number: int, kind: Literal["pdf","docx"], db: DB, user: Candidate):
    return attachment(offers.document(db,offers.theirs(db,user,oid),number,kind,"candidate"),f"offer-{oid}-v{number}",kind)


@router.get("/joining")
def joining(db: DB, user: Candidate):
    return offers.joining(db,user=user.id)


class Date(Strict):
    wish: date | None = None
    note: Note = ""


@router.post("/joining/{aid}/date")
def confirm(aid: int, data: Date, db: DB, user: Candidate):
    offers.confirm(db,user,aid,data.wish,data.note)
    return done(db)


@router.put("/joining/{aid}/items/{iid}")
def tick(aid: int, iid: int, data: Tick, db: DB, user: Candidate):
    offers.tick(db,aid,iid,data.status,data.reply,user=user)
    return done(db)

"""Adaptive learning on top of the career roadmap. Candidate-only, private responses."""
from datetime import timedelta
from typing import Literal
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from app.concept_catalog_v1 import SKILLS
from app.routes.roadmap import DB, Candidate, Label, private, roadmap_capacity
from app.services import adaptive, daily, evidence, learning_analytics, learning_coach, replan, revision, roadmap as svc

router = APIRouter(prefix="/career",tags=["adaptive learning"],dependencies=[Depends(roadmap_capacity),Depends(private)])


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)


class Zone(Strict):
    timezone: str = Field(min_length=1,max_length=64)


class Practice(Strict):
    topic: Label
    concept: Label | None = None
    purpose: Literal["adaptive","revision"] = "adaptive"
    questions: int | None = Field(default=None,ge=3,le=20)
    minutes: int = Field(default=15,ge=5,le=60)


class Answer(Strict):
    position: int = Field(ge=0,le=50)
    answer: int | None = Field(ge=-10**9,le=10**9)


class Review(Strict):
    concept: Label
    version: int = Field(ge=1)
    quality: Literal[1,3,4,5]


class Postpone(Strict):
    concept: Label
    version: int = Field(ge=1)
    days: int = Field(ge=1,le=14)


class Today(Strict):
    minutes: int | None = Field(default=None,ge=15,le=720)
    rebuild: bool = False


class Done(Strict):
    done: bool


class Decision(Strict):
    accept: bool


class Question(Strict):
    question: str = Field(min_length=2,max_length=500)
    explain: bool = False


@router.put("/learning/timezone")
def set_timezone(data: Zone, db: DB, user: Candidate):
    return revision.set_zone(db,user.id,data.timezone)


@router.post("/learning/replay")
def replay(db: DB, user: Candidate):
    """Turn earlier submitted quizzes into evidence. Safe to repeat."""
    return evidence.backfill(db,user.id)


@router.get("/concepts")
def concepts(db: DB, user: Candidate):
    return {skill:[dict(key=r["key"],name=r["name"],purpose=r["purpose"]) for r in rows] for skill,rows in SKILLS.items()}


@router.get("/goals/{gid}/practice")
def practice_history(gid: int, db: DB, user: Candidate):
    return adaptive.overview(db,user.id,gid)


@router.post("/goals/{gid}/practice")
def practice_start(gid: int, data: Practice, db: DB, user: Candidate):
    return adaptive.start(db,user.id,gid,data)


@router.get("/practice/{sid}")
def practice_view(sid: int, db: DB, user: Candidate):
    return adaptive.view(db,user.id,sid)


@router.post("/practice/{sid}/answer")
def practice_answer(sid: int, data: Answer, db: DB, user: Candidate):
    return adaptive.answer(db,user.id,sid,data.position,data.answer)


@router.post("/practice/{sid}/end")
def practice_end(sid: int, db: DB, user: Candidate):
    return adaptive.end(db,user.id,sid)


def roadmap_skills(db, uid, gid):
    svc.owned(db,uid,gid)
    plan = svc.latest(db,gid)
    return {t["name"] for t in replan.load(db,plan)} if plan else set()


@router.get("/goals/{gid}/revision")
def revision_queue(gid: int, db: DB, user: Candidate):
    return revision.queue(db,user.id,roadmap_skills(db,user.id,gid))


@router.post("/revision/review")
def revision_review(data: Review, db: DB, user: Candidate):
    return revision.manual(db,user.id,data.concept,data.quality,data.version)


@router.post("/revision/postpone")
def revision_postpone(data: Postpone, db: DB, user: Candidate):
    return revision.postpone(db,user.id,data.concept,data.days,data.version)


@router.post("/goals/{gid}/today")
def today(gid: int, data: Today, db: DB, user: Candidate):
    return daily.today_plan(db,user.id,gid,data.minutes,data.rebuild)


@router.patch("/goals/{gid}/today/mistakes")
def mistakes_done(gid: int, data: Done, db: DB, user: Candidate):
    return daily.mark(db,user.id,gid,data.done)


@router.get("/goals/{gid}/mistakes")
def mistakes(gid: int, db: DB, user: Candidate):
    return evidence.mistakes(db,user.id,roadmap_skills(db,user.id,gid),svc.now()-timedelta(days=14))


@router.get("/goals/{gid}/insights")
def insights(gid: int, db: DB, user: Candidate):
    return learning_analytics.report(db,user.id,gid)


@router.get("/goals/{gid}/changes")
def changes(gid: int, db: DB, user: Candidate):
    return replan.status(db,user.id,gid)


@router.post("/goals/{gid}/changes")
def preview_change(gid: int, db: DB, user: Candidate):
    return replan.preview(db,user.id,gid)


@router.post("/goals/{gid}/changes/{rid}")
def decide_change(gid: int, rid: int, data: Decision, db: DB, user: Candidate):
    return replan.decide(db,user.id,gid,rid,data.accept)


@router.post("/goals/{gid}/coach")
def coach(gid: int, data: Question, db: DB, user: Candidate):
    return learning_coach.answer(db,user.id,gid,data.question,data.explain)

"""Candidate-only learning goals. No employer assessment access."""
from datetime import date
from typing import Annotated, Literal
from anyio import CapacityLimiter
from anyio.lowlevel import RunVar
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy.orm import Session
from app.auth import RoleChecker
from app.deps import get_db
from app.services import roadmap as svc, learning, knowledge
from app.services.roadmap_analysis import catalogue, profile

_capacity = RunVar("career_roadmap_capacity")


async def roadmap_capacity():
    """Admit before sync auth workers check out PostgreSQL connections."""
    limit = _capacity.get(None)
    if limit is None:
        limit = CapacityLimiter(5)
        _capacity.set(limit)
    async with limit:
        yield


def private(response: Response):
    response.headers["Cache-Control"]="private, no-store"


router=APIRouter(prefix="/career",tags=["career roadmap"],dependencies=[Depends(roadmap_capacity), Depends(private)])
Candidate=Annotated[object,Depends(RoleChecker(["user"]))]
DB=Annotated[Session,Depends(get_db)]
Label=Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=100)]


class GoalInput(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    revision:int|None=None
    role:Label
    level:Literal["Beginner","Intermediate","Experienced"]
    current:list[Label]=Field(default_factory=list,max_length=100)
    excluded:list[Label]=Field(default_factory=list,max_length=100)
    technologies:list[Label]=Field(default_factory=list,max_length=12)
    companies:list[Label]=Field(default_factory=list,max_length=20)
    target:date
    hours:float=Field(ge=.5,le=12,multiple_of=.5)
    days:int=Field(ge=1,le=7)
    format:Literal["Reading","Video","Hands-on","Mixed"]
    cost:Literal["Free","Paid","Either"]
    language:Label
    objective:str=Field(min_length=2,max_length=500)
    advanced:bool=False
    ai:bool=False

    @field_validator("target")
    @classmethod
    def future(cls,value):
        if value<svc.now().date():
            raise ValueError("Target must be today or later")
        return value


class Generate(BaseModel):
    revision:int
    previous:int|None=None


class Progress(BaseModel):
    status:Literal["pending","in_progress","completed"]


@router.get("/roles")
def roles(db:DB,user:Candidate):
    items,paths=catalogue(db)
    return dict(roles=sorted(paths),skills=sorted(items))


@router.get("/profile")
def detected(db:DB,user:Candidate):
    return profile(db,user,catalogue(db)[0],{})


@router.get("/goals")
def goals(db:DB,user:Candidate):
    return [dict(g.settings,id=g.id,role=g.role,revision=g.revision,archived=bool(g.archived_at))
            for g in db.query(svc.Goal).filter_by(user_id=user.id).order_by(svc.Goal.id.desc())]


@router.post("/goals")
def create(data:GoalInput,db:DB,user:Candidate):
    return svc.save_goal(db,user.id,data)


@router.put("/goals/{gid}")
def edit(gid:int,data:GoalInput,db:DB,user:Candidate):
    return svc.save_goal(db,user.id,data,gid)


@router.post("/goals/{gid}/archive")
def archive(gid:int,db:DB,user:Candidate):
    goal=svc.owned(db,user.id,gid,True)
    goal.archived_at=goal.updated_at=svc.now()
    db.commit()
    return {"archived":True}


@router.get("/goals/{gid}/analysis")
def analysis(gid:int,db:DB,user:Candidate):
    return svc.analyze(db,user,svc.owned(db,user.id,gid))


@router.post("/goals/{gid}/plans")
def generate(gid:int,data:Generate,db:DB,user:Candidate):
    return svc.generate(db,user,gid,data)


@router.get("/goals/{gid}/plans")
def history(gid:int,db:DB,user:Candidate):
    svc.owned(db,user.id,gid)
    p=svc.Plan
    return [dict(id=r.id,version=r.version,created=r.created_at,revision=r.goal_revision)
            for r in db.query(p.id,p.version,p.created_at,p.goal_revision).filter(
                p.goal_id==gid).order_by(p.version.desc())]


@router.get("/goals/{gid}/plans/{pid}")
def plan(gid:int,pid:int,db:DB,user:Candidate):
    svc.owned(db,user.id,gid)
    return svc.detail(db,gid,pid)


@router.patch("/goals/{gid}/plans/{pid}/tasks/{tid}")
def update(gid:int,pid:int,tid:int,data:Progress,db:DB,user:Candidate):
    svc.owned(db,user.id,gid,True)
    plan=svc.latest(db,gid)
    if not plan or plan.id!=pid:
        raise HTTPException(409,"Only the current roadmap is editable")
    task=db.query(svc.Task).join(svc.Topic).filter(svc.Task.id==tid,svc.Topic.plan_id==pid).first()
    if not task:
        raise HTTPException(404,"Task not found")
    if task.step < db.get(svc.Topic,task.milestone_id).detail["carried"]:
        raise HTTPException(409,"Carried work belongs to a previous plan")
    if task.status!=data.status:      # Repeating a status keeps the day the work was done.
        task.status=data.status
        task.updated_at=svc.now()
    db.commit()
    return {"status":data.status}


class ResourceQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    topic: Label
    task: int | None = Field(default=None,gt=0)
    attempt: int | None = Field(default=None,gt=0)
    concept: Label | None = None
    kind: Literal["videos","documentation","tutorials","exercises"] | None = None
    seen: list[int] = Field(default_factory=list,max_length=500)
    explain: list[int] = Field(default_factory=list,max_length=3)
    page: int = Field(default=0,ge=0,le=100)


class ResourceProgress(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    bookmarked: bool | None = None
    completed: bool | None = None
    rating: int | None = Field(default=None,ge=1,le=5)


@router.post("/goals/{gid}/plans/{pid}/resources")
def resources(gid:int,pid:int,data:ResourceQuery,db:DB,user:Candidate):
    return learning.recommend(db,user.id,gid,pid,data)


@router.get("/resources/saved")
def saved_resources(db:DB,user:Candidate):
    return learning.saved(db,user.id)


@router.patch("/resources/{rid}")
def resource_progress(rid:int,data:ResourceProgress,db:DB,user:Candidate):
    changes = data.model_dump(exclude_none=True)
    if not changes:
        raise HTTPException(422,"Choose a resource action")
    return learning.save(db,user.id,rid,changes)


class KnowledgeStart(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    topic: Label
    task: int | None = Field(default=None,gt=0)
    difficulty: Literal["Beginner","Intermediate","Advanced"]


class KnowledgeCode(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    language: Literal["python","java","cpp"] = "python"
    code: str = Field(default="",max_length=16000)


class KnowledgeAnswers(KnowledgeCode):
    answers: list[int | None] = Field(min_length=4,max_length=4)


@router.get("/goals/{gid}/plans/{pid}/knowledge")
def knowledge_history(gid:int,pid:int,topic:Label,db:DB,user:Candidate):
    return knowledge.history(db,user.id,gid,pid,topic)


@router.post("/goals/{gid}/plans/{pid}/knowledge")
def knowledge_start(gid:int,pid:int,data:KnowledgeStart,db:DB,user:Candidate):
    return knowledge.start(db,user.id,gid,pid,data)


@router.post("/knowledge/{rid}/sample")
def knowledge_sample(rid:int,data:KnowledgeCode,db:DB,user:Candidate):
    return knowledge.sample(db,user.id,rid,data)


@router.post("/knowledge/{rid}/submit")
def knowledge_submit(rid:int,data:KnowledgeAnswers,db:DB,user:Candidate):
    return knowledge.submit(db,user.id,rid,data)


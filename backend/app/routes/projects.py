"""Project mentor and read-only GitHub evidence. Candidate-only, private responses."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from sqlalchemy import inspect

from app.database import engine
from app.project_stages import STAGES
from app.rate_limit import check_cost
from app.routes.roadmap import DB, Candidate, Label, private, roadmap_capacity
from app.services import github_projects as github, mentor, practical_evidence, project_match, project_report, projects as svc, viva
from app.services.roadmap_analysis import catalogue

_ready = False


def available():
    """A clear message instead of a database error while the migration is pending."""
    global _ready
    if not _ready:
        _ready = inspect(engine).has_table("practical_skill_evidence")
        if not _ready:
            raise HTTPException(503,"Projects are not available yet. The database update 0036_project_mentor is pending.")


router = APIRouter(prefix="/projects",tags=["projects"],dependencies=[Depends(roadmap_capacity),Depends(private),Depends(available)])
Line = Annotated[str,StringConstraints(strip_whitespace=True,min_length=3,max_length=300)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)


class Recommend(Strict):
    goal: int
    fresh: bool = False


class Start(Strict):
    catalog: Label
    goal: int | None = None
    start: bool = True


class Custom(Strict):
    model_config = ConfigDict(extra="forbid",strict=True,str_strip_whitespace=True)
    title: str = Field(min_length=3,max_length=120)
    problem: str = Field(min_length=20,max_length=2000)
    use: str = Field(default="",max_length=1000)
    family: str
    level: Literal["Beginner","Intermediate","Advanced"]
    hours: int = Field(ge=2,le=500)
    skills: list[Label] = Field(default_factory=list,max_length=12)
    stack: list[Label] = Field(default_factory=list,max_length=15)
    functional: list[Line] = Field(default_factory=list,max_length=12)
    goal: int | None = None

    @field_validator("family")
    @classmethod
    def known(cls, value):
        if value not in STAGES:
            raise ValueError("Choose a project type")
        return value


class Status(Strict):
    status: Literal["saved","active","completed","archived"]


class Allowed(Strict):
    allowed: bool


class Progress(Strict):
    status: Literal["pending","in_progress","completed"]


class Done(Strict):
    done: bool


class File(Strict):
    repository: int
    path: str = Field(min_length=1,max_length=500)


class Submission(Strict):
    request: str = Field(min_length=8,max_length=64,pattern=r"^[\w-]+$")
    explanation: str = Field(default="",max_length=8000)
    documentation: str = Field(default="",max_length=8000)
    results: str = Field(default="",max_length=4000)
    snippet: str = Field(default="",max_length=20000)
    language: Literal["python","javascript","typescript","java","sql"] = "python"
    files: list[File] = Field(default_factory=list,max_length=20)


class Ask(Strict):
    objective: Literal["next","review","debug","ask","gaps","viva","report"]
    question: str | None = Field(default=None,min_length=3,max_length=1000)
    milestone: int | None = None


class Decision(Strict):
    accept: bool


class Reply(Strict):
    position: int = Field(ge=0,le=50)
    answer: str = Field(max_length=6000)


class Edit(Strict):
    version: int = Field(ge=1)
    sections: dict[str,Annotated[str,StringConstraints(max_length=8000)]] = Field(max_length=12)


class Login(Strict):
    login: str = Field(min_length=1,max_length=60)


class Choose(Strict):
    github: int
    project: int | None = None
    store_code: bool = False
    ai_code: bool = False


class Change(Strict):
    project: int | None = None
    store_code: bool | None = None
    ai_code: bool | None = None


# Fixed paths come before /{pid}.

@router.get("")
def listing(db: DB, user: Candidate):
    return svc.listing(db,user.id)


@router.get("/library")
def library(db: DB, user: Candidate):
    return dict(families=[dict(key=k,label=v["label"]) for k,v in STAGES.items()],skills=sorted(catalogue(db)[0]),
        items=[{k:p[k] for k in ("key","title","family","level","hours","requires","develops")}|dict(problem=p["data"]["problem"]) for p in project_match.catalogue(db).values()])


@router.get("/recommendations/{goal}")
def picks(goal: int, db: DB, user: Candidate):
    return project_match.listing(db,user,goal)


@router.post("/recommendations")
def recommend(data: Recommend, db: DB, user: Candidate):
    return project_match.recommend(db,user,data.goal,data.fresh)


@router.post("/start")
def start(data: Start, db: DB, user: Candidate):
    return svc.from_catalog(db,user.id,data)


@router.post("/custom")
def custom(data: Custom, db: DB, user: Candidate):
    if set(data.skills)-set(catalogue(db)[0]):
        raise HTTPException(422,"Choose skills from the list")
    return svc.custom(db,user.id,data)


@router.get("/skills")
def skills(db: DB, user: Candidate, project: int | None = None):
    if project:
        svc.owned(db,user.id,project)
    return practical_evidence.report(db,user,project)


@router.get("/github")
def github_status(db: DB, user: Candidate):
    return github.status(db,user.id)


@router.post("/github/challenge")
def challenge(data: Login, db: DB, user: Candidate):
    return github.challenge(db,user.id,data.login)


@router.post("/github/verify")
def verify(db: DB, user: Candidate):
    return github.verify(db,user.id)


@router.delete("/github")
def disconnect(db: DB, user: Candidate):
    return github.disconnect(db,user.id)


@router.get("/github/available")
def github_available(db: DB, user: Candidate):
    return github.available(db,user.id)


@router.get("/github/repositories")
def repositories(db: DB, user: Candidate):
    return github.listing(db,user.id)


@router.post("/github/repositories")
def choose(data: Choose, db: DB, user: Candidate):
    return github.choose(db,user.id,data.github,data.project,data.store_code,data.ai_code)


@router.patch("/github/repositories/{rid}")
def change(rid: int, data: Change, db: DB, user: Candidate):
    values = data.model_dump(exclude_unset=True)
    if not values or any(values.get(k,False) is None for k in ("store_code","ai_code")):
        raise HTTPException(422,"Choose a setting to change")
    return github.change(db,user.id,rid,values)


@router.delete("/github/repositories/{rid}")
def remove(rid: int, db: DB, user: Candidate):
    return github.remove(db,user.id,rid)


@router.post("/github/repositories/{rid}/analyze")
def analyze(rid: int, db: DB, user: Candidate):
    check_cost("repository",user.id)
    return github.analyze(db,user.id,rid)


@router.get("/github/repositories/{rid}/analysis")
def analysis(rid: int, db: DB, user: Candidate, run: int | None = None):
    return github.result(db,user.id,rid,run)


@router.get("/github/repositories/{rid}/runs")
def runs(rid: int, db: DB, user: Candidate):
    return github.runs(db,user.id,rid)


@router.delete("/github/repositories/{rid}/analysis")
def clear(rid: int, db: DB, user: Candidate):
    return github.clear(db,user.id,rid)


@router.get("/{pid}")
def detail(pid: int, db: DB, user: Candidate):
    return svc.detail(db,user.id,pid)


@router.put("/{pid}/status")
def status(pid: int, data: Status, db: DB, user: Candidate):
    return svc.set_status(db,user.id,pid,data.status)


@router.put("/{pid}/ai")
def ai(pid: int, data: Allowed, db: DB, user: Candidate):
    return svc.set_ai(db,user.id,pid,data.allowed)


@router.put("/{pid}/milestones/{mid}")
def report(pid: int, mid: int, data: Progress, db: DB, user: Candidate):
    return svc.report(db,user.id,pid,mid,data.status)


@router.put("/{pid}/milestones/{mid}/tasks/{index}")
def task(pid: int, mid: int, index: int, data: Done, db: DB, user: Candidate):
    return svc.set_task(db,user.id,pid,mid,index,data.done)


@router.post("/{pid}/milestones/{mid}/submissions")
def submit(pid: int, mid: int, data: Submission, db: DB, user: Candidate):
    return svc.submit(db,user.id,pid,mid,data)


@router.get("/{pid}/milestones/{mid}/submissions")
def submissions(pid: int, mid: int, db: DB, user: Candidate):
    return svc.history(db,user.id,pid,mid)


@router.get("/{pid}/mentor")
def mentor_history(pid: int, db: DB, user: Candidate):
    return mentor.history(db,user.id,pid)


@router.post("/{pid}/mentor")
def ask(pid: int, data: Ask, db: DB, user: Candidate):
    return mentor.start(db,user.id,pid,data)


@router.get("/{pid}/mentor/{sid}")
def mentor_view(pid: int, sid: int, db: DB, user: Candidate):
    return mentor.view(db,user.id,pid,sid)


@router.post("/{pid}/mentor/{sid}/stop")
def mentor_stop(pid: int, sid: int, db: DB, user: Candidate):
    return mentor.stop(db,user.id,pid,sid)


@router.post("/{pid}/proposals/{nid}")
def decide(pid: int, nid: int, data: Decision, db: DB, user: Candidate):
    return mentor.decide(db,user.id,pid,nid,data.accept)


@router.get("/{pid}/vivas")
def vivas(pid: int, db: DB, user: Candidate):
    return viva.history(db,user.id,pid)


@router.post("/{pid}/vivas")
def viva_start(pid: int, db: DB, user: Candidate):
    return viva.start(db,user.id,pid)


@router.get("/{pid}/vivas/{vid}")
def viva_view(pid: int, vid: int, db: DB, user: Candidate):
    return viva.view(db,user.id,pid,vid)


@router.post("/{pid}/vivas/{vid}/answers")
def viva_answer(pid: int, vid: int, data: Reply, db: DB, user: Candidate):
    return viva.answer(db,user.id,pid,vid,data.position,data.answer)


@router.post("/{pid}/vivas/{vid}/finish")
def viva_end(pid: int, vid: int, db: DB, user: Candidate):
    return viva.end(db,user.id,pid,vid)


@router.get("/{pid}/evaluation")
def evaluation(pid: int, db: DB, user: Candidate):
    return project_report.current(db,user.id,pid,"evaluation")


@router.post("/{pid}/evaluation")
def evaluate(pid: int, db: DB, user: Candidate):
    return project_report.evaluation(db,user.id,pid)


@router.get("/{pid}/portfolio")
def portfolio(pid: int, db: DB, user: Candidate):
    return project_report.current(db,user.id,pid,"portfolio")


@router.post("/{pid}/portfolio")
def generate(pid: int, db: DB, user: Candidate):
    return project_report.generate(db,user.id,pid)


@router.put("/{pid}/portfolio")
def edit(pid: int, data: Edit, db: DB, user: Candidate):
    return project_report.edit(db,user.id,pid,data.version,data.sections)


@router.get("/{pid}/portfolio/{kind}")
def export(pid: int, kind: Literal["docx","md"], db: DB, user: Candidate):
    data,media,name = project_report.export(db,user.id,pid,kind)
    return Response(data,media_type=media,headers={"Content-Disposition":f'attachment; filename="{name}"',"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff"})

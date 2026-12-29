"""Configurable hiring workflows and the state machine that moves an application through one.

    active    -> active (advance, return) | on_hold | selected (from the decision stage) | rejected | withdrawn
    on_hold   -> active | rejected | withdrawn
    selected  -> selected (offer, joining) | completed | rejected | withdrawn
    rejected  -> active (reopen)
    withdrawn and completed are final

Every change locks one row, checks the revision the person saw, and appends to a history that is never edited.
No result, score or date moves anybody. A person with the right permission always does.
"""
from datetime import timedelta
from hashlib import sha256
import json

from fastapi import HTTPException
from sqlalchemy import delete, func, insert, select, update

from app import models as m
from app.models import workflow_tables as W
from app.services.hiring import events, pools, teams
from app.services.roadmap import now

T, V, S, R, J, I, X, U = (W[k] for k in ("templates","versions","stages","reviewers","jobs","instances","moves","reviews"))
KINDS = dict(review="Application review",screening="Resume screening",mcq="MCQ assessment",aptitude="Aptitude assessment",coding="Coding assessment",practical="Practical assignment",technical_interview="Technical interview",
    hr_interview="HR interview",manager_interview="Hiring manager interview",documents="Document review",decision="Final decision",offer="Offer",joining="Joining",custom="Custom stage")
TESTS, INTERVIEWS, AFTER = ("mcq","aptitude","coding","practical"), ("technical_interview","hr_interview","manager_interview"), ("offer","joining")
NEEDS = dict(reviews="Every assigned review is finished",assessment="The assessment is submitted and marked as passed",interview="The interview is completed",scorecards="Every requested scorecard is submitted")
FROM = dict(advance=("active","selected"),hold=("active",),resume=("on_hold",),skip=("active","selected"),select=("active",),reject=("active","on_hold","selected"),withdraw=("active","on_hold","selected"),reopen=("rejected",),complete=("selected",))
FROM["return"] = ("active",)
NEED = dict(advance="move",hold="move",resume="move",skip="move",select="decide",reject="decide",reopen="decide",override="decide")
NEED["return"] = "move"
Z = m.ApplicationStatusEnum


def stage(name, kind, days=None, optional=False, requires=(), instructions=""):
    return dict(name=name,kind=kind,days=days,optional=optional,requires=list(requires),instructions=instructions,assessment=None,rubric=None,reviewers=[])


EXAMPLES = dict(software=dict(name="Software Developer",note="Screening, a coding assessment, two interviews and a decision.",stages=[stage("Application review","review",3,requires=["reviews"]),stage("Resume screening","screening",3),
        stage("Coding assessment","coding",7,requires=["assessment"]),stage("Technical interview","technical_interview",10,requires=["interview","scorecards"]),stage("Hiring manager interview","manager_interview",7,True,["interview"]),
        stage("Final decision","decision",3),stage("Offer","offer",7),stage("Joining","joining")]),
    analyst=dict(name="Data Analyst",note="An MCQ assessment, a practical assignment and one interview.",stages=[stage("Application review","review",3),stage("SQL and statistics assessment","mcq",7,requires=["assessment"]),stage("Practical assignment","practical",7,True),
        stage("Technical interview","technical_interview",10,requires=["interview","scorecards"]),stage("HR interview","hr_interview",7,True,["interview"]),stage("Final decision","decision",3),stage("Offer","offer",7),stage("Joining","joining")]),
    internship=dict(name="Internship",note="A short process for students.",stages=[stage("Application review","review",5),stage("Aptitude assessment","aptitude",7,requires=["assessment"]),stage("Interview","technical_interview",7,requires=["interview"]),
        stage("Final decision","decision",3),stage("Offer","offer",7),stage("Joining","joining")]))


# Templates --------------------------------------------------------------------

def template(db, c, tid, write=False):
    q = select(T).where(T.c.id==tid,T.c.company==c.company.id)
    row = db.execute(q.with_for_update() if write else q).first()
    if not row:
        raise HTTPException(404,"Workflow not found")
    return row


def stages(db, vid):
    people = {}
    for r in db.execute(select(R).join(S,S.c.id==R.c.stage).where(S.c.version==vid).order_by(R.c.user_id)):
        people.setdefault(r.stage,[]).append(r.user_id)
    return [dict(id=r.id,position=r.position,name=r.name,kind=r.kind,label=KINDS[r.kind],optional=r.optional,days=r.days,assessment=r.assessment,rubric=r.rubric,requires=r.requires,instructions=r.instructions,reviewers=people.get(r.id,[]))
        for r in db.execute(select(S).where(S.c.version==vid).order_by(S.c.position))]


def check(db, c, rows, publish=False):
    """Every rule in one place. A draft may be incomplete, a published version may not."""
    from app.services.hiring import scorecards
    problems, kinds = [], [s["kind"] for s in rows]
    names = [s["name"].casefold() for s in rows]
    if len(set(names))!=len(names):
        problems.append("Give each stage its own name.")
    if kinds.count("decision")!=1:
        problems.append("Add exactly one final decision stage.")
    else:
        d = kinds.index("decision")
        if d==0:
            problems.append("Add at least one stage before the final decision.")
        if any(k in AFTER for k in kinds[:d]):
            problems.append("Offer and joining come after the final decision.")
        if any(k not in AFTER for k in kinds[d+1:]):
            problems.append("Only offer and joining can follow the final decision.")
        if rows[d]["optional"]:
            problems.append("The final decision cannot be optional.")
    if kinds.count("offer")>1 or kinds.count("joining")>1 or "joining" in kinds and ("offer" not in kinds or kinds.index("joining")<kinds.index("offer")):
        problems.append("Joining needs one offer stage before it.")
    tests = {a.id:a for a in db.query(m.Assessment).filter(m.Assessment.company_id==c.company.id,m.Assessment.id.in_([s["assessment"] for s in rows if s["assessment"]] or [0]))}
    for s in rows:
        allowed = {"reviews"}|({"assessment"} if s["kind"] in TESTS else set())|({"interview","scorecards"} if s["kind"] in INTERVIEWS else set())|({"scorecards"} if s["rubric"] else set())
        if set(s["requires"])-allowed:
            problems.append(f"“{s['name']}” asks for something that this kind of stage cannot have.")
        if s["assessment"]:
            if s["kind"] not in TESTS:
                problems.append(f"“{s['name']}” is not an assessment stage.")
            elif s["assessment"] not in tests:
                raise HTTPException(404,"Assessment not found")
            elif publish and tests[s["assessment"]].status!=m.CompanyAssessmentStatusEnum.published:
                problems.append(f"Publish the assessment of “{s['name']}” first.")
        elif publish and "assessment" in s["requires"]:
            problems.append(f"Link an assessment to “{s['name']}”, or do not require one.")
        if s["rubric"]:
            scorecards.rubric(db,c,s["rubric"])
        if s["reviewers"]:
            teams.evaluators(db,c.company.id,s["reviewers"])
        elif publish and "reviews" in s["requires"]:
            problems.append(f"Choose reviewers for “{s['name']}”, or do not require reviews.")
    return problems


def put_stages(db, vid, rows):
    db.execute(delete(S).where(S.c.version==vid))
    for n,s in enumerate(rows,1):
        sid = db.execute(insert(S).values(version=vid,position=n,**{k:s[k] for k in ("name","kind","optional","days","assessment","rubric","requires","instructions")}).returning(S.c.id)).scalar()
        if s["reviewers"]:
            db.execute(insert(R),[dict(stage=sid,user_id=u) for u in dict.fromkeys(s["reviewers"])])


def create(db, c, name, note, rows):
    if db.scalar(select(T.c.id).where(T.c.company==c.company.id,T.c.name==name)):
        raise HTTPException(409,"A workflow with this name exists.")
    check(db,c,rows)
    tid = db.execute(insert(T).values(company=c.company.id,name=name,note=note,created_by=c.user.id).returning(T.c.id)).scalar()
    vid = db.execute(insert(V).values(template=tid,created_by=c.user.id).returning(V.c.id)).scalar()
    put_stages(db,vid,rows)
    teams.log(db,c,"created","workflow",tid,name=name)
    return tid


def draft(db, c, tid):
    """The editable version. Editing a published workflow starts a copy, so running applications keep theirs."""
    row = template(db,c,tid,True)
    last = db.execute(select(V).where(V.c.template==tid).order_by(V.c.number.desc()).limit(1)).first()
    if last.status=="draft":
        return row,last.id
    vid = db.execute(insert(V).values(template=tid,number=last.number+1,created_by=c.user.id).returning(V.c.id)).scalar()
    put_stages(db,vid,stages(db,last.id))
    return row,vid


def edit(db, c, tid, name, note, rows, archived=False):
    row,vid = draft(db,c,tid)
    if name!=row.name and db.scalar(select(T.c.id).where(T.c.company==c.company.id,T.c.name==name)):
        raise HTTPException(409,"A workflow with this name exists.")
    check(db,c,rows)
    db.execute(update(T).where(T.c.id==tid).values(name=name,note=note,archived=archived,updated=now()))
    put_stages(db,vid,rows)
    teams.log(db,c,"edited","workflow",tid)


def publish(db, c, tid):
    template(db,c,tid,True)
    v = db.execute(select(V).where(V.c.template==tid,V.c.status=="draft")).first()
    if not v:
        raise HTTPException(409,"There are no unpublished changes.")
    problems = check(db,c,stages(db,v.id),True)
    if problems:
        raise HTTPException(422," ".join(problems))
    db.execute(update(V).where(V.c.id==v.id).values(status="published",published=now()))
    teams.log(db,c,"published","workflow",tid,version=v.number)
    return v.id


def view(db, c, tid):
    row = template(db,c,tid)
    versions = db.execute(select(V).where(V.c.template==tid).order_by(V.c.number.desc())).all()
    used = dict(db.execute(select(I.c.version,func.count()).where(I.c.version.in_([v.id for v in versions])).group_by(I.c.version)).all())
    jobs = db.execute(select(m.Job.id,m.Job.title,V.c.number).join(J,J.c.job==m.Job.id).join(V,V.c.id==J.c.version).where(V.c.template==tid).order_by(m.Job.id)).all()
    newest = stages(db,versions[0].id)
    return dict(id=row.id,name=row.name,note=row.note,archived=row.archived,editing=versions[0].status=="draft",stages=newest,problems=check(db,c,newest,True) if versions[0].status=="draft" else [],
        versions=[dict(id=v.id,number=v.number,status=v.status,published=v.published,applications=used.get(v.id,0)) for v in versions],jobs=[dict(id=j.id,title=j.title,version=j.number) for j in jobs])


def listing(db, c):
    return [view(db,c,t) for t in db.scalars(select(T.c.id).where(T.c.company==c.company.id).order_by(T.c.archived,T.c.name))]


def assign(db, c, jid, tid):
    """Use the newest published version for a vacancy. Applications that already run keep their version."""
    pools.own_job(db,c,jid)
    if template(db,c,tid).archived:
        raise HTTPException(409,"This workflow is archived.")
    vid = db.scalar(select(V.c.id).where(V.c.template==tid,V.c.status=="published").order_by(V.c.number.desc()).limit(1))
    if not vid:
        raise HTTPException(409,"Publish the workflow first.")
    from sqlalchemy.dialects.postgresql import insert as upsert
    values = dict(version=vid,assigned_by=c.user.id,updated=now())
    db.execute(upsert(J).values(job=jid,**values).on_conflict_do_update(index_elements=["job"],set_=values))
    teams.log(db,c,"assigned to job","workflow",tid,job=jid)
    return vid


# Running applications ----------------------------------------------------------

def ordered(db, vid):
    return db.execute(select(S).where(S.c.version==vid).order_by(S.c.position)).all()


def record(db, inst, action, to_state, actor, source=None, target=None, reason="", key=None, digest=None):
    return db.execute(insert(X).values(instance=inst.id,action=action,from_stage=source,to_stage=target,from_state=inst.state,to_state=to_state,actor=actor,reason=reason,key=key,digest=digest).returning(X.c.id)).scalar()


def enter(db, inst, s, move, app):
    """What starting a stage sets up. Side effects outside this row go through the outbox."""
    due = now()+timedelta(days=s.days) if s.days else None
    from sqlalchemy.dialects.postgresql import insert as upsert
    reviewers = list(db.scalars(select(R.c.user_id).where(R.c.stage==s.id)))
    if reviewers:
        db.execute(upsert(U).values([dict(instance=inst.id,stage=s.id,reviewer=u,due=due) for u in reviewers]).on_conflict_do_update(index_elements=["instance","stage","reviewer"],set_=dict(status="assigned",finished=None,due=due)))
    company = app.job.company_id
    if s.kind in TESTS and s.assessment:
        events.emit(db,f"stage-assessment:{move}","stage.assessment",company,f"application:{app.id}",instance=inst.id,stage=s.id)
    events.notify(db,f"review:{move}",reviewers,"Review requested",f"Please review a candidate for {app.job.title} in “{s.name}”.","/company/my-reviews",company=company,correlation=f"application:{app.id}")
    return due


def start(db, app, actor=None):
    """Put an application into the workflow of its vacancy. Does nothing without one, or when it already runs."""
    vid = db.scalar(select(J.c.version).where(J.c.job==app.job_id))
    if not vid or db.scalar(select(I.c.id).where(I.c.application==app.id)):
        return None
    first = ordered(db,vid)[0]
    inst = db.execute(insert(I).values(application=app.id,version=vid,stage=first.id).returning(I)).first()
    move = record(db,inst,"start","active",actor,None,first.id)
    db.execute(update(I).where(I.c.id==inst.id).values(due=enter(db,inst,first,move,app)))
    return inst.id


def held(db, c, iid):
    row = db.execute(select(I).join(m.Application.__table__,m.Application.id==I.c.application).join(m.Job.__table__,m.Job.id==m.Application.job_id).where(I.c.id==iid,m.Job.company_id==c.company.id).with_for_update(of=I)).first()
    if not row:
        raise HTTPException(404,"This application is not in a workflow of your company.")
    return row


def blockers(db, inst, s):
    """What the stage still asks for, in words."""
    out = []
    if "reviews" in s.requires and (n := db.scalar(select(func.count()).select_from(U).where(U.c.instance==inst.id,U.c.stage==s.id,U.c.status!="done"))):
        out.append(f"{n} review{'s'*(n!=1)} not finished")
    if "assessment" in s.requires:
        t = W["tests"]
        state = db.scalar(select(t.c.status).where(t.c.instance==inst.id,t.c.stage==s.id).order_by(t.c.attempt.desc()).limit(1))
        if state!="passed":
            out.append({None:"No assessment is assigned",'assigned':"The assessment is not submitted",'submitted':"The assessment result is not reviewed",'not_passed':"The assessment was marked as not passed",'missed':"The assessment was missed"}[state])
    D = W["details"]
    if "interview" in s.requires or "scorecards" in s.requires:
        rounds = db.execute(select(m.Interview.id,m.Interview.status).join(D,D.c.interview==m.Interview.id).where(m.Interview.application_id==inst.application,D.c.stage==s.id)).all()
        if "interview" in s.requires and not any(r.status==m.InterviewStatusEnum.completed for r in rounds):
            out.append("The interview is not completed")
        if "scorecards" in s.requires:
            K = W["cards"]
            cards = list(db.scalars(select(K.c.status).where(K.c.application==inst.application,(K.c.stage==s.id)|K.c.interview.in_([r.id for r in rounds if r.status!=m.InterviewStatusEnum.cancelled] or [0]))))
            if not cards:
                out.append("No scorecard was requested")
            elif cards.count("draft"):
                out.append(f"{cards.count('draft')} scorecard{'s'*(cards.count('draft')!=1)} not submitted")
    return out


def actions(inst, path, can):
    """What this person may do now. The page shows only these, and `move` checks them again."""
    here = next(n for n,s in enumerate(path) if s.id==inst.stage)
    s, last = path[here],here==len(path)-1
    out = []
    for a,states in FROM.items():
        if inst.state not in states or a in ("withdraw","complete") or NEED[a] not in can:
            continue
        if a in ("advance","skip") and (last or s.kind=="decision") or a=="skip" and not s.optional or a=="return" and here==0 or a=="select" and s.kind!="decision" or a=="advance" and inst.state=="selected" and s.kind not in AFTER:
            continue
        out.append(a)
    return out


def move(db, c, iid, action, reason="", to=None, key=None, revision=None, override=False):
    """The only way a person changes a running application. Returns the history row's id."""
    c.need(NEED[action])
    inst = held(db,c,iid)
    digest = sha256(json.dumps([action,to,reason,override]).encode()).hexdigest()
    if key:
        old = db.execute(select(X.c.id,X.c.digest).where(X.c.instance==iid,X.c.key==key)).first()
        if old:
            if old.digest!=digest:
                raise HTTPException(409,"This request key was used for another change.")
            return old.id           # The same request again.
    if revision is not None and revision!=inst.revision:
        raise HTTPException(409,"This application was changed by someone else. Reload it first.")
    path = ordered(db,inst.version)
    if action not in actions(inst,path,teams.ROLES["owner"]):
        raise HTTPException(409,f"“{action.capitalize()}” is not possible while the application is {inst.state.replace('_',' ')} in this stage.")
    if action in ("return","hold","reject","reopen") and not reason.strip():
        raise HTTPException(422,"Give a reason. It is kept in the internal history.")
    app = db.get(m.Application,inst.application,with_for_update=True,populate_existing=True)
    if app.status==Z.withdrawn or not app.user.is_active or app.user.deleted_at:
        raise HTTPException(409,"The candidate has withdrawn or closed their account.")
    here = next(n for n,s in enumerate(path) if s.id==inst.stage)
    s, target, state = path[here],None,inst.state
    if action in ("advance","select"):
        open_ = blockers(db,inst,s)
        if open_ and not override:
            raise HTTPException(409,"Not ready: "+"; ".join(open_)+".")
        if open_:
            c.need("decide")
            if not reason.strip():
                raise HTTPException(422,"Give a reason for going on without the open items.")
            record(db,inst,"override",inst.state,c.user.id,s.id,s.id,reason+" ("+"; ".join(open_)+")")
    if action in ("advance","skip"):
        target = path[here+1]
    elif action=="select":
        state, target = "selected",path[here+1] if here+1<len(path) else None
    elif action=="return":
        target = next((x for x in path[:here] if x.id==to),None) if to else path[here-1]
        if not target:
            raise HTTPException(422,"Choose an earlier stage.")
    else:
        state = dict(hold="on_hold",resume="active",reject="rejected",reopen="active")[action]
        if action=="reopen" and s.kind in AFTER:
            target = next(x for x in path if x.kind=="decision")
    if action=="reject":
        from app.services.hiring import offers
        if offers.live(db,app.id):
            raise HTTPException(409,"Withdraw the offer first.")
    move_id = record(db,inst,action,state,c.user.id,s.id,target.id if target else s.id,reason,key,digest)
    settle(db,inst,app,state,target,move_id,action)
    teams.log(db,c,action,"application",app.id,stage=(target or s).name)
    return move_id


def settle(db, inst, app, state, target, move_id, action):
    """Write the new position, keep the older status field in step and tell the candidate what concerns them."""
    values = dict(state=state,revision=I.c.revision+1)
    if target:
        values.update(stage=target.id,entered=now(),due=enter(db,inst,target,move_id,app))
    if state in ("rejected","withdrawn"):
        close(db,inst,app)
        values["due"] = None
    db.execute(update(I).where(I.c.id==inst.id).values(**values))
    if state=="rejected":
        app.status = Z.rejected
    elif state=="withdrawn":
        app.status = Z.withdrawn
    elif state in ("selected","completed"):
        app.status = Z.accepted
    elif app.status in (Z.rejected,Z.accepted) or app.status==Z.applied and target and target.position>1:
        app.status = Z.shortlisted
    db.flush()
    told = dict(select="You have been selected. The company will contact you about the next step.",reject="The company has closed your application for this role.",hold="Your application is on hold. You do not need to do anything.",
        resume="Your application is active again.",reopen="Your application has been reopened.")
    text = told.get(action) or (f"Your application moved to “{target.name}”." if target and action in ("advance","skip") else None)
    if text:
        events.notify(db,f"move:{move_id}",[app.user_id],"Application update",f"{app.job.title}: {text}",f"/dashboard/applications?track={app.id}",type="application",company=app.job.company_id,correlation=f"application:{app.id}")


def close(db, inst, app):
    """Nobody should prepare for something that will not happen."""
    from app.services import scheduling
    db.execute(delete(U).where(U.c.instance==inst.id,U.c.status=="assigned"))
    db.execute(delete(W["cards"]).where(W["cards"].c.application==app.id,W["cards"].c.status=="draft"))
    for row in db.query(m.Interview).filter_by(application_id=app.id,status=m.InterviewStatusEnum.scheduled).with_for_update():
        row.status = m.InterviewStatusEnum.cancelled
        row.interview_preferences = {**(row.interview_preferences or {}),"response":"cancelled"}
        db.execute(update(W["details"]).where(W["details"].c.interview==row.id).values(cancel_reason="The application was closed."))
        scheduling.record(db,row,app.job.company.user_id,"application_closed")


def follow(db, app, actor, action):
    """A change made outside the workflow, such as the older status control or the candidate's own withdrawal."""
    if not teams.ready(db):
        return
    inst = db.execute(select(I).where(I.c.application==app.id).with_for_update()).first()
    from app.services.hiring import offers
    if action=="withdraw":
        offers.candidate_left(db,app)
    if not inst or inst.state not in FROM[action]:
        return
    state = dict(withdraw="withdrawn",reject="rejected",complete="completed")[action]
    settle(db,inst,app,state,None,record(db,inst,action,state,actor,inst.stage,inst.stage),"withdraw" if action=="withdraw" else action)


def withdrawn(db, app, user):
    """The candidate withdraws through the older endpoint. It closes everything that is still open."""
    if not teams.ready(db):
        return
    state = db.scalar(select(I.c.state).where(I.c.application==app.id))
    if state=="completed":
        raise HTTPException(409,"You have joined already, so this application cannot be withdrawn.")
    follow(db,app,user.id,"withdraw")
    events.notify(db,f"withdrawn:{app.id}",teams.people(db,app.job.company_id,"move"),"Application withdrawn",f"A candidate withdrew their application for {app.job.title}.",f"/company/pipeline?application={app.id}",type="application",company=app.job.company_id)


def arrived(db, app):
    """The owner is told by the older code, so this is for the rest of the team."""
    company = app.job.company
    events.notify(db,f"applied:{app.id}",[u for u in teams.people(db,company.id,"applications") if u!=company.user_id],"New Application",f"{app.user.name} applied for {app.job.title}","/company/applicants",type="application",company=company.id)


def legacy(db, app, status, actor):
    """The older status control. With a workflow it may only close an application, never skip a stage."""
    if not teams.ready(db):
        return
    from app.services.hiring import offers
    state = db.scalar(select(I.c.state).where(I.c.application==app.id))
    if state in ("withdrawn","completed") or state and status!=Z.rejected:
        raise HTTPException(409,"This application runs in a hiring workflow. Move it there.")
    if status!=Z.accepted and offers.live(db,app.id):
        raise HTTPException(409,"This application has an offer. Withdraw the offer first.")
    if state:
        follow(db,app,actor,"reject")


def forward(db, app, kind, actor=None):
    """An accepted offer or a confirmed joining moves a selected application within the stages after the decision."""
    inst = db.execute(select(I).where(I.c.application==app.id).with_for_update()).first()
    if not inst or inst.state!="selected":
        return
    path = ordered(db,inst.version)
    here = next(n for n,s in enumerate(path) if s.id==inst.stage)
    target = next((s for s in path[here+1:] if s.kind==kind),None)
    if target:
        settle(db,inst,app,"selected",target,record(db,inst,"advance","selected",actor,inst.stage,target.id),"offer accepted")


def bulk(db, c, ids, action, reason="", key=None, apply=False, override=False):
    """Preview, or apply one by one. Each application succeeds or fails alone, and a repeat changes nothing twice."""
    c.need(NEED[action])
    out = []
    names = {r.id:r.name for r in db.execute(select(I.c.id,m.User.name).join(m.Application.__table__,m.Application.id==I.c.application).join(m.User.__table__,m.User.id==m.Application.user_id).join(m.Job.__table__,m.Job.id==m.Application.job_id).where(I.c.id.in_(ids),m.Job.company_id==c.company.id))}
    for i in sorted(set(ids)):
        item = dict(id=i,name=names.get(i),ok=False,message="")
        try:
            with db.begin_nested() as point:
                move(db,c,i,action,reason or "Bulk action",None,f"{key}:{i}" if key else None,None,override)
                item.update(ok=True,message="Done" if apply else "Ready")
                if not apply:
                    point.rollback()
        except HTTPException as exc:
            item["message"] = exc.detail
        out.append(item)
    return dict(applied=apply,ready=sum(x["ok"] for x in out),total=len(out),items=out)


def enrol(db, c, jid):
    """Applications that came before the workflow start at its first stage. Closed ones are left alone."""
    job = pools.own_job(db,c,jid)
    if not db.scalar(select(J.c.version).where(J.c.job==jid)):
        raise HTTPException(409,"Choose a workflow for this vacancy first.")
    n = 0
    for app in db.query(m.Application).filter(m.Application.job_id==job.id,m.Application.status.not_in((Z.withdrawn,Z.rejected,Z.accepted))).with_for_update():
        n += start(db,app,c.user.id) is not None
    teams.log(db,c,"applications enrolled","workflow",None,job=jid,count=n)
    return n


# Reviews and notes --------------------------------------------------------------

def finish_review(db, c, rid, note):
    row = db.execute(select(U).where(U.c.id==rid,U.c.reviewer==c.user.id).with_for_update()).first()
    if not row:
        raise HTTPException(404,"Review not found")
    held(db,c,row.instance)
    db.execute(update(U).where(U.c.id==rid).values(status="done",note=note,finished=now()))
    teams.log(db,c,"review finished","application",db.scalar(select(I.c.application).where(I.c.id==row.instance)))


def set_reviewers(db, c, iid, users):
    inst = held(db,c,iid)
    users = teams.evaluators(db,c.company.id,users)
    app = db.get(m.Application,inst.application)
    have = set(db.scalars(select(U.c.reviewer).where(U.c.instance==iid,U.c.stage==inst.stage)))
    db.execute(delete(U).where(U.c.instance==iid,U.c.stage==inst.stage,U.c.status=="assigned",U.c.reviewer.not_in(users or [0])))
    fresh = [u for u in users if u not in have]
    if fresh:
        db.execute(insert(U),[dict(instance=iid,stage=inst.stage,reviewer=u,due=inst.due) for u in fresh])
        name = db.scalar(select(S.c.name).where(S.c.id==inst.stage))
        events.notify(db,f"reviewers:{iid}:{inst.stage}:{inst.revision}:{'-'.join(map(str,fresh))}",fresh,"Review requested",f"Please review a candidate for {app.job.title} in “{name}”.","/company/my-reviews",company=c.company.id)
    teams.log(db,c,"reviewers changed","application",app.id,reviewers=users)


def note(db, c, application, body, shared):
    """Shared feedback is shown to the candidate. Everything else stays inside the company."""
    app = db.get(m.Application,application)
    if not app or app.job.company_id!=c.company.id:
        raise HTTPException(404,"Application not found")
    N = W["notes"]
    if shared:
        c.need("decide")
    nid = db.execute(insert(N).values(application=application,author=c.user.id,body=body,shared=shared).returning(N.c.id)).scalar()
    if shared:
        events.notify(db,f"note:{nid}",[app.user_id],"Feedback on your application",f"{c.company.name} shared feedback on your application for {app.job.title}.",f"/dashboard/applications?track={app.id}",type="application",company=c.company.id)
    return nid

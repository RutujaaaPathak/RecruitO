"""Who may do what for a company.

The account that created the company is its owner and needs no membership row, so accounts from before teams
keep working. Everyone else gets a role. The role maps to permissions here, and nowhere else.
"""
from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
import re
import secrets

from fastapi import Depends, HTTPException
from sqlalchemy import func, insert, inspect, or_, select, update

from app import models as m
from app.models import team_tables as T
from app.services.roadmap import now

M, I, A = T["members"], T["invites"], T["audit"]
EVALUATE = {"evaluate"}
VIEW = {"view"}
RECRUIT = VIEW|{"applications","contact","move","jobs","assessments","interviews","discover","invite","pools","offers","analytics","assistant"}
MANAGE = RECRUIT|EVALUATE|{"decide","workflows","scorecards","approve"}
ROLES = dict(owner=MANAGE|{"team","company"},hiring_manager=MANAGE,recruiter=RECRUIT,technical_interviewer=EVALUATE,hr_interviewer=EVALUATE,viewer=VIEW|{"analytics"})
LABELS = dict(owner="Owner",hiring_manager="Hiring Manager",recruiter="Recruiter",technical_interviewer="Technical Interviewer",hr_interviewer="HR Interviewer",viewer="Viewer")
LAST = "0043_offers_joining"
VALID = timedelta(days=7)
_ready = set()

# What the endpoints from before teams need. The first match decides, and no match means no access for a member.
OPEN = "open"
RULES = [(verbs,re.compile("^"+path+"$"),need) for verbs,path,need in (
    ("GET POST PUT PATCH DELETE",r"/hiring(/.*)?",OPEN),                      # These check permissions themselves.
    ("GET POST",r"/notifications(/.*)?",OPEN), ("GET POST",r"/settings/2fa(/.*)?",OPEN), ("POST",r"/settings/delete-account",OPEN), ("GET",r"/settings",OPEN),
    ("GET",r"/api/user/profile",OPEN), ("GET",r"/companies/(me|\d+)",OPEN), ("GET",r"/jobs(/\d+)?",OPEN), ("GET",r"/api/company/data","analytics"),
    ("PUT",r"/settings|/companies/\d+","company"), ("PUT",r"/settings/applications/\d+/stage","move"), ("POST",r"/settings/interviews/\d+/warning","interviews"),
    ("GET",r"/jobs/\d+/(ranking/history|reviews|applications/\d+/skill-verification)","applications"), ("POST",r"/jobs/\d+/(ranking|reviews/\d+)","applications"),
    ("POST PUT DELETE",r"/jobs(/\d+)?","jobs"), ("GET",r"/applications(/.*)?","applications"), ("PUT",r"/applications/\d+","decide"),
    ("GET POST PUT",r"/interviews(/.*)?|/interview-scheduling(/.*)?","interviews"), ("GET POST PUT PATCH DELETE",r"/assessments(/.*)?","assessments"))]


def ready(db):
    """False while the migrations for hiring are pending. The rest of RecruitO then works as before."""
    try:
        engine = id(db.get_bind().engine)
        if engine not in _ready and inspect(db.connection()).has_table("assistant_calls"):
            _ready.add(engine)
    except (AttributeError,TypeError):      # A stand-in session without a real database.
        return False
    return engine in _ready


def require(db):
    if not ready(db):
        raise HTTPException(503,f"Hiring tools are not available yet. The database update {LAST} is pending.")


def membership(db, user):
    if user.role!=m.RoleEnum.company or not ready(db):
        return None
    return db.execute(select(M).where(M.c.user_id==user.id,M.c.status=="active")).first()


def mine(db, user):
    """SQL condition for the company this account works for."""
    own = m.Company.user_id==user.id
    return or_(own,m.Company.id==select(M.c.company).where(M.c.user_id==user.id,M.c.status=="active").scalar_subquery()) if ready(db) else own


def account(db, user):
    """The owner's account. Interview policy and calendars belong to it."""
    row = membership(db,user)
    return db.get(m.Company,row.company).user if row else user


def running(company):
    """Approved, and neither closed nor suspended."""
    return bool(company and company.approved and company.user.is_active and company.user.deleted_at is None)


def gate(db, user, method, path):
    """Checks a member on every request, also for endpoints that were written for the owner."""
    row = membership(db,user)
    if row is None:
        return
    need = next((n for verbs,rule,n in RULES if method in verbs.split() and rule.match(path.rstrip("/") or "/")),None)
    if need==OPEN:
        return
    if need is None or need not in ROLES[row.role]:
        raise HTTPException(403,"Your role in this company does not allow this.")
    if not running(db.get(m.Company,row.company)):
        raise HTTPException(403,"This company account is not active.")


@dataclass
class Context:
    user: m.User
    company: m.Company
    role: str

    @property
    def can(self):
        return ROLES[self.role]

    def need(self, permission):
        if permission not in self.can:
            raise HTTPException(403,"Your role in this company does not allow this.")


def context(db, user, active=True):
    require(db)
    if user.role!=m.RoleEnum.company:
        raise HTTPException(403,"Only company accounts can use the hiring tools.")
    company = db.query(m.Company).filter(mine(db,user)).first()
    if not company:
        raise HTTPException(404,"Create your company profile, or accept a team invitation, first.")
    if active and not running(company):
        raise HTTPException(403,"Your company is pending approval or is not active.")
    row = membership(db,user)
    return Context(user,company,row.role if row else "owner")


def allow(*permissions):
    """A dependency that gives the request its company and checks that the role has one of the permissions."""
    from app.auth import get_current_user
    from app.deps import get_db

    def dependency(user=Depends(get_current_user), db=Depends(get_db)):
        c = context(db,user)
        if permissions and not c.can.intersection(permissions):
            raise HTTPException(403,"Your role in this company does not allow this.")
        return c
    return dependency


def audit(db, company, actor, action, kind, target=None, correlation=None, **details):
    db.execute(insert(A).values(company=company,actor=actor,action=action,kind=kind,target=target,details=details,correlation=correlation))


def log(db, c, action, kind, target=None, **details):
    audit(db,c.company.id,c.user.id,action,kind,target,**details)


def people(db, company, permission=None):
    """{user id: role} of everyone active in the company, or of those who hold a permission."""
    rows = {db.scalar(select(m.Company.user_id).where(m.Company.id==company)):"owner"}
    U = m.User
    rows.update({r.user_id:r.role for r in db.execute(select(M.c.user_id,M.c.role).join(U,U.id==M.c.user_id).where(M.c.company==company,M.c.status=="active",U.is_active.is_(True),U.deleted_at.is_(None)))})
    return {k:v for k,v in rows.items() if permission is None or permission in ROLES[v]}


def names(db, ids):
    ids = {i for i in ids if i}
    return {r.id:r.name for r in db.execute(select(m.User.id,m.User.name).where(m.User.id.in_(ids)))} if ids else {}


def evaluators(db, company, ids):
    """Only active people of this company who may evaluate."""
    known = people(db,company,"evaluate")
    if set(ids)-set(known):
        raise HTTPException(422,"Choose reviewers and interviewers from your own team who may evaluate candidates.")
    return list(dict.fromkeys(ids))


# Members and invitations ----------------------------------------------------

def team(db, c):
    rows = db.execute(select(M,m.User.name,m.User.email).join(m.User,m.User.id==M.c.user_id).where(M.c.company==c.company.id).order_by(M.c.status,M.c.id)).all()
    owner = c.company.user
    invites = db.execute(select(I).where(I.c.company==c.company.id).order_by(I.c.id.desc()).limit(50)).all() if "team" in c.can else []
    return dict(owner=dict(user=owner.id,name=owner.name,email=owner.email,role="owner"),
        members=[dict(id=r.id,user=r.user_id,name=r.name,email=r.email,role=r.role,status=r.status,calendar=r.calendar is not None,since=r.created,ended=r.ended) for r in rows],
        invites=[dict(id=r.id,email=r.email,role=r.role,status="expired" if r.status=="pending" and r.expires<=now() else r.status,expires=r.expires,created=r.created) for r in invites],
        roles=[dict(key=k,label=LABELS[k],permissions=sorted(v)) for k,v in ROLES.items()])


def hashed(token):
    return sha256(token.encode()).hexdigest()


def invite(db, c, email, role):
    """Returns the token once. Only its hash is stored, and nothing is emailed."""
    email = email.strip().lower()
    db.execute(select(m.Company.id).where(m.Company.id==c.company.id).with_for_update())
    known = db.query(m.User).filter(func.lower(m.User.email)==email,m.User.deleted_at.is_(None)).first()
    if known and (known.id==c.company.user_id or db.scalar(select(M.c.id).where(M.c.user_id==known.id,M.c.company==c.company.id,M.c.status=="active"))):
        raise HTTPException(409,"This person is already in your team.")
    if db.scalar(select(func.count()).select_from(I).where(I.c.company==c.company.id,I.c.created>now()-timedelta(days=1)))>=30:
        raise HTTPException(429,"Your company has created 30 team invitations today. Try again tomorrow.")
    db.execute(update(I).where(I.c.company==c.company.id,I.c.email==email,I.c.status=="pending").values(status="revoked",decided=now()))
    token = secrets.token_urlsafe(32)
    row = db.execute(insert(I).values(company=c.company.id,email=email,role=role,token=hashed(token),expires=now()+VALID,created_by=c.user.id).returning(I)).first()
    log(db,c,"invited","team",row.id,role=role)
    return dict(id=row.id,email=email,role=role,expires=row.expires,token=token)


def revoke_invite(db, c, iid):
    if not db.execute(update(I).where(I.c.id==iid,I.c.company==c.company.id,I.c.status=="pending").values(status="revoked",decided=now())).rowcount:
        raise HTTPException(404,"Pending invitation not found")
    log(db,c,"invitation revoked","team",iid)


def accept(db, user, token):
    require(db)
    row = db.execute(select(I).where(I.c.token==hashed(token)).with_for_update()).first()
    # One answer for every reason, so that a token holder learns nothing about other accounts.
    if not row or row.status!="pending" or row.expires<=now() or row.email!=user.email.lower() or not running(db.get(m.Company,row.company)):
        raise HTTPException(404,"This invitation is not valid for your account, or it has expired.")
    if user.role!=m.RoleEnum.company:
        raise HTTPException(409,"Team members need a company account. Sign up as a company with this email address.")
    db.refresh(user,with_for_update=True)
    if db.query(m.Company).filter(m.Company.user_id==user.id).first():
        raise HTTPException(409,"This account already has its own company.")
    if membership(db,user):
        raise HTTPException(409,"This account already works for a company. Leave it first.")
    mid = db.execute(insert(M).values(company=row.company,user_id=user.id,role=row.role,added_by=row.created_by).returning(M.c.id)).scalar()
    db.execute(update(I).where(I.c.id==row.id).values(status="accepted",accepted_by=user.id,decided=now()))
    audit(db,row.company,user.id,"joined","team",mid,role=row.role)
    return row.company


def member(db, c, mid):
    row = db.execute(select(M).where(M.c.id==mid,M.c.company==c.company.id,M.c.status=="active").with_for_update()).first()
    if not row:
        raise HTTPException(404,"Team member not found")
    return row


def change(db, c, mid, role):
    row = member(db,c,mid)
    db.execute(update(M).where(M.c.id==mid).values(role=role))
    log(db,c,"role changed","team",mid,before=row.role,after=role)


def remove(db, c, mid):
    row = member(db,c,mid)
    end(db,row)
    log(db,c,"removed","team",mid,role=row.role)


def end(db, row):
    """Access stops at once. Submitted feedback stays, open duties are released."""
    from app.models import workflow_tables as W
    db.execute(update(M).where(M.c.id==row.id).values(status="revoked",ended=now()))
    db.execute(W["cards"].delete().where(W["cards"].c.reviewer==row.user_id,W["cards"].c.status=="draft"))
    db.execute(W["reviews"].delete().where(W["reviews"].c.reviewer==row.user_id,W["reviews"].c.status=="assigned"))
    db.execute(W["reviewers"].delete().where(W["reviewers"].c.user_id==row.user_id))


def trail(db, c, page=1, size=30):
    """Who did what in this company. Details hold ids and labels, never candidate text."""
    total = db.scalar(select(func.count()).select_from(A).where(A.c.company==c.company.id))
    rows = db.execute(select(A).where(A.c.company==c.company.id).order_by(A.c.id.desc()).limit(size).offset((page-1)*size)).all()
    who = names(db,[r.actor for r in rows])
    return dict(total=total,page=page,size=size,entries=[dict(id=r.id,action=r.action,kind=r.kind,target=r.target,details=r.details,by=who.get(r.actor,"RecruitO"),at=r.created) for r in rows])

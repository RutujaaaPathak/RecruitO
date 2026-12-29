"""Invitations to apply. RecruitO notifies the candidate in the app and sends no email.

    pending -> accepted | declined | withdrawn | expired

Accepting is not an application. The candidate still applies through the normal form with a resume they choose.
"""
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, insert, select, text as sql, update
from sqlalchemy.exc import IntegrityError

from app import models as m
from app.models import talent_tables as T
from app.services import deadlines, resume_versions
from app.services.hiring import events, pools, talent, teams
from app.services.roadmap import now

N, B, P = T["invitations"], T["messages"], T["profiles"]
DAILY, PERSON, MONTH = 50, 3, timedelta(days=30)


def open_job(db, job):
    if job.status!=m.JobStatusEnum.open or deadlines.passed(db,job):
        raise HTTPException(409,"This vacancy is closed or its deadline has passed, so nobody can be invited to it.")


def draft(db, c, uid, job):
    """A starting text from known facts. The recruiter edits it before sending."""
    row = talent.one(db,c.company.id,uid)
    from app.services.hiring import talent_search as search
    s = search.explain(db,c,uid,job)
    shown = [r["text"] for r in s["match"]["requirements"] if r["state"]=="demonstrated" and r["kind"]=="skill"][:3]
    why = f" The work you share with {search.scoring.join(shown)} relates to what this role asks for." if shown else ""
    name = row["real_name"].split()[0] if row["show_name"] and row["real_name"].strip() else ""
    return f"Hello{' '+name if name else ''},\n\n{c.company.name} is hiring for {job.title}.{why} If you are interested, you can read the listing and apply with a resume of your choice.\n\nYou can also ask a question here first."


def quota(db, c):
    used = db.scalar(select(func.count()).select_from(N).where(N.c.company==c.company.id,N.c.created>now()-timedelta(days=1)))
    return dict(limit=DAILY,used=used,left=max(0,DAILY-used))


def send(db, c, uid, jid, message, days):
    job = pools.own_job(db,c,jid)
    # One company at a time, so that parallel requests cannot pass the quota together.
    db.execute(sql("select pg_advisory_xact_lock(41,:c)"),dict(c=c.company.id))
    open_job(db,job)
    row = talent.one(db,c.company.id,uid)
    if not row["invites"]:
        raise HTTPException(409,"This candidate does not take invitations at the moment.")
    if db.query(m.Application.id).filter_by(job_id=jid,user_id=uid).first():
        raise HTTPException(409,"This candidate has already applied to this vacancy.")
    if quota(db,c)["left"]<=0:
        raise HTTPException(429,f"Your company has sent {DAILY} invitations in the last 24 hours. Try again later.")
    recent = db.execute(select(N.c.job,N.c.status).where(N.c.company==c.company.id,N.c.user_id==uid,N.c.created>now()-MONTH)).all()
    if any(r.job==jid and r.status=="declined" for r in recent):
        raise HTTPException(409,"This candidate declined this vacancy in the last 30 days.")
    if len(recent)>=PERSON:
        raise HTTPException(429,f"Your company has invited this candidate {PERSON} times in the last 30 days.")
    ends = now()+timedelta(days=days)
    if job.deadline:
        ends = min(ends,deadlines.read(db,[job])[job.id]["closes_at"])
    try:
        with db.begin_nested():
            iid = db.execute(insert(N).values(company=c.company.id,job=jid,user_id=uid,sender=c.user.id,message=message,expires=ends).returning(N.c.id)).scalar()
    except IntegrityError:
        raise HTTPException(409,"This candidate already has an open invitation for this vacancy.") from None
    teams.log(db,c,"sent","invitation",iid,job=jid)
    events.notify(db,f"invitation:{iid}",[uid],"Invitation to apply",f"{c.company.name} invites you to apply for {job.title}.",f"/dashboard/invitations?id={iid}",company=c.company.id)
    return iid


def view(db, r, side):
    job = db.get(m.Job,r.job)
    lines = db.execute(select(B).where(B.c.invitation==r.id).order_by(B.c.id)).all()
    out = dict(id=r.id,status="expired" if r.status=="pending" and r.expires<=now() else r.status,message=r.message,created=r.created,expires=r.expires,viewed=r.viewed is not None,responded=r.responded,application=r.application,contact_shared=r.contact,
        job=dict(id=job.id,title=job.title,location=job.location,type=job.type,open=job.status==m.JobStatusEnum.open and not deadlines.passed(db,job)),
        thread=[dict(id=x.id,mine=(x.author==r.user_id)==(side=="candidate"),body=x.body,at=x.created) for x in lines])
    if side=="candidate":
        return dict(out,company=dict(id=r.company,name=db.get(m.Company,r.company).name))
    # The name follows consent. An accepted invitation keeps the person recognisable to the company they answered.
    row = talent.load(db,r.company,[r.user_id]).get(r.user_id)
    named = talent.title(row) if row else db.get(m.User,r.user_id).name if r.status=="accepted" and r.contact else "Candidate no longer shared"
    return dict(out,candidate=dict(id=r.user_id,name=named,available=row is not None),contact=talent.contact(db,r.company,r.user_id),sender=teams.names(db,[r.sender]).get(r.sender))


def company_list(db, c, status=None, job=None, page=1, size=20):
    where = [N.c.company==c.company.id,*([N.c.job==job] if job else [])]
    if status:
        where.append((N.c.status==status) if status not in ("pending","expired") else (N.c.status=="pending")&(N.c.expires>now()) if status=="pending" else (N.c.status=="expired")|((N.c.status=="pending")&(N.c.expires<=now())))
    total = db.scalar(select(func.count()).select_from(N).where(*where))
    rows = db.execute(select(N).where(*where).order_by(N.c.id.desc()).limit(size).offset((page-1)*size)).all()
    return dict(total=total,page=page,size=size,quota=quota(db,c),invitations=[view(db,r,"company") for r in rows])


def mine(db, user):
    return [view(db,r,"candidate") for r in db.execute(select(N).where(N.c.user_id==user.id,N.c.status!="withdrawn").order_by(N.c.id.desc()).limit(100))]


def held(db, iid, *where):
    row = db.execute(select(N).where(N.c.id==iid,*where).with_for_update()).first()
    if not row:
        raise HTTPException(404,"Invitation not found")
    return row


def pending(r):
    if r.status!="pending" or r.expires<=now():
        raise HTTPException(409,"This invitation is no longer open.")


def opened(db, user, iid):
    held(db,iid,N.c.user_id==user.id,N.c.status!="withdrawn")
    db.execute(update(N).where(N.c.id==iid,N.c.viewed.is_(None)).values(viewed=now()))


def answer(db, user, iid, accept, contact=False, resume=None):
    r = held(db,iid,N.c.user_id==user.id)
    if r.status==("accepted" if accept else "declined"):
        return          # The same answer twice.
    pending(r)
    job = db.get(m.Job,r.job)
    if accept:
        open_job(db,job)
        if resume:
            resume_versions.owned(db,user.id,resume)
    db.execute(update(N).where(N.c.id==iid).values(status="accepted" if accept else "declined",contact=bool(accept and contact),resume=resume if accept else None,responded=now(),viewed=r.viewed or now()))
    teams.audit(db,r.company,user.id,"accepted" if accept else "declined","invitation",iid)
    events.notify(db,f"invitation:{iid}:answer",[r.sender],"Invitation "+("accepted" if accept else "declined"),f"A candidate {'accepted' if accept else 'declined'} the invitation for {job.title}."+(" They can now apply." if accept else ""),f"/company/talent?view=invitations&id={iid}",company=r.company)


def share(db, user, iid, on):
    """Contact details can be shared or taken back at any time."""
    if held(db,iid,N.c.user_id==user.id).status!="accepted":
        raise HTTPException(409,"Accept the invitation first.")
    db.execute(update(N).where(N.c.id==iid).values(contact=on))


def write(db, iid, body, user=None, c=None):
    """Questions and answers about one invitation."""
    r = held(db,iid,N.c.user_id==user.id if user else N.c.company==c.company.id)
    if r.status not in ("pending","accepted") or r.status=="pending" and r.expires<=now():
        raise HTTPException(409,"This invitation is closed.")
    if c and not talent.load(db,c.company.id,[r.user_id]) and r.status=="pending":
        raise HTTPException(409,"This candidate is no longer available to your company.")
    who = user or c.user
    if db.scalar(select(func.count()).select_from(B).where(B.c.invitation==iid,B.c.author==who.id,B.c.created>now()-timedelta(days=1)))>=20:
        raise HTTPException(429,"Too many messages for one day.")
    mid = db.execute(insert(B).values(invitation=iid,author=who.id,body=body).returning(B.c.id)).scalar()
    events.notify(db,f"invitation:{iid}:message:{mid}",[r.sender if user else r.user_id],"Message about an invitation","There is a new message about an invitation to apply.",f"/company/talent?view=invitations&id={iid}" if user else f"/dashboard/invitations?id={iid}",company=r.company)


def recall(db, c, iid):
    pending(held(db,iid,N.c.company==c.company.id))
    db.execute(update(N).where(N.c.id==iid).values(status="withdrawn",responded=now()))
    teams.log(db,c,"withdrawn","invitation",iid)


def applied(db, application):
    """Called in the transaction that creates an application."""
    r = db.execute(select(N).where(N.c.job==application.job_id,N.c.user_id==application.user_id,N.c.status.in_(("pending","accepted"))).with_for_update()).first()
    if r:
        db.execute(update(N).where(N.c.id==r.id).values(status="accepted",application=application.id,responded=r.responded or now()))
        teams.audit(db,r.company,application.user_id,"applied","invitation",r.id,application=application.id)
    return r


def expire(db):
    return db.execute(update(N).where(N.c.status=="pending",N.c.expires<=now()).values(status="expired")).rowcount

"""Offers with approval, immutable versions and negotiation, then joining.

    draft -> pending -> approved -> issued -> accepted | declined | expired | withdrawn
    pending -> draft (returned)          issued -> draft (a revision, as a new version)

A version is never edited after somebody else saw it. Terms that nobody entered are shown as not stated. An
acceptance is a recorded decision in RecruitO. It is not an electronic signature and claims no legal effect.
"""
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import io
import json
from xml.sax.saxutils import escape

from fastapi import HTTPException
from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import IntegrityError

from app import models as m
from app.models import offer_tables as T, workflow_tables as W
from app.services import job_fields as fields
from app.services.hiring import events, teams, workflow
from app.services.roadmap import now

O, V, E, G, L, H = T["offers"], T["versions"], T["events"], T["joining"], T["items"], T["history"]
LIVE = ("draft","pending","approved","issued","accepted")
TERMS = dict(position="Position",employment="Employment type",amount="Pay",variable="Variable pay",benefits="Benefits",start="Start date",location="Location",mode="Work mode",probation="Probation",notice="Notice period",conditions="Conditions",note="Message")
NOTICE = "This document shows the terms recorded in RecruitO. It is not signed and does not replace an employment contract."


def day(value):
    return f"{date.fromisoformat(value):%d %B %Y}" if value else None


def readable(terms):
    """[(label, text)] for the page and the files. A gap stays visible as a gap."""
    out = []
    for key,label in TERMS.items():
        v = terms.get(key)
        if key=="amount":
            v = fields.pay(dict(salary_min=v,salary_max=v,currency=terms.get("currency"),period=terms.get("period"))) if v is not None else None
        elif key=="start":
            v = day(v)
        elif key=="employment":
            v = fields.EMPLOYMENT.get(v)
        elif key=="mode":
            v = fields.MODES.get(v)
        elif key=="benefits":
            v = "; ".join(v or [])
        if v or key in ("position","employment","amount","start","location","mode","notice"):
            out.append((label,v or "Not stated"))
    return out


def live(db, application):
    return db.execute(select(O).where(O.c.application==application,O.c.status.in_(LIVE))).first() if teams.ready(db) else None


def any_for_job(db, job):
    return db.scalar(select(O.c.id).join(m.Application.__table__,m.Application.id==O.c.application).where(m.Application.job_id==job).limit(1)) is not None


def event(db, offer, number, actor, action, note="", shared=False, key=None):
    return db.execute(insert(E).values(offer=offer,number=number,actor=actor,action=action,note=note,shared=shared,key=key).returning(E.c.id)).scalar()


def held(db, oid, *where):
    row = db.execute(select(O).where(O.c.id==oid,*where).with_for_update()).first()
    if not row:
        raise HTTPException(404,"Offer not found")
    return row


def state(row, *allowed):
    if row.status not in allowed:
        raise HTTPException(409,f"This is not possible while the offer is {dict(pending='waiting for approval').get(row.status,row.status)}.")


def version(db, oid, number):
    return db.execute(select(V).where(V.c.offer==oid,V.c.number==number)).first()


def add_version(db, c, oid, number, terms, reason):
    db.execute(insert(V).values(offer=oid,number=number,terms=terms,digest=sha256(json.dumps(terms,sort_keys=True).encode()).hexdigest(),reason=reason,created_by=c.user.id))


def create(db, c, application, terms):
    app = db.get(m.Application,application,with_for_update=True)
    if not app or app.job.company_id!=c.company.id:
        raise HTTPException(404,"Application not found")
    inst = db.execute(select(W["instances"]).where(W["instances"].c.application==app.id)).first()
    if app.status!=m.ApplicationStatusEnum.accepted or inst and inst.state!="selected":
        raise HTTPException(409,"Select the candidate in the final decision before preparing an offer.")
    try:
        with db.begin_nested():
            oid = db.execute(insert(O).values(application=app.id,company=c.company.id,created_by=c.user.id).returning(O.c.id)).scalar()
    except IntegrityError:
        raise HTTPException(409,"This application already has an offer.") from None
    add_version(db,c,oid,1,terms,"First version")
    event(db,oid,1,c.user.id,"created")
    teams.log(db,c,"created","offer",oid,application=app.id)
    return oid


def step(db, row, **values):
    db.execute(update(O).where(O.c.id==row.id).values(revision=O.c.revision+1,updated=now(),**values))


def edit(db, c, oid, terms, reason, revision):
    """Change a draft. After it was sent for approval or issued, this starts the next version."""
    row = held(db,oid,O.c.company==c.company.id)
    state(row,"draft","approved","issued")
    if revision!=row.revision:
        raise HTTPException(409,"This offer changed in another window. Reload it first.")
    now_ = version(db,oid,row.current)
    if now_.terms==terms:
        raise HTTPException(409,"Nothing changed.")
    seen = db.scalar(select(func.count()).select_from(E).where(E.c.offer==oid,E.c.number==row.current,E.c.action.in_(("submitted","approved","issued"))))
    if seen:
        add_version(db,c,oid,row.current+1,terms,reason or "Revised")
        step(db,row,status="draft",current=row.current+1)
    else:
        db.execute(update(V).where(V.c.id==now_.id).values(terms=terms,digest=sha256(json.dumps(terms,sort_keys=True).encode()).hexdigest(),reason=reason or now_.reason))
        step(db,row)
    event(db,oid,row.current+1 if seen else row.current,c.user.id,"revised" if seen else "edited",reason)
    teams.log(db,c,"edited","offer",oid)


def submit(db, c, oid):
    row = held(db,oid,O.c.company==c.company.id)
    state(row,"draft")
    step(db,row,status="pending")
    eid = event(db,oid,row.current,c.user.id,"submitted")
    app = db.get(m.Application,row.application)
    events.notify(db,f"offer:{eid}",[u for u in teams.people(db,c.company.id,"approve") if u!=c.user.id],"Offer waiting for approval",f"An offer for {app.job.title} needs your approval.",f"/company/offers?id={oid}",company=c.company.id)


def decide(db, c, oid, approve, note):
    """A second person approves. Only the owner may approve an offer they wrote, for companies of one."""
    c.need("approve")
    row = held(db,oid,O.c.company==c.company.id)
    state(row,"pending")
    v = version(db,oid,row.current)
    if approve and v.created_by==c.user.id and c.role!="owner":
        raise HTTPException(403,"Somebody else has to approve an offer that you wrote.")
    if not approve and not note.strip():
        raise HTTPException(422,"Say what should change.")
    if approve:
        db.execute(update(V).where(V.c.id==v.id).values(approved_by=c.user.id,approved=now()))
    step(db,row,status="approved" if approve else "draft")
    eid = event(db,oid,row.current,c.user.id,"approved" if approve else "returned",note)
    teams.log(db,c,"approved" if approve else "returned","offer",oid,version=row.current)
    events.notify(db,f"offer:{eid}",[v.created_by],"Offer "+("approved" if approve else "returned"),"Your offer was approved. You can issue it now." if approve else f"Your offer was returned: {note[:300]}",f"/company/offers?id={oid}",company=c.company.id)


def issue(db, c, oid, days):
    row = held(db,oid,O.c.company==c.company.id)
    state(row,"approved")
    app = db.get(m.Application,row.application,with_for_update=True)
    if app.status!=m.ApplicationStatusEnum.accepted or not app.user.is_active or app.user.deleted_at:
        raise HTTPException(409,"This application is no longer open for an offer.")
    ends = now()+timedelta(days=days)
    db.execute(update(V).where(V.c.offer==oid,V.c.number==row.current).values(issued=now()))
    step(db,row,status="issued",issued=row.current,expires=ends)
    eid = event(db,oid,row.current,c.user.id,"issued",shared=True)
    teams.log(db,c,"issued","offer",oid,version=row.current)
    events.notify(db,f"offer:{eid}",[app.user_id],"You received an offer",f"{c.company.name} sent you an offer for {app.job.title}. You can answer until {ends:%d %b %Y}.",f"/dashboard/offers?id={oid}",type="application",company=c.company.id,correlation=f"application:{app.id}")


def withdraw(db, c, oid, reason):
    row = held(db,oid,O.c.company==c.company.id)
    state(row,"draft","pending","approved","issued")
    if not reason.strip():
        raise HTTPException(422,"Give a reason. It stays in the internal history.")
    step(db,row,status="withdrawn")
    eid = event(db,oid,row.current,c.user.id,"withdrawn",reason)
    teams.log(db,c,"withdrawn","offer",oid)
    if row.issued:
        app = db.get(m.Application,row.application)
        events.notify(db,f"offer:{eid}",[app.user_id],"Offer withdrawn",f"{c.company.name} withdrew the offer for {app.job.title}.",f"/dashboard/offers?id={oid}",type="application",company=c.company.id)


def reply(db, c, oid, note):
    """An answer that the candidate can read."""
    row = held(db,oid,O.c.company==c.company.id,O.c.issued.is_not(None))
    eid = event(db,oid,row.issued,c.user.id,"message",note,True)
    app = db.get(m.Application,row.application)
    events.notify(db,f"offer:{eid}",[app.user_id],"Message about your offer",f"{c.company.name} answered about the offer for {app.job.title}.",f"/dashboard/offers?id={oid}",type="application",company=c.company.id)


# The candidate's side -----------------------------------------------------------

def theirs(db, user, oid):
    row = db.execute(select(O).join(m.Application.__table__,m.Application.id==O.c.application).where(O.c.id==oid,m.Application.user_id==user.id,O.c.issued.is_not(None)).with_for_update(of=O)).first()
    if not row:
        raise HTTPException(404,"Offer not found")
    return row


def answer(db, user, oid, action, number, note, key):
    row = theirs(db,user,oid)
    if key and db.scalar(select(E.c.id).where(E.c.offer==oid,E.c.key==key)):
        return
    if row.status==dict(accept="accepted",decline="declined").get(action):
        return
    if row.status!="issued":
        raise HTTPException(409,"The company is preparing a revised offer." if row.status in ("draft","pending","approved") else f"This offer is {row.status}.")
    if row.expires<=now():
        raise HTTPException(409,"This offer has expired.")
    if number!=row.issued:
        raise HTTPException(409,"The company sent a newer version. Read it first.")
    if action in ("negotiate","ask") and not note.strip():
        raise HTTPException(422,"Write what you would like to change or know.")
    eid = event(db,oid,number,user.id,dict(accept="accepted",decline="declined",negotiate="change requested",ask="question")[action],note,True,key)
    app = db.get(m.Application,row.application,with_for_update=True)
    if action in ("accept","decline"):
        step(db,row,status="accepted" if action=="accept" else "declined")
        if action=="accept":
            start(db,row,app,user)
    teams.audit(db,row.company,user.id,action,"offer",oid)
    events.notify(db,f"offer:{eid}",set(teams.people(db,row.company,"offers")),"Offer "+dict(accept="accepted",decline="declined",negotiate="changes requested",ask="question")[action],f"The candidate for {app.job.title} answered the offer.",f"/company/offers?id={oid}",type="application",company=row.company,correlation=f"application:{app.id}")


def candidate_left(db, app):
    """The candidate withdrew the application."""
    for row in db.execute(select(O).where(O.c.application==app.id,O.c.status.in_(LIVE)).with_for_update()).all():
        step(db,row,status="withdrawn")
        event(db,row.id,row.current,app.user_id,"withdrawn","The candidate withdrew the application.",True)
    db.execute(update(G).where(G.c.application==app.id,G.c.status!="joined").values(status="withdrawn",updated=now()))


def expire(db):
    rows = db.execute(select(O).where(O.c.status=="issued",O.c.expires<=now()).limit(50).with_for_update(skip_locked=True)).all()
    for row in rows:
        step(db,row,status="expired")
        eid = event(db,row.id,row.current,None,"expired",shared=True)
        app = db.get(m.Application,row.application)
        events.notify(db,f"offer:{eid}",[app.user_id,*teams.people(db,row.company,"offers")],"Offer expired",f"The offer for {app.job.title} was not answered in time.",None,type="application",company=row.company)
    return len(rows)


def difference(a, b):
    x, y = dict(readable(a)),dict(readable(b))
    return [dict(label=k,before=x.get(k,"Not stated"),after=y.get(k,"Not stated")) for k in dict.fromkeys([*x,*y]) if x.get(k)!=y.get(k)]


def view(db, row, side):
    """A candidate sees issued versions and shared messages only."""
    app = db.get(m.Application,row.application)
    versions = db.execute(select(V).where(V.c.offer==row.id,*([V.c.issued.is_not(None)] if side=="candidate" else [])).order_by(V.c.number)).all()
    log = db.execute(select(E).where(E.c.offer==row.id,*([E.c.shared] if side=="candidate" else [])).order_by(E.c.id)).all()
    who = teams.names(db,[*(x.actor for x in log),*(v.created_by for v in versions),*(v.approved_by for v in versions)])
    status = row.status if side=="company" or row.status not in ("draft","pending","approved") else "revising"
    out = dict(id=row.id,application=app.id,status="expired" if status=="issued" and row.expires<=now() else status,current=row.issued if side=="candidate" else row.current,expires=row.expires,revision=row.revision,job=dict(id=app.job_id,title=app.job.title),company=app.job.company.name,notice=NOTICE,
        versions=[dict(number=v.number,terms=readable(v.terms),raw=v.terms if side=="company" else None,reason=v.reason if side=="company" else None,created=v.created,issued=v.issued,by=who.get(v.created_by) if side=="company" else None,approved_by=who.get(v.approved_by) if side=="company" else None,
            changes=difference(versions[n-1].terms,v.terms) if n else []) for n,v in enumerate(versions)],
        history=[dict(action=x.action,note=x.note,at=x.created,version=x.number,by="You" if side=="candidate" and x.actor==app.user_id else "The company" if side=="candidate" and x.actor else who.get(x.actor,"RecruitO")) for x in log])
    if side=="company":
        out["candidate"] = dict(id=app.user_id,name=app.user.name)
    return out


def listing(db, company=None, user=None):
    q = select(O).order_by(O.c.updated.desc()).limit(200)
    q = q.where(O.c.company==company) if company else q.join(m.Application.__table__,m.Application.id==O.c.application).where(m.Application.user_id==user,O.c.issued.is_not(None))
    return [view(db,r,"company" if company else "candidate") for r in db.execute(q)]


def document(db, row, number, kind, side):
    """The PDF or DOCX of one version, with exactly the terms on the page."""
    v = version(db,row.id,number)
    if not v or side=="candidate" and not v.issued:
        raise HTTPException(404,"This version was not found")
    app = db.get(m.Application,row.application)
    lines = readable(v.terms)
    head = f"Offer for {app.job.title}"
    draft = "" if v.issued else "DRAFT. This version has not been issued."
    intro = [f"{app.job.company.name} to {app.user.name}",f"Version {number}"+(f", issued {v.issued.astimezone(timezone.utc):%d %B %Y}" if v.issued else "")]+([f"Open for an answer until {row.expires.astimezone(timezone.utc):%d %B %Y}"] if v.issued and number==row.issued and row.expires else [])
    out = io.BytesIO()
    if kind=="docx":
        from docx import Document
        doc = Document()
        doc.core_properties.author = app.job.company.name
        doc.core_properties.title = head
        doc.add_heading(head,1)
        for t in filter(None,[draft,*intro]):
            doc.add_paragraph(t)
        table = doc.add_table(rows=0,cols=2,style="Table Grid")
        for a,b in lines:
            cells = table.add_row().cells
            cells[0].text, cells[1].text = a,b
        doc.add_paragraph()
        doc.add_paragraph(NOTICE)
        doc.save(out)
        return out.getvalue()
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from app.services.resume_export import Unsupported, fonts
    try:
        regular,bold = fonts(" ".join([head,draft,*intro,NOTICE,*(x for p in lines for x in p)]),"Helvetica")
    except Unsupported as exc:
        raise HTTPException(422,str(exc).replace("change the text","ask for a change")) from None
    body = ParagraphStyle("body",fontName=regular,fontSize=10,leading=14)
    strong, title = ParagraphStyle("strong",parent=body,fontName=bold),ParagraphStyle("title",parent=body,fontName=bold,fontSize=16,leading=22,spaceAfter=8)
    text = lambda t,st=body: Paragraph(escape(t).replace("\n","<br/>"),st)
    grid = Table([[text(a,strong),text(b)] for a,b in lines],colWidths=[130,365],style=TableStyle([("GRID",(0,0),(-1,-1),.5,colors.HexColor("#CBD5E1")),("VALIGN",(0,0),(-1,-1),"TOP"),("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),6)]))
    SimpleDocTemplate(out,pagesize=A4,leftMargin=50,rightMargin=50,topMargin=50,bottomMargin=50,title=head,author=app.job.company.name,lang="en").build([text(head,title),*([text(draft,strong)] if draft else []),*map(text,intro),Spacer(1,12),grid,Spacer(1,14),text(NOTICE)])
    return out.getvalue()


# Joining ------------------------------------------------------------------------

FIRST = [("Confirm your joining date","","candidate"),("Bring an original identity document on the first day","Do not send or upload it here.","candidate"),("Prepare equipment and accounts","","company")]


def start(db, offer, app, user):
    terms = version(db,offer.id,offer.issued).terms
    first = date.fromisoformat(terms["start"]) if terms.get("start") else None
    db.execute(insert(G).values(application=app.id,offer=offer.id,day=first))
    db.execute(insert(L),[dict(application=app.id,title=t,note=n,side=s) for t,n,s in FIRST])
    trace(db,app.id,user.id,"offer accepted",day=terms.get("start"))
    workflow.forward(db,app,"joining",user.id)


def trace(db, application, actor, action, **details):
    return db.scalar(insert(H).values(application=application,actor=actor,action=action,details=details).returning(H.c.id))


def tell(db, application, key, to, text):
    """An in-app notification for one side of a joining record."""
    app, candidate = db.get(m.Application,application),to=="candidate"
    events.notify(db,f"joining:{application}:{key}",[app.user_id] if candidate else teams.people(db,app.job.company_id,"offers"),"Joining update",f"{app.job.title}: {text}","/dashboard/offers?view=joining" if candidate else "/company/offers?view=joining",type="application",company=app.job.company_id)
    return app


def record(db, aid, company=None, user=None):
    q = select(G).join(m.Application.__table__,m.Application.id==G.c.application).join(m.Job.__table__,m.Job.id==m.Application.job_id).where(G.c.application==aid)
    row = db.execute(q.where(m.Job.company_id==company if company else m.Application.user_id==user).with_for_update(of=G)).first()
    if not row:
        raise HTTPException(404,"Joining record not found")
    return row


def change(db, row, actor, action, to, text, **values):
    if row.status in ("joined","withdrawn"):
        raise HTTPException(409,"This joining record is closed.")
    db.execute(update(G).where(G.c.application==row.application).values(revision=G.c.revision+1,updated=now(),**values))
    trace(db,row.application,actor,action,**{k:str(v) for k,v in values.items() if v is not None})
    return tell(db,row.application,f"{row.revision}:{action}",to,text)


def confirm(db, user, aid, wish=None, note=""):
    """The candidate confirms the date, or asks for another one."""
    row = record(db,aid,user=user.id)
    if wish is None:
        if not row.day:
            raise HTTPException(409,"The company has not set a joining date yet.")
        change(db,row,user.id,"date confirmed","company","the candidate confirmed the joining date.",status="confirmed",proposed=None)
    else:
        if wish<=date.today():
            raise HTTPException(422,"Choose a future date.")
        change(db,row,user.id,"date change requested","company",f"the candidate asked to join on {wish:%d %b %Y}.",status="change_requested",proposed=wish,note=note)


def plan(db, c, aid, first):
    row = record(db,aid,company=c.company.id)
    change(db,row,c.user.id,"date set","candidate",f"the joining date is {first:%d %b %Y}. Please confirm it.",status="planned",day=first,proposed=None)


def joined(db, c, aid, came):
    row = record(db,aid,company=c.company.id)
    if came and (not row.day or row.day>date.today()):
        raise HTTPException(409,"The joining date is not reached yet.")
    app = change(db,row,c.user.id,"joined" if came else "did not join","candidate","you are marked as joined. Welcome!" if came else "the joining was closed.",status="joined" if came else "withdrawn")
    workflow.follow(db,app,c.user.id,"complete" if came else "reject")


def item(db, row, iid):
    x = db.execute(select(L).where(L.c.id==iid,L.c.application==row.application).with_for_update()).first()
    if not x:
        raise HTTPException(404,"Checklist item not found")
    if row.status in ("joined","withdrawn"):
        raise HTTPException(409,"This joining record is closed.")
    return x


def add_item(db, c, aid, data):
    row = record(db,aid,company=c.company.id)
    if row.status in ("joined","withdrawn"):
        raise HTTPException(409,"This joining record is closed.")
    if db.scalar(select(func.count()).select_from(L).where(L.c.application==aid))>=40:
        raise HTTPException(409,"The checklist is full.")
    db.execute(insert(L).values(application=aid,**data))
    log = trace(db,aid,c.user.id,"item added",title=data["title"])
    if data["side"]=="candidate":
        tell(db,aid,f"item:{log}","candidate",f"a new checklist item for you, “{data['title']}”.")


def tick(db, aid, iid, status, reply_="", user=None, c=None):
    row = record(db,aid,company=c.company.id) if c else record(db,aid,user=user.id)
    x = item(db,row,iid)
    allowed = {("candidate",False):("open","done"),("candidate",True):("accepted","returned"),("company",True):("open","done")}.get((x.side,c is not None),())
    if status not in allowed or c and x.side=="candidate" and x.status not in ("done","accepted","returned"):
        raise HTTPException(409,"This item cannot be changed that way.")
    db.execute(update(L).where(L.c.id==iid).values(status=status,reply=reply_ or x.reply,updated=now()))
    log = trace(db,aid,(c or None) and c.user.id or user.id,"item "+status,title=x.title)
    if status==x.status:
        return      # Saving the same state again is not news.
    if status=="returned":
        tell(db,aid,f"item:{log}","candidate",f"“{x.title}” was returned to you."+(f" Note: {reply_}" if reply_ else ""))
    elif status=="done" and x.side=="candidate":
        tell(db,aid,f"item:{log}","company",f"the candidate finished “{x.title}”.")


def joining(db, company=None, user=None):
    q = select(G).join(m.Application.__table__,m.Application.id==G.c.application).join(m.Job.__table__,m.Job.id==m.Application.job_id).where(m.Job.company_id==company if company else m.Application.user_id==user).order_by(G.c.updated.desc()).limit(200)
    rows = db.execute(q).all()
    ids = [r.application for r in rows] or [0]
    apps = {a.id:a for a in db.query(m.Application).filter(m.Application.id.in_(ids))}
    parts, log = {},{}
    for x in db.execute(select(L).where(L.c.application.in_(ids)).order_by(L.c.id)):
        parts.setdefault(x.application,[]).append(dict(id=x.id,title=x.title,note=x.note,side=x.side,required=x.required,status=x.status,reply=x.reply))
    for x in db.execute(select(H).where(H.c.application.in_(ids)).order_by(H.c.id)):
        log.setdefault(x.application,[]).append(dict(action=x.action,at=x.created,mine=x.actor==user) if user else dict(action=x.action,at=x.created,details=x.details))
    return [dict(application=r.application,status=r.status,day=r.day,proposed=r.proposed,note=r.note,job=apps[r.application].job.title,company=apps[r.application].job.company.name,candidate=apps[r.application].user.name,items=parts.get(r.application,[]),history=log.get(r.application,[])) for r in rows]

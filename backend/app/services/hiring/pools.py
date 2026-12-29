"""Talent pools and saved searches. They keep references to people, never copies of their profiles.

When a candidate stops sharing, their entry is counted but no longer named, and it returns if they share again.
"""
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.exc import IntegrityError

from app import models as m
from app.models import talent_tables as T, team_tables
from app.services.hiring import events, talent, talent_search as search, teams
from app.services.roadmap import now

O, E, Q, H, A = T["pools"], T["entries"], T["searches"], T["hits"], team_tables["audit"]
EVERY = timedelta(hours=1)


def own_job(db, c, jid):
    job = db.get(m.Job,jid) if jid else None
    if jid and (not job or job.company_id!=c.company.id):
        raise HTTPException(404,"Job not found")
    return job


def pool(db, c, pid, write=False):
    q = select(O).where(O.c.id==pid,O.c.company==c.company.id)
    row = db.execute(q.with_for_update() if write else q).first()
    if not row:
        raise HTTPException(404,"Talent pool not found")
    return row


def saved(db, c):
    """The pool behind the Save button."""
    db.execute(upsert(O).values(company=c.company.id,name="Saved candidates",saved=True,created_by=c.user.id).on_conflict_do_nothing())
    return db.scalar(select(O.c.id).where(O.c.company==c.company.id,O.c.saved))


def listing(db, c):
    rows = db.execute(select(O,func.count(E.c.user_id).label("people")).outerjoin(E,E.c.pool==O.c.id).where(O.c.company==c.company.id).group_by(O.c.id).order_by(O.c.saved.desc(),O.c.name)).all()
    jobs = dict(db.execute(select(m.Job.id,m.Job.title).where(m.Job.company_id==c.company.id)).all())
    who = teams.names(db,[r.created_by for r in rows])
    return [dict(id=r.id,name=r.name,note=r.note,saved=r.saved,job=dict(id=r.job,title=jobs[r.job]) if r.job in jobs else None,people=r.people,by=who.get(r.created_by),created=r.created) for r in rows]


def write(db, c, name, note, job, pid=None):
    own_job(db,c,job)
    values = dict(name=name,note=note,job=job)
    try:
        with db.begin_nested():
            if pid:
                row = pool(db,c,pid,True)
                if row.saved:
                    values.pop("name")
                db.execute(update(O).where(O.c.id==pid).values(**values))
            else:
                if db.scalar(select(func.count()).select_from(O).where(O.c.company==c.company.id))>=100:
                    raise HTTPException(409,"Your company has 100 talent pools. Delete one first.")
                pid = db.execute(insert(O).values(company=c.company.id,created_by=c.user.id,**values).returning(O.c.id)).scalar()
    except IntegrityError:
        raise HTTPException(409,"A talent pool with this name exists.") from None
    teams.log(db,c,"saved","pool",pid,name=name)
    return pid


def remove(db, c, pid):
    if pool(db,c,pid,True).saved:
        raise HTTPException(409,"The saved candidates list cannot be deleted.")
    db.execute(delete(O).where(O.c.id==pid))
    teams.log(db,c,"deleted","pool",pid)


def put(db, c, pid, uid, note=None, tags=None):
    """Add a candidate, or change the note and tags. Adding twice changes nothing."""
    pool(db,c,pid)
    talent.one(db,c.company.id,uid)
    values = {k:v for k,v in dict(note=note,tags=tags).items() if v is not None}
    added = db.execute(upsert(E).values(pool=pid,user_id=uid,added_by=c.user.id,**values).on_conflict_do_nothing().returning(E.c.user_id)).scalar() is not None
    if not added and values:
        db.execute(update(E).where(E.c.pool==pid,E.c.user_id==uid).values(**values))
    if added or values:
        teams.log(db,c,"candidate added" if added else "note changed","pool",pid,candidate=uid)
    return added


def take(db, c, pid, uid):
    pool(db,c,pid)
    if not db.execute(delete(E).where(E.c.pool==pid,E.c.user_id==uid)).rowcount:
        raise HTTPException(404,"This candidate is not in the pool.")
    teams.log(db,c,"candidate removed","pool",pid,candidate=uid)


def detail(db, c, pid, tag=None, text="", page=1, size=20):
    row = pool(db,c,pid)
    entries = db.execute(select(E).where(E.c.pool==pid).order_by(E.c.created.desc(),E.c.user_id)).all()
    known = talent.load(db,c.company.id,[e.user_id for e in entries])
    who = teams.names(db,[e.added_by for e in entries])
    people = [dict(talent.card(known[e.user_id]),note=e.note,tags=e.tags,added=e.created,by=who.get(e.added_by)) for e in entries if e.user_id in known]
    tags = sorted({t for p in people for t in p["tags"]})
    words = text.lower().split()
    people = [p for p in people if (not tag or tag in p["tags"]) and all(w in " ".join([p["name"],p["headline"],p["note"],*p["roles"],*p["technologies"],*p["shared"]["skills"]]).lower() for w in words)]
    log = db.execute(select(A).where(A.c.company==c.company.id,A.c.kind=="pool",A.c.target==pid).order_by(A.c.id.desc()).limit(30)).all()
    by = teams.names(db,[r.actor for r in log])
    return dict(next(p for p in listing(db,c) if p["id"]==pid),tags=tags,total=len(people),page=page,size=size,candidates=people[(page-1)*size:page*size],unavailable=len(entries)-len(known),
        history=[dict(action=r.action,by=by.get(r.actor),at=r.created) for r in log])


# Saved searches ---------------------------------------------------------------

def searches(db, c):
    rows = db.execute(select(Q,func.count(H.c.user_id).label("found")).outerjoin(H,H.c.search==Q.c.id).where(Q.c.company==c.company.id).group_by(Q.c.id).order_by(Q.c.id.desc())).all()
    who = teams.names(db,[r.created_by for r in rows])
    return [dict(id=r.id,name=r.name,query=r.query,filters=r.filters,reading=search.describe(search.tidy(r.filters)),job=r.job,alert=r.alert,by=who.get(r.created_by),mine=r.created_by==c.user.id,created=r.created) for r in rows]


def keep(db, c, name, query, filters, job, alert):
    own_job(db,c,job)
    if db.scalar(select(func.count()).select_from(Q).where(Q.c.company==c.company.id))>=50:
        raise HTTPException(409,"Your company has 50 saved searches. Delete one first.")
    f = search.tidy(filters)
    try:
        with db.begin_nested():
            sid = db.execute(insert(Q).values(company=c.company.id,created_by=c.user.id,name=name,query=search.unfair(query)[0],filters=f,job=job,alert=alert,due=now()+EVERY).returning(Q.c.id)).scalar()
    except IntegrityError:
        raise HTTPException(409,"A saved search with this name exists.") from None
    # People who match now are known already, so alerts are only about later matches.
    ids = matches(db,c,f)
    if ids:
        db.execute(insert(H),[dict(search=sid,user_id=x) for x in ids])
    teams.log(db,c,"saved","search",sid,name=name)
    return sid


def alert(db, c, sid, on):
    if not db.execute(update(Q).where(Q.c.id==sid,Q.c.company==c.company.id).values(alert=on,due=now()+EVERY)).rowcount:
        raise HTTPException(404,"Saved search not found")


def drop(db, c, sid):
    if not db.execute(delete(Q).where(Q.c.id==sid,Q.c.company==c.company.id)).rowcount:
        raise HTTPException(404,"Saved search not found")
    teams.log(db,c,"deleted","search",sid)


def matches(db, c, f):
    """Good matches only: every required skill is at least named or related."""
    found = search.search(db,c,f,size=100)["candidates"]
    ok = ("demonstrated","related","listed")
    return [x["id"] for x in found if all(r["state"] in ok for r in x["match"]["requirements"] if r["importance"]=="mandatory" and r["kind"]=="skill")]


def check(db):
    """Look for new matches of one saved search. The hits table is why nobody is announced twice."""
    row = db.execute(select(Q).where(Q.c.alert,Q.c.due<=now()).order_by(Q.c.due).limit(1).with_for_update(skip_locked=True)).first()
    if not row:
        return False
    db.execute(update(Q).where(Q.c.id==row.id).values(due=now()+EVERY))
    company = db.get(m.Company,row.company)
    if not teams.running(company) or row.created_by not in teams.people(db,row.company,"discover"):
        return True
    c = teams.Context(db.get(m.User,row.created_by),company,"recruiter")
    fresh = [x for x in matches(db,c,search.tidy(row.filters)) if db.execute(upsert(H).values(search=row.id,user_id=x).on_conflict_do_nothing().returning(H.c.user_id)).scalar()]
    if fresh:
        n = len(fresh)
        events.notify(db,f"search:{row.id}:{max(fresh)}:{now():%Y%m%d%H%M}",[row.created_by],"New candidates for a saved search",f"{n} new candidate{'s'*(n!=1)} match{'es'*(n==1)} “{row.name}”.",f"/company/talent?view=searches&search={row.id}",company=row.company)
    return True


def viewed(db, c, most=24):
    """Profiles this person opened, as far as they are still shared."""
    v = T["views"]
    rows = db.execute(select(v.c.user_id,v.c.viewed).where(v.c.company==c.company.id,v.c.viewer==c.user.id).order_by(v.c.viewed.desc()).limit(most)).all()
    known = talent.load(db,c.company.id,[r.user_id for r in rows])
    return [dict(talent.card(known[r.user_id]),viewed=r.viewed) for r in rows if r.user_id in known]


def holding(db, c, uid):
    return [dict(id=r.id,name=r.name,saved=r.saved) for r in db.execute(select(O.c.id,O.c.name,O.c.saved).join(E,E.c.pool==O.c.id).where(O.c.company==c.company.id,E.c.user_id==uid).order_by(O.c.name))]

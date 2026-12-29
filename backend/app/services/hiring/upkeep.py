"""Work that follows from time passing. Each step is small, commits by itself and can be repeated safely."""
from time import monotonic

from app.database import SessionLocal
from app.services.hiring import invitations, offers, pools, stage_tests, talent, teams

EVERY = 60.
_next = {}


def step():
    """Run the first timed task that is due. True when it changed something, so the worker comes back at once."""
    for name,work,pause in (("offers",offers.expire,EVERY),("invitations",invitations.expire,EVERY),("assessments",stage_tests.missed,EVERY),("shared",talent.refresh_due,EVERY),("embeddings",talent.embed,10.),("searches",pools.check,30.)):
        if monotonic()<_next.get(name,0):
            continue
        _next[name] = monotonic()+pause
        with SessionLocal() as db:
            if not teams.ready(db):
                raise LookupError
            done = work(db)
            db.commit()
        if done:
            _next[name] = 0
            return True
    return False


def close_candidate(db, user):
    """Closing an account ends open steps and removes what the candidate wrote here. Hiring history keeps its dates."""
    from sqlalchemy import select, update
    from app import models as m
    from app.models import offer_tables as T
    from app.services.hiring import workflow
    for app in db.query(m.Application).filter(m.Application.user_id==user.id).with_for_update():
        workflow.follow(db,app,user.id,"withdraw")
    mine = select(m.Application.id).where(m.Application.user_id==user.id)
    db.execute(update(T["events"]).where(T["events"].c.actor==user.id).values(note=""))
    db.execute(update(T["joining"]).where(T["joining"].c.application.in_(mine)).values(note=""))
    db.execute(update(T["items"]).where(T["items"].c.application.in_(mine)).values(reply=None))
    talent.purge(db,user.id)


def close_company(db, company, actor):
    """Nobody keeps access to a closed company, and nothing it sent stays open."""
    from sqlalchemy import select, update
    from app.models import offer_tables as T, talent_tables as D, team_tables as M
    from app.services.roadmap import now
    for row in db.execute(select(M["members"]).where(M["members"].c.company==company,M["members"].c.status=="active").with_for_update()).all():
        teams.end(db,row)
    db.execute(update(M["invites"]).where(M["invites"].c.company==company,M["invites"].c.status=="pending").values(status="revoked",decided=now()))
    db.execute(update(D["invitations"]).where(D["invitations"].c.company==company,D["invitations"].c.status=="pending").values(status="withdrawn",responded=now()))
    db.execute(update(D["invitations"]).where(D["invitations"].c.company==company).values(contact=False))
    db.execute(update(D["searches"]).where(D["searches"].c.company==company).values(alert=False))
    for row in db.execute(select(T["offers"]).where(T["offers"].c.company==company,T["offers"].c.status.in_(("draft","pending","approved","issued"))).with_for_update()).all():
        offers.step(db,row,status="withdrawn")
        offers.event(db,row.id,row.current,actor,"withdrawn","The company account was closed.",row.issued is not None)
    teams.audit(db,company,actor,"closed","company",company)

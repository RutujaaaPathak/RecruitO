"""SM-2 spaced repetition (Wozniak, 1990) at concept level, on the candidate's calendar.

Two documented changes to SM-2: intervals are capped while the knowledge estimate
is low, and successful practice before the due date does not lengthen an interval.
Intervals are a scheduling rule. They are not a measured forgetting curve.
"""
from dataclasses import dataclass, replace
from datetime import timedelta
import math
from zoneinfo import ZoneInfo, available_timezones
from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from app.concept_catalog_v1 import BY_KEY
from app.models import adaptive_tables
from app.services import evidence, roadmap as svc

table, reviews, profiles = (adaptive_tables[k] for k in ("schedules","reviews","profiles"))
LONGEST = 180


@dataclass(frozen=True)
class Card:
    ease: float = 2.5
    interval: int = 1
    streak: int = 0
    successes: int = 0
    lapses: int = 0


def sm2(card, quality):
    """One graded review. Quality runs from 0 (blackout) to 5 (perfect)."""
    if type(quality) is not int or not 0<=quality<=5:
        raise ValueError("Quality must be an integer from 0 to 5")
    if quality<3:
        # Relearn from the first interval. SM-2 keeps the ease on a failure.
        return replace(card,interval=1,streak=0,lapses=card.lapses+1)
    interval = 1 if card.streak==0 else 6 if card.streak==1 else math.ceil(card.interval*card.ease)
    miss = 5-quality
    ease = max(1.3,round(card.ease+.1-miss*(.08+miss*.02),4))
    return replace(card,ease=ease,interval=min(LONGEST,interval),streak=card.streak+1,successes=card.successes+1)


def cap(interval, probability):
    return min(interval,3 if probability<evidence.WEAK else 14 if probability<evidence.STRONG else LONGEST)


def quality(accuracy):
    """Share of correct answers in one sitting, as an SM-2 grade."""
    return 5 if accuracy==1 else 4 if accuracy>=.8 else 3 if accuracy>=.6 else 2 if accuracy>=.4 else 1 if accuracy>0 else 0


def zone(db, uid):
    return db.scalar(select(profiles.c.timezone).where(profiles.c.user_id==uid)) or "UTC"


def set_zone(db, uid, name):
    if name not in available_timezones():
        raise HTTPException(422,"Unknown time zone")
    values = dict(timezone=name,updated=svc.now())
    db.execute(insert(profiles).values(user_id=uid,**values).on_conflict_do_update(index_elements=[profiles.c.user_id],set_=values))
    db.commit()
    return dict(timezone=name)


def local_day(moment, name):
    return moment.astimezone(ZoneInfo(name)).date()


def today(db, uid):
    return local_day(svc.now(),zone(db,uid))


def save(db, uid, concept, old, card, due, day, kind, grade=None, source=None, source_id=None):
    now = svc.now()
    values = dict(ease=card.ease,interval=card.interval,streak=card.streak,successes=card.successes,lapses=card.lapses,due=due)
    if kind!="postponed":
        values["reviewed"] = now
    if old:
        db.execute(update(table).where(table.c.user_id==uid,table.c.concept==concept).values(version=old.version+1,**values))
    else:
        db.execute(insert(table).values(user_id=uid,concept=concept,**values))
    db.execute(insert(reviews).values(user_id=uid,concept=concept,kind=kind,quality=grade,source=source,source_id=source_id,
        day=day,due_before=old.due if old else None,due_after=due,interval_before=old.interval if old else None,
        interval_after=card.interval,ease_before=old.ease if old else None,ease_after=card.ease))


def current(db, uid, concept):
    return db.execute(select(table).where(table.c.user_id==uid,table.c.concept==concept)).first()


def card_of(row):
    return Card(row.ease,row.interval,row.streak,row.successes,row.lapses) if row else Card()


def apply(db, uid, concept, grade, day, kind, source=None, source_id=None):
    old = current(db,uid,concept)
    if old and day<old.due and grade>=3:
        return False    # Extra practice. Lengthening now would reward cramming.
    card = sm2(card_of(old),grade)
    card = replace(card,interval=cap(card.interval,evidence.beliefs(db,uid,[concept])[concept][0]))
    save(db,uid,concept,old,card,day+timedelta(days=card.interval),day,kind,grade,source,source_id)
    return True


def absorb(db, uid, outcomes, source, source_id):
    """Use a finished assessment as a review. The caller commits."""
    evidence.lock(db,uid)
    done = set(db.scalars(select(reviews.c.concept).where(reviews.c.user_id==uid,reviews.c.source==source,
                                                          reviews.c.source_id==source_id)))
    day = today(db,uid)
    for concept,accuracy in sorted(outcomes.items()):
        if concept not in done:
            apply(db,uid,concept,quality(accuracy),day,"assessed",source,source_id)


def enrol(db, uid, concepts):
    """Start reviews for backfilled concepts tomorrow. No grade is invented for them."""
    if not concepts:
        return
    day = today(db,uid)
    db.execute(insert(table).values([dict(user_id=uid,concept=c,ease=2.5,interval=1,streak=0,successes=0,lapses=0,
        due=day+timedelta(days=1)) for c in sorted(concepts)]).on_conflict_do_nothing())


def owned(db, uid, concept, version):
    evidence.lock(db,uid)
    row = current(db,uid,concept)
    if not row:
        raise HTTPException(404,"No revision scheduled for this concept")
    if row.version!=version:
        raise HTTPException(409,"This revision already changed. Refresh the list.")
    return row


def manual(db, uid, concept, grade, version):
    """A self-rated review moves the schedule only. It is never knowledge evidence."""
    row, day = owned(db,uid,concept,version), today(db,uid)
    if day<row.due and grade>=3:
        raise HTTPException(409,f"Not due until {row.due}. Practise any time without changing the schedule.")
    apply(db,uid,concept,grade,day,"manual")
    row = current(db,uid,concept)
    db.commit()
    return dict(due=row.due,interval=row.interval)


def postpone(db, uid, concept, days, version):
    row, day = owned(db,uid,concept,version), today(db,uid)
    due = max(day,row.due)+timedelta(days=days)
    save(db,uid,concept,row,card_of(row),due,day,"postponed")
    db.commit()
    return dict(due=due,interval=row.interval)


def urgency(row):
    """Overdue time relative to the interval, then the weaker estimate first."""
    return -row["overdue"]/row["interval"],row["probability"],row["concept"]


def queue(db, uid, skills=None):
    name, day = zone(db,uid), today(db,uid)
    rows = [r for r in db.execute(select(table).where(table.c.user_id==uid)).mappings()
            if skills is None or BY_KEY[r["concept"]]["skill"] in skills]
    known = evidence.beliefs(db,uid,[r["concept"] for r in rows]) if rows else {}
    out = dict(today=day,timezone=name,overdue=[],due=[],upcoming=[])
    for r in rows:
        info = BY_KEY[r["concept"]]
        item = dict(concept=r["concept"],skill=info["skill"],name=info["name"],purpose=info["purpose"],due=r["due"],
            overdue=max(0,(day-r["due"]).days),interval=r["interval"],streak=r["streak"],successes=r["successes"],
            lapses=r["lapses"],ease=r["ease"],reviewed=r["reviewed"],version=r["version"],
            probability=round(known[r["concept"]][0],4),
            exercise=f"{info['situation']} Explain or build a fix, then check it against this: {info['fix']}.")
        out["overdue" if r["due"]<day else "due" if r["due"]==day else "upcoming"].append(item)
    out["overdue"].sort(key=urgency)
    out["due"].sort(key=urgency)
    out["upcoming"].sort(key=lambda r:(r["due"],r["probability"],r["concept"]))
    out["completed"] = [dict(name=BY_KEY[r.concept]["name"],skill=BY_KEY[r.concept]["skill"],concept=r.concept,kind=r.kind,
            quality=r.quality,day=r.day,next=r.due_after,interval=r.interval_after,at=r.created)
        for r in db.execute(select(reviews).where(reviews.c.user_id==uid).order_by(reviews.c.id.desc()).limit(60))
        if skills is None or BY_KEY[r.concept]["skill"] in skills]
    return out

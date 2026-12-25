"""Match library resources to what one candidate needs, and say why.

Every number and date in a reason is computed here from the candidate's own graded
answers and revision schedule. Nothing in this module calls an AI provider.
"""
import re
from datetime import timedelta
from sqlalchemy import func, select
from app.concept_catalog_v1 import BY_KEY, SKILLS, normalize
from app.models import adaptive_tables, resource_tables
from app.services import evidence, revision, roadmap as svc

RECENT = timedelta(days=30)
LEVELS = ("Beginner","Intermediate","Experienced")
KINDS = dict(videos=("Video","Playlist"),documentation=("Documentation","Article"),
             tutorials=("Tutorial","Course"),exercises=("Exercise",))
MATTERS = .2        # Below this, a concept needs too little work to steer the ranking.


def group(kind):
    return next((g for g,kinds in KINDS.items() if kind in kinds),"documentation")


def named(skill, text):
    """Concepts of a skill that the session's own wording mentions."""
    text = normalize(text)
    return {r["key"] for r in SKILLS.get(skill,[]) for term in (r["name"],*r["aliases"])
            if len(term)>3 and re.search(r"(?<!\w)"+re.escape(normalize(term))+r"(?!\w)",text)}


def tags(db, keys):
    t, found = resource_tables["tags"], {}
    for r in db.execute(select(t).where(t.c.resource.in_(keys)).order_by(t.c.concept)):
        found.setdefault(r.resource,[]).append(r.concept)
    return found


class Learner:
    """One candidate's evidence for one topic, reduced to how much each concept needs work."""

    def __init__(self, db, uid, skill, opened=None, missed=(), text=""):
        items = evidence.summaries(db,uid,{skill})
        plan = revision.queue(db,uid,{skill})
        due = {r["concept"]:r for r in plan["overdue"]+plan["due"]}
        t = adaptive_tables["evidence"]
        wrong = {r.concept:(r.n,revision.local_day(r.last,plan["timezone"])) for r in db.execute(
            select(t.c.concept,func.count().label("n"),func.max(t.c.observed).label("last"))
            .where(t.c.user_id==uid,t.c.correct.is_(False),t.c.observed>=svc.now()-RECENT,
                   t.c.concept.in_(list(items))).group_by(t.c.concept))} if items else {}
        self.setup(skill,items,due,wrong,opened,missed,named(skill,text))

    def setup(self, skill, items, due, wrong, opened, missed, session):
        self.skill, self.items, self.due, self.wrong = skill, items, due, wrong
        self.opened, self.missed, self.session = opened, set(missed), session
        self.asked = self.missed | ({opened} if opened else set())
        before = {c for a in self.asked for c in BY_KEY[a]["requires"]}
        self.need = {}
        for c,item in self.items.items():
            need = 0
            if item["answers"] and item["status"]!="Strong":
                need = (1-item["probability"])*min(1,item["answers"]/evidence.ENOUGH)
            need += .15*(c in self.wrong) + .15*(c in self.due) + .25*(c in self.session)
            if c in before and item["status"]=="Weak":
                need += .3
            self.need[c] = round(need+2*(c in self.asked),4)       # An explicit request outranks any history.
        order = sorted(self.need,key=lambda c:(-self.need[c],BY_KEY[c]["position"]))
        self.focus = order[0] if order and self.need[order[0]]>=MATTERS else None

    def level(self, goal):
        """Step down when the focus concept is weak and up when it is strong."""
        status = self.items[self.focus]["status"] if self.focus else None
        step = {"Weak":-1,"Strong":1}.get(status,0)
        return LEVELS[min(2,max(0,LEVELS.index(goal)+step))] if goal in LEVELS else goal

    def best(self, concepts):
        """The concept a resource helps with most, or None if none of them needs work."""
        known = [c for c in concepts if self.need.get(c,0)>=MATTERS]
        return max(known,key=lambda c:(self.need[c],c)) if known else None

    def adjust(self, r, progress):
        """Add the evidence part of the score to the preference score."""
        r["focus"] = c = self.best(r["concepts"])
        if not self.focus:
            extra = 0 if r["concepts"] else .25     # Nothing to target yet, so start broad.
        elif c:
            extra = .6*self.need[c]/max(self.need[self.focus],.5)
        elif r["source"]=="RecruitO":
            r["focus"], extra = self.focus, .3      # Local exercises are worded for the focus concept.
        else:
            extra = 0
        extra -= .7*bool(progress.get("completed")) + .4*((progress.get("rating") or 5)<=2)
        r["score"] = round(r["score"]+extra,6)

    def facts(self, r, settings, minutes, progress):
        c, skill = r["focus"], self.skill
        lines = []
        if c:
            info, item = BY_KEY[c], self.items[c]
            name = info["name"]
            lead = "Uses" if r["source"]=="RecruitO" else "Covers"
            if c==self.opened:
                why = "the concept you opened"
            elif c in self.missed:
                why = "which you missed in the quiz you reviewed"
            elif c in self.session:
                why = "which this session's objective mentions"
            elif item["status"]=="Weak":
                why = f"a weak {skill} concept in your practice"
            elif c in self.due:
                why = "which is due for revision"
            else:
                why = f"a {skill} concept your practice shows needs work"
            lines.append(f"{lead} {name}, {why}.")
            if item["answers"]:
                early = "" if item["answers"]>=evidence.ENOUGH else ", an early estimate from few answers"
                lines.append(f"You answered {item['correct']} of {item['answers']} graded questions on it correctly. "
                             f"Estimated knowledge is {round(100*item['probability'])}%{early}.")
            else:
                lines.append("You have no graded answers on it yet, so this is not based on past results.")
            if c in self.wrong:
                n,last = self.wrong[c]
                lines.append(f"{n} incorrect answer{'s' if n>1 else ''} in the last 30 days, most recently on {day(last)}.")
            if c in self.due:
                date, late = self.due[c]["due"], self.due[c]["overdue"]
                lines.append(f"Its revision was due on {day(date)}." if late else "Its revision is due today.")
            after = [BY_KEY[a]["name"] for a in sorted(self.asked) if c in BY_KEY[a]["requires"]]
            if after:
                lines.append(f"It comes before {', '.join(after)}.")
        elif r["concepts"]:
            lines.append(f"Covers {', '.join(BY_KEY[x]['name'] for x in r['concepts'])} within {skill}.")
        elif r["source"]=="RecruitO":
            lines.append(f"An exercise you can apply to any part of {skill}.")
        else:
            lines.append(f"Covers {skill} as a whole rather than one concept.")
        if not c and not any(i["answers"] for i in self.items.values()):
            lines.append(f"You have no graded {skill} answers yet, so this uses your goal and preferences only.")
        fits = []
        wanted = self.level(settings["level"])
        if r["level"]==wanted:
            fits.append(f"{wanted} level suits your goal level" if wanted==settings["level"] else
                        f"{wanted} level suits your current estimate")
        style = dict(videos="Video",exercises="Hands-on").get(group(r["kind"]),"Reading")
        if settings["format"]==style:
            fits.append(f"{style.lower()} is your preferred format")
        if fits:
            text = " and ".join(fits)
            lines.append(text[0].upper()+text[1:]+".")
        if r["language"].lower()!=settings["language"].strip().lower():
            lines.append("Its language is not listed." if r["language"]=="Unknown" else
                         f"It is in {r['language']}, not your preferred language.")
        if r["seconds"] and r["seconds"]>minutes*60:
            lines.append(f"The full video is longer than this {minutes} minute session, so watch it in parts.")
        if progress.get("completed"):
            lines.append("You marked this completed, so unfinished options are listed first.")
        return lines


def day(value):
    return f"{value.day} {value:%b %Y}"


def arrange(rows, mixed, spread):
    """Best first, with a small penalty for repeating the format or concept just listed."""
    pool, result = sorted(rows,key=lambda r:(-r["score"],r["key"])), []
    while pool:
        near = result[-2:]
        value = lambda r: (r["score"] - .1*mixed*sum(group(n["kind"])==group(r["kind"]) for n in near)
                           - .08*spread*sum(bool(r["focus"]) and n["focus"]==r["focus"] for n in near))
        pick = max(pool,key=value)      # The first maximum wins, so ties stay in key order.
        pool.remove(pick)
        result.append(pick)
    return result

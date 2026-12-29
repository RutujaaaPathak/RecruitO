"""Evidence-backed answers to learning questions.

Every fact is computed here from the candidate's records. Gemini may rephrase the
facts when the goal has AI enabled. It never sees the typed question, and its text
is discarded if it contains a number that is not among the facts.
"""
from datetime import date, timedelta
import json
import re
from textwrap import shorten
from sqlalchemy import select
from app.concept_catalog_v1 import BY_KEY, SKILLS, normalize
from app.services import daily, evidence, learning, learning_analytics, replan, resource_match, revision, roadmap as svc
from app.services.ai.provider import build_company_provider

INTENTS = (
    ("deadline",r"deadline|on time|finish (my|the) (roadmap|plan)|complete (my|the) (roadmap|plan)|before my (target|deadline)"),
    ("today",r"\btoday\b|study (now|next|plan)|what should i (study|learn|do next)"),
    ("revise",r"\brevis|\breview\b.*(topic|concept|before)|before my interview"),
    ("improving",r"improv|progress(ing)?\b|getting better"),
    ("struggling",r"struggl|weak|why am i|mistake|failing|stuck|difficult"),
)
# Career chat reuses the coach only for questions that clearly concern learning data.
LEARNING = re.compile(r"why am i struggling|what should i (study|revise|learn)|which (topics|concepts) should i (revise|study)"
                      r"|am i improving|(complete|finish) (my|the) roadmap|roadmap before|weak concepts?|due revisions?|study today",re.I)


# SQL keywords that are also everyday words only count when typed in capitals.
PLAIN = {"with","having","where","in","on","as","all","case","select","group","order","union","index"}


def classify(question):
    return next((name for name,pattern in INTENTS if re.search(pattern,question,re.I)),"overview")


def subject(question, skills):
    """Find the concept or skill named in the question, preferring the longest match."""
    text, found = normalize(question), []
    def mentioned(term):
        term = normalize(term)
        if term in PLAIN:
            return re.search(r"\b"+term.upper()+r"\b",question)
        return len(term)>1 and re.search(r"(?<!\w)"+re.escape(term)+r"s?(?!\w)",text)
    for name in SKILLS:
        if mentioned(name):
            found.append((len(name)+(100 if name in skills else 0),name,None))
    for key,row in BY_KEY.items():
        for term in (row["name"],*row["aliases"]):
            if row["skill"] in skills and mentioned(term):
                found.append((len(term)+100,row["skill"],key))
    if not found:
        return None,None
    _,skill,concept = max(found,key=lambda f:(f[0],f[2] is None))
    return skill,concept


def percent(p):
    return f"{round(100*p)}%"


def day(value):
    value = date.fromisoformat(value) if isinstance(value,str) else value
    return f"{value.day} {value:%b %Y}"


def resources(db, plan, skill, concept):
    """Phase 2 library entries for the topic, ranked by the existing local retriever."""
    r,links = learning.resources,learning.links
    rows = [dict(x) for x in db.execute(select(r).where(r.c.url.is_not(None),r.c.key.in_(
        select(links.c.resource).where(links.c.topic==skill))).order_by(r.c.key)).mappings()]
    if not rows:
        return []
    settings = plan.snapshot["goal"]
    learning.rank(rows,settings,skill,int(settings["hours"]*60),BY_KEY[concept]["purpose"] if concept else skill)
    if concept:
        tagged = resource_match.tags(db,[x["key"] for x in rows])
        rows.sort(key=lambda x:concept not in tagged.get(x["key"],[]))      # Stable, so ranking order remains.
    return [dict(title=x["title"],url=x["url"],kind=x["kind"],minutes=x["minutes"]) for x in rows[:2]]


def answer(db, uid, gid, question, explain=False):
    goal, plan = svc.owned(db,uid,gid), svc.latest(db,gid)
    if not plan:
        return dict(intent="overview",facts=["Generate a roadmap first. Advice needs a schedule and practice results."],
                    actions=[],resources=[],explanation=None,ai=False,notice=None)
    intent = classify(question)
    topics = replan.load(db,plan)
    skills = {t["name"] for t in topics}
    concepts = evidence.summaries(db,uid,skills)
    skill,concept = subject(question,skills)
    judged = sorted((c for c in concepts.values() if c["status"]!="Not enough evidence"),key=lambda c:(c["probability"],c["concept"]))
    facts, actions, links = [], [], []

    def about(c):
        text = f"{c['name']}: {c['correct']} of {c['answers']} answers correct, estimated knowledge {percent(c['probability'])}."
        for level,v in c["levels"].items():
            if v["correct"]<v["answers"]:
                text += f" {level}: {v['correct']} of {v['answers']}."
        return text

    def practise(c):
        actions.append(dict(kind="practice",label=f"Practise {c['name']}",topic=c["skill"],concept=c["concept"]))

    if skill and skill not in skills:
        facts.append(f"{skill} is not part of your current roadmap, so there is no schedule for it.")
        concepts = {**concepts,**evidence.summaries(db,uid,[skill])}
        judged = [c for c in concepts.values() if c["skill"]==skill and c["status"]!="Not enough evidence"]
    if intent=="struggling" or (intent=="overview" and skill):
        rows = [concepts[concept]] if concept else [c for c in judged if not skill or c["skill"]==skill]
        weak = [c for c in rows if c["status"] in ("Weak","Developing")][:3]
        name = BY_KEY[concept]["name"] if concept else skill or "your roadmap"
        if not weak and (not rows or rows[0]["status"]=="Not enough evidence"):
            answered = sum(c["answers"] for c in concepts.values() if not skill or c["skill"]==skill)
            facts.append(f"There is not enough evidence to explain a problem with {name}. {answered} eligible answers are recorded, "
                         f"and each concept needs {evidence.ENOUGH}.")
            if skill:
                actions.append(dict(kind="assessment",label=f"Start adaptive practice on {skill}",topic=skill))
        elif not weak:
            facts += [f"Your records do not show a weakness in {name}."]+[about(c) for c in rows[:3]]
        for c in weak:
            facts += [about(c),evidence.advice(c,concepts)]
            practise(c)
        for m in evidence.mistakes(db,uid,{c["skill"] for c in weak},svc.now()-timedelta(days=30)):
            if m["concept"] in {c["concept"] for c in weak} and sum(f.startswith("Recent miss") for f in facts)<3:
                facts.append(f"Recent miss: “{shorten(m['prompt'],160,placeholder='...')}” Expected: {shorten(m['expected'],120,placeholder='...')}")
        if weak:
            links = resources(db,plan,weak[0]["skill"],weak[0]["concept"])
    elif intent=="today":
        data = daily.today_plan(db,uid,gid)
        if data["rest"]:
            facts.append(data["notes"][0])
        for i in data["items"]:
            if not i["done"]:
                facts.append(f"{i['minutes']} min. {i['title']}. {i['reason']}")
        if not data["items"] or all(i["done"] for i in data["items"]):
            facts.append("Nothing is left in today's plan.")
        actions.append(dict(kind="today",label="Open today's plan"))
    elif intent=="revise":
        queue = revision.queue(db,uid,skills)
        due = queue["overdue"]+queue["due"]
        for r in due[:5]:
            facts.append(f"{r['name']} ({r['skill']}): {str(r['overdue'])+' days overdue' if r['overdue'] else 'due today'}, estimated knowledge {percent(r['probability'])}.")
        listed = {r["concept"] for r in due}
        for c in judged:
            if c["status"]=="Weak" and c["concept"] not in listed and len(facts)<7:
                facts.append("Also weak. "+about(c))
        if not facts:
            later = queue["upcoming"][:1]
            facts.append(f"Nothing is due. Next is {later[0]['name']} on {day(later[0]['due'])}." if later else
                         "No revisions are scheduled yet. Finish a quiz or adaptive practice to start them.")
        actions.append(dict(kind="revision",label="Open Revision Center"))
    elif intent=="improving":
        rows = [c for c in judged if (c["concept"]==concept if concept else not skill or c["skill"]==skill)]
        moved = [c for c in rows if c["change"] is not None]
        name = BY_KEY[concept]["name"] if concept else skill or "your roadmap"
        if not moved:
            facts.append(f"There are not enough answers on {name} to compare over time.")
            if skill:
                actions.append(dict(kind="assessment",label=f"Start adaptive practice on {skill}",topic=skill))
        else:
            change = 100*sum(c["change"] for c in moved)/len(moved)
            word = "rose" if change>=1 else "fell" if change<=-1 else "stayed level"
            facts.append(f"Estimated knowledge for {name} {word}"+(f" by {abs(round(change))} points" if word!="stayed level" else "")
                         +f" since your first answers, across {len(moved)} concepts.")
            trend = [c["accuracy_change"] for c in moved if c["accuracy_change"] is not None]
            if trend:
                facts.append(f"Accuracy changed by {round(sum(trend)/len(trend)):+d} points between the first and second half of your answers.")
            facts += [about(c) for c in sorted(moved,key=lambda c:c["change"])[:3]]
        actions.append(dict(kind="analytics",label="Open Learning Analytics"))
    elif intent=="deadline":
        data = learning_analytics.report(db,uid,gid)
        f, target = data["forecast"], goal.settings["target"]
        facts.append(f"{f['remaining']/60:g} hours of roadmap work remain. Your target date is {day(target)}.")
        facts.append(f"The current schedule finishes on {day(f['planned'])}, "+("within the target." if str(f["planned"])<=target else "after the target."))
        if f["finish"]:
            facts.append(f"At your recent pace of {f['weekly']/60:.1f} hours per week you would finish around {day(f['finish'])}, "
                         +("before the target." if str(f["finish"])<=target else "after the target."))
        else:
            facts.append("A pace forecast is not available yet. "+f["reason"])
        actions.append(dict(kind="replan",label="Preview roadmap changes"))
    else:
        done = learning_analytics.report(db,uid,gid)["measures"]
        facts.append(f"{'Less than 1' if done['minutes'] and not done['tasks'] else done['tasks']}% of planned study time is marked complete.")
        facts.append(f"{done['judged']} of {done['concepts']} concepts have enough evidence"
                     +(f", with average estimated knowledge {percent(done['knowledge'])}." if done["judged"] else "."))
        facts += [about(c) for c in judged if c["status"]=="Weak"][:3]
        actions.append(dict(kind="today",label="Open today's plan"))
    explanation = notice = None
    if explain and not goal.settings["ai"]:
        notice = "AI is off for this goal. Edit the goal to allow it. The facts above come from your records."
    elif explain:
        explanation = rephrase(intent,[f for f in facts if not f.startswith("Recent miss")])
        notice = None if explanation else "The AI explanation is unavailable or failed a check. The facts above are complete."
    return dict(intent=intent,facts=facts,actions=actions,resources=links,explanation=explanation,ai=bool(explanation),notice=notice)


def rephrase(intent, facts):
    """Send computed catalogue facts only. Reject invented figures and links."""
    try:
        provider = build_company_provider()
        try:
            data = provider.generate_json([{"role":"system","content":
                "You are a study coach. Explain the supplied facts to the learner in at most 110 words of plain text and "
                "suggest one concrete next step. The facts were calculated by the application. Do not add, change or "
                'calculate any number, date, score or claim. No links. Return JSON {"explanation": "..."}.'},
                {"role":"user","content":json.dumps(dict(question=intent,facts=facts))}],temperature=.2,max_tokens=400)
        finally:
            provider.close()
        text = str(data["explanation"]).strip()
        if not 20<=len(text)<=1200 or re.search(r"https?:|www\.",text) or learning.sources.numbers(text)-learning.sources.numbers(" ".join(facts)):
            return None
        return text
    except Exception:
        return None     # Never log facts, prompts or provider output.


def for_chat(db, user, message):
    """Facts for the existing career chat, or None if the message is not about learning."""
    if not LEARNING.search(message):
        return None
    goal = db.query(svc.Goal).filter(svc.Goal.user_id==user.id,svc.Goal.archived_at.is_(None)).order_by(svc.Goal.id.desc()).first()
    if not goal or not svc.latest(db,goal.id):
        return None
    return "\n".join("• "+f for f in answer(db,user.id,goal.id,message)["facts"])

"""Checks a job description before it is published. Fixed rules, suggestions only: nothing is changed for the employer."""
from collections import Counter
import re

from sqlalchemy import func, select

from app.models import talent_tables as T
from app.services import job_fields as fields, job_requirements as asked, resume_terms as terms
from app.services.hiring import talent, talent_search as search

LEAST = 5           # Smaller groups are not counted exactly, so that no single person can be recognised.
MANY = 14
FAMILIES = [("web frameworks","react angular vue svelte"),("backend languages","java python go ruby php c# node.js"),("clouds","aws azure gcp"),("databases","mysql postgresql mongodb oracle cassandra"),("mobile platforms","android ios flutter react native")]


def r_years(r):
    return f"{r['years']:g} years"


def check(title, description, skills, experience, details, location=None, salary=None, kind=None):
    description, details, skills = description or "", details or {}, [s for s in skills or [] if s.strip()]
    out = []
    def add(code, level, message, suggestion, words=None):
        out.append(dict(code=code,level=level,message=message,suggestion=suggestion,words=words))
    f = fields.read(title,location,kind,experience,salary,skills,description,details)
    rows = f["requirements"]
    groups = {g for g,_ in asked.sentences(description)}
    if len(description.split())<40:
        add("short","important","The description is very short.","Describe the work, the team and what a good first six months look like.")
    if "duty" not in groups and not any(r["kind"]=="duty" for r in rows):
        add("responsibilities","important","No responsibilities were found.","Add a “Responsibilities” section with three to six concrete tasks.")
    if not skills and not any(r["kind"]=="skill" for r in rows):
        add("requirements","important","No required skills were found.","List the few skills that are needed from the first day.")
    names = Counter(terms.canonical(s) for s in skills)
    twice = [s for s in skills if names[terms.canonical(s)]>1]
    if twice:
        add("duplicates","minor","The same skill is listed more than once.","Keep one spelling: "+", ".join(terms.label(n) for n,k in names.items() if k>1)+".",twice)
    found = sorted({r["years"] for r in rows if r["kind"]=="experience" and r["years"] is not None and not r["skills"] and r["importance"]!="preferred"}|({f["years_min"]} if f["years_min"] is not None else set()))
    if len(found)>1:
        add("experience","important","The listing asks for different amounts of experience: "+", ".join(f"{x:g}" for x in found)+" years.","State one minimum, and use it in the field and in the text.")
    limit = f["years_max"] if f["years_max"] is not None else f["years_min"]
    over = next((r for r in rows if r["kind"]=="experience" and r["skills"] and r["years"] and r["importance"]!="preferred" and limit is not None and r["years"]>limit),None)
    if over:
        add("experience","important",f"The listing asks for {r_years(over)} with one skill, but for at most {limit:g} years overall.","Make both numbers agree.",[over["text"]])
    junior = re.search(r"\b(?:fresher|entry[\s-]level|graduate|intern(?:ship)?|junior)\b",title+" "+description,re.I)
    if junior and found and max(found)>=2:
        add("level","important",f"“{junior[0]}” does not fit {max(found):g} years of experience.","Choose the level you mean, so that suitable people apply.",[junior[0]])
    if f["salary_min"] is None and f["salary_max"] is None:
        add("pay","suggested","Pay is not stated.","Add a pay range with its period. Candidates see “not stated” otherwise.")
    elif f["period"] is None:
        add("pay","suggested","The pay has no period.","Say whether it is per month or per year.")
    for key,label in (("employment","employment type"),("mode","work mode")):
        if f[key] is None:
            add(key,"suggested",f"The {label} is not stated.",f"Choose the {label} in the form.")
    if f["employment"]=="internship" and f["graduation_from"] is None and f["graduation_to"] is None:
        add("eligibility","suggested","The internship does not say who may apply.","Add graduation years if they matter, or say that everyone may apply.")
    if len(names)>MANY:
        add("broad","suggested",f"The listing names {len(names)} required skills.","Keep what is needed from the first day. Move the rest to “Good to have”.")
    for label,family in FAMILIES:
        both = [s for s in names if s in family.split() and any(s in r["skills"] and r["importance"]=="mandatory" for r in rows)]
        if len(both)>=3:
            add("broad","suggested",f"{len(both)} {label} are required together: {', '.join(terms.label(s) for s in both)}.","Ask for one, and accept similar experience.",both)
    for x in search.unfair(" . ".join([title,description]))[1]:
        add("fairness","important",f"The text uses {x['kind']} as a criterion: “{', '.join(x['words'])}”.","Remove it and describe the ability the job needs.",x["words"])
    for level in ("mandatory","preferred"):
        vague = [w for w in re.findall(r"\b(?:rock ?star|ninja|guru|wizard|work under pressure|fast[- ]paced)\b",description,re.I)] if level=="mandatory" else []
        if vague:
            add("wording","minor","Some words are vague: "+", ".join(dict.fromkeys(vague))+".","Say what the person will do instead.",vague)
    order = dict(important=0,suggested=1,minor=2)
    return dict(issues=sorted(out,key=lambda i:order[i["level"]]),requirements=[dict(text=r["text"],kind=r["kind"],importance=r["importance"]) for r in rows],
        note="These are suggestions from fixed rules. RecruitO does not change your listing.")


def audience(db, company, f):
    """How many discoverable candidates fit, rounded so that small groups and small changes stay hidden."""
    P, I = T["profiles"], T["index"]
    f = search.tidy(f)
    q = talent.source(company,P.c.user_id).where(*search.conditions(f))
    for s in f["required"]:
        q = q.where(I.c.names.overlap(search.cast([s,*terms.shown_by(s)],search.ARRAY(search.sa.Text))))
    n = db.scalar(select(func.count()).select_from(q.subquery()))
    return dict(count=n//5*5 if n>=LEAST else None,text=f"At least {n//5*5} discoverable candidates name every required skill." if n>=LEAST else f"Fewer than {LEAST} discoverable candidates name every required skill. The exact number is not shown, to protect their privacy.")

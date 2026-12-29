"""What RecruitO knows about a candidate for job recommendations. Built from their own records and never shared.

Each skill has one state, taken from the strongest source, and says where it came from:
    proven      RecruitO checked it: assessments, attributed project code or a viva
    shown       described work in the resume
    partial     one practical result
    related     work with a tool that involves it
    listed      stated by the candidate only
    studied     finished in the roadmap, not yet assessed
"""
from datetime import date
import re

from sqlalchemy import func, select

from app import models as m
from app.models import career_tables, discovery_tables as T, project_tables as P
from app.services import job_fields, practical_evidence, resume_evidence, resume_match, resume_retriever, resume_structure as structure, resume_terms as terms, resume_versions as versions

CREDIT = dict(proven=1.,shown=.85,partial=.7,related=.5,listed=.5,studied=.3,unsettled=.25,missing=0.)
STATES = dict(proven="Checked by RecruitO",shown="Shown in your resume",partial="Partly shown",related="Related work",listed="Listed by you",studied="Studied",unsettled="Not settled",missing="Missing")
KNOWN = ("proven","shown","partial")
DEFAULT_ALERTS = dict(matching=True,companies=True,internships=False,deadlines=True,eligible=True,demonstrated=True)
EMPTY = dict(roles=[],locations=[],modes=[],employment=[],salary=None,graduation=None,companies=[],personalise=True,use_feedback=True,alerts=DEFAULT_ALERTS,weights={})


def preferences(db, uid):
    row = db.execute(select(T["preferences"]).where(T["preferences"].c.user_id==uid)).mappings().first()
    out = {k:row[k] for k in EMPTY} if row else dict(EMPTY)
    out["alerts"] = dict(DEFAULT_ALERTS,**(out["alerts"] or {}))
    return out


def goal(db, uid):
    goals = career_tables[4]
    return db.execute(select(goals).where(goals.c.user_id==uid,goals.c.archived_at.is_(None)).order_by(goals.c.updated_at.desc(),goals.c.id.desc()).limit(1)).first()


def studied(db, gid):
    """Skills whose roadmap tasks are all complete in the newest plan."""
    _,_,_,_,_,plans,topics,tasks = career_tables
    plan = db.scalar(select(plans.c.id).where(plans.c.goal_id==gid).order_by(plans.c.version.desc()).limit(1))
    if not plan:
        return []
    return list(db.scalars(select(topics.c.skill).join(tasks,tasks.c.milestone_id==topics.c.id).where(topics.c.plan_id==plan).group_by(topics.c.skill)
        .having(func.bool_and(tasks.c.status=="completed"))))


def graduates(content):
    """The latest year in the education section. Used only when the candidate did not state it."""
    years = [int(y) for s in content["sections"] if s["kind"]=="education" and s["visible"] for i in s["items"] if re.search(r"bachelor|master|b\.?\s?tech|b\.?\s?e\b|b\.?\s?sc|bca|mca|m\.?\s?tech|m\.?\s?sc|mba|bba|b\.?\s?com|degree|ph",i["title"]+" "+i["subtitle"],re.I)
             for y in re.findall(r"20\d{2}",i["end"] or i["start"])]
    return max(years,default=None)


def build(content=None, listed=(), proven=None, partial=None, conflicts=(), studied=(), projects=(), prefs=None, goal=None, today=None):
    """Pure. The candidate as plain data, from records that were already read."""
    today, prefs = today or date.today(),dict(EMPTY,**(prefs or {}))
    content = content or dict(contact={},sections=[])
    work = [i for s in content["sections"] if s["kind"]=="experience" and s["visible"] for i in s["items"]]
    months,unclear = structure.duration(work,today)
    units = structure.units(content)
    stated = prefs["graduation"]
    role = (goal or {}).get("role")
    return dict(content=content,units=units,listed=list(dict.fromkeys(filter(None,(terms.canonical(s) for s in listed if isinstance(s,str))))),proven=proven or {},partial=partial or {},
        conflicts=set(conflicts),studied=[terms.canonical(s) for s in studied],projects=list(projects),prefs=prefs,months=months,unclear=unclear,
        graduation=stated or graduates(content),graduation_from="you" if stated else "resume",roles=list(dict.fromkeys(filter(None,[*prefs["roles"],role]))),
        technologies=[terms.canonical(t) for t in (goal or {}).get("technologies",[])],today=today,memo={},vector=None,taste=None)


def load(db, user, today=None):
    uid = user.id
    prefs = preferences(db,uid)
    if not prefs["personalise"]:
        # Only what the candidate typed into the preferences is used.
        return dict(build(prefs=prefs,today=today),resume=None,goal=None)
    active = versions.active(db,uid)
    aim = goal(db,uid)
    proven,partial,conflicts = {},{},set()
    for s in practical_evidence.report(db,user)["skills"]:
        name = terms.canonical(s["skill"])
        spots = [(e["explanation"] or "")+(f" ({e['repository']}/{e['path']})" if e["path"] else f" ({e['project']})" if e["project"] else "") for e in s["evidence"] if e["classification"] in ("Demonstrated","Partially demonstrated")][:2]
        entry = dict(reason=s["reason"],excerpts=spots,project=next((e["project"] for e in s["evidence"] if e["project"] and e["classification"] in ("Demonstrated","Partially demonstrated")),None))
        if s["classification"] in resume_evidence.PROVEN:
            proven[name] = entry
        elif s["classification"]=="Partially demonstrated":
            partial[name] = entry
        elif s["classification"]=="Requires further verification" and s["assessment"]:
            conflicts.add(name)
    done = [dict(id=p.id,title=p.title,catalog=p.catalog) for p in db.execute(select(P["projects"].c.id,P["projects"].c.title,P["projects"].c.catalog)
            .where(P["projects"].c.user_id==uid,P["projects"].c.status=="completed"))]
    claimed = [*(user.skills or []),*((aim.settings.get("current") or []) if aim else [])]
    who = build(active[1].content if active else None,claimed,proven,partial,conflicts,studied(db,aim.id) if aim else [],done,prefs,
        dict(role=aim.role,technologies=aim.settings.get("technologies") or []) if aim else None,today)
    return dict(who,resume=dict(id=active[0].id,name=active[0].name) if active else None,goal=dict(id=aim.id,role=aim.role) if aim else None)


def empty(who):
    """Nothing about skills or direction is known yet."""
    return not (who["units"] or who["listed"] or who["proven"] or who["partial"] or who["roles"] or who["technologies"])


def text(who):
    """What the profile means as one passage for the local language model."""
    work = [u["text"] for u in who["units"] if u["kind"] in structure.WORK and u["part"] in ("title","bullet","text")]
    known = [terms.label(n) for n in dict.fromkeys([*who["proven"],*who["partial"],*who["listed"]])]
    known += [t for t in dict.fromkeys(u["text"] for u in who["units"] if u["kind"]=="skills" and u["part"]=="tag") if t not in known]
    return ". ".join(filter(None,[" / ".join(who["roles"]),", ".join(known[:30])," ".join(work)[:1200]]))


def vector(who):
    words = text(who)
    model = resume_retriever.get_model() if words.strip() else None
    found = resume_retriever.embed_texts(model,[words]) if model is not None else None
    return found[0] if found else None


def cite(name, entry):
    return [dict(source="RecruitO",label=terms.label(name),text=t[:400]) for t in entry["excerpts"] if t] or [dict(source="RecruitO",label=terms.label(name),text=entry["reason"])]


def skill(who, names):
    """(state, reason, citations, name) for one skill requirement. The strongest source among the alternatives wins."""
    key = tuple(names)
    if key in who["memo"]:
        return who["memo"][key]
    found = []
    for n in names:
        shown_by = terms.shown_by(n)
        if n in who["proven"]:
            found.append(("proven",who["proven"][n]["reason"],cite(n,who["proven"][n]),n))
        elif n in who["partial"]:
            found.append(("partial",who["partial"][n]["reason"],cite(n,who["partial"][n]),n))
        else:
            via = next((x for x in who["proven"] if x in shown_by),None)
            if via:
                found.append(("related",f"Your checked work with {terms.label(via)} also involves it.",cite(via,who["proven"][via]),n))
        if n in who["studied"]:
            found.append(("studied","You finished its roadmap study. An assessment or a project would show it.",[],n))
        if n in who["listed"]:
            found.append(("listed","You list it on your profile. No work or assessment shows it yet.",[],n))
    if who["units"]:
        state,reason,where = resume_match.judge(dict(kind="skill",skills=list(names),text=terms.label(names[0]),years=None),who["content"],who["units"],[],who["today"],False)
        state = dict(demonstrated="shown",insufficient="unsettled").get(state,state)
        found.append((state,reason,[dict(source="Resume",label=" · ".join(filter(None,(c["heading"],c["title"]))),text=c["text"]) for c in where],names[0]))
    best = max(found,key=lambda f:CREDIT[f[0]],default=("missing","Nothing in your records shows it.",[],names[0]))
    if best[3] in who["conflicts"] and best[0] in ("shown","listed","related","studied"):
        best = ("unsettled","You mention it, but an assessment result disagrees. Review it and try again.",best[2],best[3])
    who["memo"][key] = best
    return best


def judge(who, r):
    """One job requirement against everything known. The states are the same in the feed, the details and the simulator."""
    if r["kind"]=="skill":
        state,reason,where,_ = skill(who,r["skills"])
    elif not who["units"]:
        state,reason,where = "unsettled","Add a resume so this can be checked.",[]
        if r["kind"]=="experience" and not r["years"]:
            state,reason = "shown","Entry-level candidates may apply."
    else:
        state,reason,where = resume_match.judge(r,who["content"],who["units"],[],who["today"],False)
        state = dict(demonstrated="shown",insufficient="unsettled").get(state,state)
        where = [dict(source="Resume",label=" · ".join(filter(None,(c["heading"],c["title"]))),text=c["text"]) for c in where]
    return dict(text=r["text"],kind=r["kind"],importance=r["importance"],skills=r["skills"],years=r["years"],quote=r["quote"],state=state,reason=reason,evidence=where)


def eligibility(who, f):
    """(status, checks). `status` is ok, unclear or blocked, and only stated rules can block."""
    out = []
    need = f["years_min"]
    if need is not None:
        have = who["months"]/12
        said = f"{who['months']//12} years {who['months']%12} months"
        if need<=0:
            out.append(dict(rule="Experience",status="ok",text="Open to candidates without experience."))
        elif not who["units"]:
            out.append(dict(rule="Experience",status="unclear",text=f"Asks for {need:g} or more years. Add a resume to check this."))
        elif have>=need:
            out.append(dict(rule="Experience",status="ok",text=f"Asks for {need:g} or more years. Your resume dates add up to {said}."))
        else:
            soft = who["unclear"] or need-have<=1
            out.append(dict(rule="Experience",status="unclear" if soft else "blocked",short=True,text=f"Asks for {need:g} or more years. Your resume dates add up to {said}, without internships and projects."+(" Some dates could not be read." if who["unclear"] else "")))
    low,high,mine = f["graduation_from"],f["graduation_to"],who["graduation"]
    if low or high:
        span = f"{low} to {high}" if low and high and low!=high else f"{low or high}" if low and high else f"{low} or later" if low else f"{high} or earlier"
        if mine is None:
            out.append(dict(rule="Graduation year",status="unclear",text=f"For {span} graduates. Add your graduation year to check this."))
        else:
            fits = (low is None or mine>=low) and (high is None or mine<=high)
            out.append(dict(rule="Graduation year",status="ok" if fits else "blocked",text=f"For {span} graduates. Yours is {mine}"+(" according to your resume." if who["graduation_from"]=="resume" else ".")))
    if f["education"]:
        row = judge(who,dict(text=f["education"],kind="education",importance="mandatory",skills=[],years=None,quote=None))
        out.append(dict(rule="Education",status="ok" if row["state"]=="shown" else "unclear",text=f"{f['education']}. {row['reason']}"))
    status = "blocked" if any(c["status"]=="blocked" for c in out) else "unclear" if any(c["status"]=="unclear" for c in out) else "ok"
    return status,out

"""Resume answers for the existing career chat. Computed from stored results and always cited.

Nothing here is sent to a model. The chat may add a general tip, which sees only a fixed topic.
"""
import re

from sqlalchemy import select

from app.services import application_snapshot, resume_evidence, resume_quality, resume_structure as structure, resume_terms as terms, resume_versions as versions

ASKS = [("version",r"\bwhich (?:version|resume|cv)\b|\b(?:version|resume|cv) (?:should|to|do) i (?:use|send|submit|pick)|\bbest (?:version|resume)"),
    ("project",r"\bwhich (?:of my )?projects?\b.*\b(?:highlight|show|use|include|mention|put|add)|\bprojects? (?:should|to) (?:i )?(?:highlight|include|mention)"),
    ("summary",r"\b(?:improve|rewrite|better|write|fix)\b.*\bsummary\b|\bsummary\b.*\b(?:improve|better|weak|wrong)"),
    ("learn",r"\bwhat (?:should|do|must) i (?:need to )?(?:learn|study|practi[sc]e)\b.*\b(?:job|role|apply|application|requirement|resume)"),
    ("missing",r"\b(?:missing|lack(?:ing)?|don'?t (?:have|meet)|gaps?)\b.*\b(?:requirement|skill|resume|job|role)|\b(?:requirement|skill)s?\b.*\b(?:missing|lack|gap)"),
    ("why",r"\bwhy\b.*\b(?:unsuitable|not (?:a )?(?:suitable|match|fit|good)|low|bad|poor|reject\w*|weak)\b.*|\b(?:unsuitable|not a (?:match|fit))\b|\b(?:resume|cv)\b.*\b(?:suit|fit|match)\w*\b.*\b(?:job|role)"),
    ("improve",r"\b(?:improve|strengthen|fix|review)\b.*\b(?:my )?(?:resume|cv)\b|\bwhat(?:'s| is) wrong with my (?:resume|cv)\b")]


def intent(message):
    return next((k for k,p in ASKS if re.search(p,message,re.I)),None)


def source(n, section, text):
    return dict(chunk_id=0,chunk_index=n,section=section,score=None,content=text[:600])


def for_chat(db, user, message, application=None, title=None):
    """(text, sources) or None when the question is not about the resume."""
    ask = intent(message)
    if not ask or not versions.ready(db):
        return None
    own = versions.active(db,user.id)
    snap = application_snapshot.get(db,application.id) if application else None
    if not own and not (snap and snap.resume_text):
        return None
    lines, cites = [], []
    def cite(section, text):
        cites.append(source(len(cites)+1,section,text))
        return f"[{len(cites)}]"
    report = target = None
    if snap and snap.analysis:
        # What was submitted answers questions about that application, even if the resume changed later.
        report,label = snap.analysis["match"],f"{snap.job_title}"+(f" at {snap.company}" if snap.company else "")
        lines.append(f"This uses {snap.resume_name}, the resume you submitted for {label}.")
        content = snap.content
    elif own:
        content = own[1].content
        if application:
            tid,_ = versions.job_target(db,user.id,application.job_id)
            target = versions.target(db,user.id,tid)
        else:
            target = db.execute(select(versions.G).where(versions.G.c.user_id==user.id).order_by(versions.G.c.created.desc(),versions.G.c.id.desc()).limit(1)).first()
        if target:
            label = target.title+(f" at {target.company}" if target.company else "")
            report = versions.matched(db,own[1],target)
            lines.append(f"This compares {own[0].name} with {label}"+(", the last job you analyzed." if not application else "."))
    if ask in ("why","missing","learn","project","version") and report is None:
        return "I need a job to compare with. Choose an application above, or open Resume, then Job match, and pick or paste a job.",[]
    rows = report["requirements"] if report else []
    first = lambda states,level=None: [r for r in rows if r["state"] in states and (level is None or r["importance"]==level)]
    if ask in ("why","missing"):
        c = report["counts"]["mandatory"]
        good = c["demonstrated"]+c["related"]
        lines.append(f"Your resume shows evidence for {good} of {c['total']} mandatory requirements. "+(f"{c['listed']} more {'are' if c['listed']!=1 else 'is'} only listed." if c["listed"] else ""))
        for r in first(("missing",),"mandatory")[:5]:
            lines.append(f"• {r['text']} is missing. {r['reason']} {cite('Job requirement',r['quote'] or 'Required skill: '+r['text'])}")
        for r in first(("insufficient","listed"),"mandatory")[:4]:
            lines.append(f"• {r['text']}: {r['reason']} "+(cite(r["evidence"][0]["heading"],r["evidence"][0]["text"]) if r["evidence"] else cite("Job requirement",r["quote"] or r["text"])))
        if not first(("missing","insufficient","listed"),"mandatory"):
            lines.append("• No mandatory requirement is unsupported. The employer may still weigh other things.")
        lines.append("This describes the resume text, not your ability and not your chance of being hired.")
    elif ask=="project":
        fit = [p for p in report["projects"] if p["supports"]]
        for p in fit[:3]:
            _,item = next(((s,i) for s in content["sections"] for i in s["items"] if i["id"]==p["item"]),(None,None))
            lines.append(f"• {p['title']} supports {', '.join(p['supports'][:4])}. {cite('Projects',structure.headline(item)+'. '+' '.join(item['bullets'][:2]) if item else p['title'])}")
        have = {i["title"].lower() for s in content["sections"] for i in s["items"]}
        for p in resume_evidence.projects(db,user.id):
            text = " . ".join([s["text"] for s in p["statements"] if s["state"]=="checked"]+p["stack"])
            shown = [r["text"] for r in rows if r["kind"]=="skill" and any(terms.mentions(n,text) for n in r["skills"])]
            if p["status"]=="completed" and p["title"].lower() not in have and shown:
                lines.append(f"• {p['title']} is a completed RecruitO project that is not in this resume. It shows {', '.join(shown[:3])}. {cite('RecruitO project',text)}")
        if len(lines)==1:
            lines.append("None of the projects in this resume clearly supports a requirement of this job. A relevant project from the Projects page would help more than rewording.")
    elif ask=="learn":
        lost = [r for r in first(("missing",)) if r["kind"]=="skill"]
        links = resume_evidence.learning(db,{r["skills"][0] for r in lost})
        lost.sort(key=lambda r:["mandatory","preferred","mentioned"].index(r["importance"]))
        for r in lost[:5]:
            more = links[r["skills"][0]]
            lines.append(f"• {r['text']} ({r['importance']}). "+(f"Career Roadmap covers {more['topic']}. " if more["topic"] else "")+(f"A project that practises it: {more['projects'][0]['title']}. " if more["projects"] else "")+cite("Job requirement",r["quote"] or r["text"]))
        lines.append("Add a skill to the resume after you can show it." if lost else "No skill in this job is missing from the resume.")
    elif ask=="version":
        if target is None:
            tid,_ = versions.job_target(db,user.id,application.job_id)
            target = versions.target(db,user.id,tid)
        compared = compare(db,user.id,[v["id"] for v in versions.listing(db,user.id) if v["status"]=="active"][:6],target)
        lines = [f"For {target.title}, I compared {len(compared)} version{'s'*(len(compared)!=1)}."]
        for v in compared[:4]:
            lines.append(f"• {v['name']}: evidence for {v['evidenced']} of {v['mandatory']} mandatory requirements, {v['covered']} named, ATS check {'not scored, the job names no skill' if v['ats'] is None else v['ats']}. {cite('Resume version',v['name']+': '+', '.join(v['shown'][:8]))}")
        lines.append(f"{compared[0]['name']} has the most supported mandatory requirements." if len(compared)>1 and compared[0]["evidenced"]>compared[1]["evidenced"] else "The versions are close on mandatory requirements, so use the one whose wording is clearest." if len(compared)>1 else "You have one version. Tailor a copy to this job from the Resume page.")
    else:
        quality = resume_quality.analyze(content)
        keys = ("summary",) if ask=="summary" else [g["key"] for g in quality["groups"]]
        found = [(c,f) for g in quality["groups"] if g["key"] in keys for c in g["checks"] if c["state"]=="unmet" for f in c["findings"][:1]]
        text = " ".join(i["text"] for s in content["sections"] if s["kind"]=="summary" for i in s["items"])
        if ask=="summary":
            lines.append(f"Your summary now: “{text[:300]}” {cite('Summary',text)}" if text else "This resume has no summary yet.")
            proven = [r for r in rows if r["kind"]=="skill" and r["state"]=="demonstrated"][:4]
            if proven:
                lines.append("• Mention skills that your entries already show: "+", ".join(r["text"]+" "+cite(r["evidence"][0]["heading"],r["evidence"][0]["text"]) for r in proven)+".")
        for c,f in found[:6]:
            lines.append(f"• {c['text']}: not yet. {f['tip']}"+(" "+cite(f["where"],f["excerpt"]) if f["excerpt"] else ""))
        if not found and ask!="summary":
            lines.append("• All general checks are met. Compare it with a specific job next.")
        lines.append("Resume, then Tailor, prepares changes that you can accept or reject one by one.")
    return "\n".join(lines),cites


def compare(db, uid, ids, target):
    """Versions ordered by supported mandatory requirements, then preferred ones, then the ATS check."""
    out = []
    for vid in ids:
        v = versions.owned(db,uid,vid)
        r = versions.revision(db,v)
        report = versions.matched(db,r,target)
        c = report["counts"]
        backed = lambda k: c[k]["demonstrated"]+c[k]["related"]
        out.append(dict(id=v.id,name=v.name,default=v.is_default,revision=r.number,ats=report["ats"],semantic=report["semantic"]["score"] if report["semantic"] else None,mandatory=c["mandatory"]["total"],evidenced=backed("mandatory"),
            covered=backed("mandatory")+c["mandatory"]["listed"],preferred=c["preferred"]["total"],preferred_evidenced=backed("preferred"),
            states={r_["text"]+"|"+r_["importance"]:r_["state"] for r_ in report["requirements"]},shown=[r_["text"] for r_ in report["requirements"] if r_["state"]=="demonstrated"],
            missing=[r_["text"] for r_ in report["requirements"] if r_["state"]=="missing" and r_["importance"]=="mandatory"]))
    out.sort(key=lambda v:(-v["evidenced"],-v["covered"],-v["preferred_evidenced"],-(v["ats"] or 0),v["id"]))
    return out

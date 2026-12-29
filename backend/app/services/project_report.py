"""Transparent project evaluation and evidence-bound portfolio text.

There is no overall percentage. Each area lists the checks behind it and says where the
information came from. An area without evidence is "Not assessed", not zero.
"""
from collections import defaultdict
import io
import json
import re

from fastapi import HTTPException
from sqlalchemy import func, insert, select, update

from app.models import project_tables as T
from app.project_stages import STAGES
from app.services import learning_sources, project_index, projects, roadmap as svc
from app.services.ai.provider import build_company_provider
from app.services.capabilities import CAPABILITIES, LEVELS, label, lines, phrase

O = T["reports"]
STATIC, SELF, CHECKED, MISSING = "Deterministic analysis","Self-reported","Checked submissions","Missing evidence"
# What matters for this kind of project beyond its milestones.
DOMAIN = dict(ml=("data_split","evaluation","baseline","features"),deep=("deep_learning","evaluation","data_split","baseline"),
    rag=("chunking","embeddings","retrieval_eval","rag"),analytics=("data_cleaning","data_analysis","visualization","sql_query"),
    data=("etl","idempotent_load","schema","orchestration"),backend=("api","database","auth","schema"),frontend=("frontend","client_data","typescript"),
    fullstack=("api","database","auth","frontend","client_data"),devops=("docker","ci","monitoring","kubernetes"),cloud=("iac","docker","monitoring"),
    software=("oop","modularity","error_handling"),business=("data_analysis","sql_query"))


def check(text, state, detail=""):
    return dict(text=text,state=state,detail=detail)       # state: met, unmet or unknown


def dimension(key, name, source, checks, improve=None):
    known = [c for c in checks if c["state"]!="unknown"]
    met = sum(c["state"]=="met" for c in known)
    return dict(key=key,label=name,source=source if known else MISSING,checks=checks,met=met if known else None,known=len(known),
                result=f"{met} of {len(known)} checks met" if known else "Not assessed",improve=improve or [])


def facts(db, uid, p):
    """Everything the evaluation and portfolio may use."""
    stages = projects.stages(db,p.id)
    rows,issues,names = projects.repository_evidence(db,uid,p.id)
    summaries = {rid:projects.latest_analysis(db,rid) for rid in names}
    best = {}
    rank = {"candidate":2,"sole":1,"unknown":0}
    for r in rows:
        if r["level"]>=2 and (r["capability"] not in best or (r["level"],rank[r["attribution"]])>(best[r["capability"]]["level"],rank[best[r["capability"]]["attribution"]])):
            best[r["capability"]] = r
    v = db.execute(select(T["vivas"]).where(T["vivas"].c.project==p.id,T["vivas"].c.status=="completed").order_by(T["vivas"].c.number.desc()).limit(1)).first()
    return dict(p=p,stages=stages,rows=rows,issues=issues,names=names,analyses=summaries,best=best,viva=v)


def evaluate(db, uid, p, f=None):
    """Pure over stored facts. Nothing here runs the project."""
    f = f or facts(db,uid,p)
    stages,best,linked,issues = f["stages"],f["best"],bool(f["names"]),f["issues"]
    out = []
    begun = any(m["review"] for m in stages)        # Once work is reviewed, missing milestones count as open.
    shown = [check(m["title"],"met" if m["demonstrated"] else "unmet" if begun else "unknown",
                   "Demonstrated by a submission" if m["demonstrated"] else f"Latest review: {m['review']['label'].lower()}" if m["review"] else "Marked complete by you, no evidence" if m["reported"] else "No submission") for m in stages]
    out.append(dimension("requirements","Requirement completion",CHECKED,shown,[f"Submit evidence for {m['title']}." for m in stages if not m["demonstrated"]][:2]))
    def has(capability, need=5):
        r = best.get(capability)
        if not linked:
            return check(label(capability),"unknown","No analyzed repository")
        return check(label(capability),"met" if r and r["level"]>=need else "unmet",f"{LEVELS[r['level']]}. {r['note']} ({r['path']}, line {r['start']})" if r else "Not found")
    domain = [has(c) for c in DOMAIN[p.spec["family"]]]
    out.append(dimension("implementation",f"Technical implementation · {STAGES[p.spec['family']]['label']}",STATIC,domain,
        [f"Implement {c['text'].lower()}, or explain why the project does not need it." for c in domain if c["state"]=="unmet"][:2]))
    totals = [a.summary for a in f["analyses"].values()]
    def every(text, value, detail):
        return check(text,"unknown","No analyzed repository") if not linked else check(text,"met" if value else "unmet",detail)
    hard = max((h for s in totals for h in s["hardest"]),key=lambda h:h["value"],default=None)
    top = f"Most complex function: {hard['name']} with {hard['value']} branches ({hard['path']}, line {hard['line']})" if hard else "No functions found"
    out.append(dimension("organization","Code organization",STATIC,[has("modularity"),every("Functions stay simple",hard and hard["value"]<=10,top)],
        [f"Split {hard['name']} in {hard['path']}." for _ in [0] if hard and hard["value"]>10]))
    tests,covered = sum(s["tests"] for s in totals),sum(s["tested_files"] for s in totals)
    out.append(dimension("testing","Testing",STATIC,[every("Tests with assertions exist",tests,f"{tests} tests found. They were not run."),
        every("Tests import project code",covered,f"{covered} source files are used by tests")],["Test one success, one failure and one boundary case of your main feature."] if linked and not covered else []))
    readme = next((s["readme"] for s in totals if s["readme"]),None)
    out.append(dimension("documentation","Documentation",STATIC,[every("README explains setup",readme and readme["setup"],f"{readme['words']} words" if readme else "No README"),
        every("README states limitations",readme and readme["limits"],"Limitations section found" if readme and readme["limits"] else "No limitations found")],
        ["Add setup steps and known limitations to the README yourself."] if linked and not (readme and readme["setup"] and readme["limits"]) else []))
    mine = [r for r in best.values() if r["level"]>=5 and r["attribution"]!="unknown"]
    out.append(dimension("skills","Practical skill evidence",STATIC,[every("Implementation is attributed to you",mine,f"{len(mine)} capabilities in files you changed" if mine else "Authorship is not established"),
        every("An attributed feature is covered by tests",any(r["level"]==6 for r in mine),"Found" if any(r["level"]==6 for r in mine) else "Not found")]))
    decided = [r for m in stages if m["review"] for r,q in zip(m["review"].get("requirements",[]),m["detail"]["requirements"]) if not q["code"]]
    out.append(dimension("reasoning","Problem-solving",CHECKED,[check(r["text"],"met" if r["state"]=="demonstrated" else "unmet",r["reason"]) for r in decided[:8]]))
    v = f["viva"]
    marked = v and v.report["score"] is not None
    out.append(dimension("explanation","Technical explanation","Verified assessment result",[check("Viva answers match the reference points",("met" if v.report["score"]>=6 else "unmet") if marked else "unknown",
        f"Average {v.report['score']} of 10 over {v.report['checked']} marked answers" if marked else "No marked viva yet")],["Take a technical viva."] if not marked else []))
    serious = [i for i in issues if i["kind"] in ("secret","sql_injection","dynamic_code","swallowed_error","unsafe_html","debug")]
    unused = [u for s in totals for u in s["unused"]]
    out.append(dimension("maintainability","Maintainability",STATIC,[every("No risky patterns found",not serious,f"{serious[0]['note']} ({serious[0]['path']}, line {serious[0]['line']})" if serious else "None of the checked patterns appear"),
        every("Declared dependencies are used",not unused,"Possibly unused: "+", ".join(unused[:5]) if unused else "No unused dependency found"),
        every("Errors are handled specifically","error_handling" in best and best["error_handling"]["level"]>=5,"Specific errors are raised or caught" if "error_handling" in best else "Not found")],
        [f"{serious[0]['note']}" for _ in [0] if serious]))
    return dict(dimensions=out,assessed=sum(d["met"] is not None for d in out),improve=list(dict.fromkeys(i for d in out for i in d["improve"])),
        self_reported=projects.progress(stages),notice="Static inspection cannot show that the project runs, performs well or is deployed.",feedback=None)


def saved(db, pid, kind):
    return db.execute(select(O).where(O.c.project==pid,O.c.kind==kind).order_by(O.c.number.desc()).limit(1)).first()


def save(db, uid, pid, kind, data):
    """Keep a new version only when something changed."""
    old = saved(db,pid,kind)
    data = json.loads(json.dumps(data,default=str))
    if old and old.data==data:
        db.commit()
        return old.id
    rid = db.execute(insert(O).values(project=pid,kind=kind,number=old.number+1 if old else 1,data=data,created=svc.now()).returning(O.c.id)).scalar_one()
    db.commit()
    return rid


def comment(result):
    """Optional AI advice on computed results only."""
    lines = [f"{d['label']}: {d['result']}. "+"; ".join(f"{c['text']}: {c['state']}" for c in d["checks"][:6]) for d in result["dimensions"]]
    wording = project_index.explain("What should I improve first, and why?",lines+result["improve"],[])
    return wording["text"] if wording else None


def evaluation(db, uid, pid):
    p = projects.owned(db,uid,pid,True)
    data = evaluate(db,uid,p)
    old = saved(db,pid,"evaluation")
    if p.ai:
        # Reuse the comment while the facts are the same.
        same = old and {k:v for k,v in old.data.items() if k!="feedback"}=={k:v for k,v in json.loads(json.dumps(data,default=str)).items() if k!="feedback"}
        db.commit()         # No lock is held during the optional AI comment.
        data["feedback"] = old.data["feedback"] if same and old.data["feedback"] else comment(data)
    save(db,uid,pid,"evaluation",data)
    return current(db,uid,pid,"evaluation")


def current(db, uid, pid, kind):
    projects.owned(db,uid,pid)
    r = saved(db,pid,kind)
    return dict(id=r.id,number=r.number,created=r.created,updated=r.updated,version=r.version,data=r.data,edits=r.edits) if r else None


# Portfolio

SECTIONS = dict(description="Project description",bullets="Resume bullet points",stack="Technology stack",architecture="Architecture",summary="Portfolio summary",
                readme="README suggestions",interview="Interview preparation",improvements="Future improvements",report="Technical report")
VERB = dict(api="Built",database="Implemented",training="Trained and compared",data_cleaning="Built",data_analysis="Wrote",testing="Wrote",docker="Packaged",ci="Configured",
            frontend="Built",rag="Implemented",etl="Built",schema="Designed",auth="Implemented",evaluation="Evaluated",visualization="Created")
PHRASE = dict(api="validated backend endpoints",database="the database access layer",training="the machine learning model code",data_cleaning="reusable data cleaning steps",
    data_analysis="grouped and joined data analysis",testing="automated tests for the project",docker="the application as a container image",ci="an automated check pipeline",
    frontend="reusable interface components",rag="a retrieval-augmented answer flow",etl="separate extract and load steps",schema="a database schema with keys and constraints",
    auth="authentication and token checks",evaluation="the model on separate data",visualization="charts of the main findings")


def portfolio(db, uid, p):
    """Statements with their evidence. Without evidence, a statement is a plan or is left out."""
    f = facts(db,uid,p)
    spec,best = p.spec,f["best"]
    found = {k:r for k,r in best.items() if r["level"]>=5}
    ref = lambda r: f"{r['name']}/{r['path']}, {lines(r['start'],r['end'])}, commit {r['commit'][:10]}"
    def say(text, status, evidence=None):
        return dict(text=text,status=status,evidence=evidence)     # status: evidenced, reported or planned
    own = [(k,r) for k,r in found.items() if r["attribution"]!="unknown"]
    unsure = [(k,r) for k,r in found.items() if r["attribution"]=="unknown"]
    problem = spec["problem"].rstrip(".")
    shown = [m["title"] for m in f["stages"] if m["demonstrated"]]
    languages = sorted({l for a in f["analyses"].values() for l in a.summary["languages"]})
    used = {i for a in f["analyses"].values() for i in a.summary["capabilities"]}
    sections = {}
    sections["description"] = [say(f"{p.title}. {problem}.","planned","Project brief")]
    if found:
        sections["description"].append(say("The code contains "+", ".join(phrase(label(k)) for k in list(found)[:6])+".","evidenced","; ".join(ref(r) for r in list(found.values())[:3])))
    if shown:
        sections["description"].append(say(f"Demonstrated milestones: {', '.join(shown)}.","evidenced","Checked milestone submissions"))
    bullets = [say(f"{VERB[k]} {PHRASE[k]} in {language(r['path'])}"+(", covered by automated tests" if r["level"]==6 and k!="testing" else "")+f" for {p.title}.","evidenced",ref(r))
               for k,r in own if k in PHRASE][:6]
    bullets += [say(f"The repository contains {PHRASE[k]}. State your own part before using this.","reported",ref(r)+". Authorship not established") for k,r in unsure if k in PHRASE][:3]
    snippets = [m for m in f["stages"] if m["demonstrated"] and not own]
    bullets += [say(f"Completed {m['title'].lower()} for {p.title}. Add what you decided and why.","reported","Checked milestone submission") for m in snippets][:4]
    sections["bullets"] = bullets or [say("No implementation evidence yet. Link a repository or submit a milestone before writing resume bullets.","planned")]
    sections["stack"] = [say("Found in code: "+", ".join(languages)+".","evidenced","Repository analysis")] if languages else []
    libraries = sorted({d.lower() for d in spec["stack"]})
    detected = [d for d in spec["stack"] if tool_used(d,f)]
    if detected:
        sections["stack"].append(say("Used in code: "+", ".join(detected)+".","evidenced","Imports or configuration files"))
    rest = [d for d in spec["stack"] if d not in detected]
    if rest:
        sections["stack"].append(say("Planned, not found in analyzed code: "+", ".join(rest)+".","planned","Project brief"))
    parts = [("api","an API layer"),("database","a database layer"),("frontend","a user interface"),("etl","a data pipeline"),("training","a model training step"),("rag","a retrieval step"),("docker","a container image")]
    sections["architecture"] = [say(f"The code includes {text}.","evidenced",ref(found[k])) for k,text in parts if k in found]
    if spec.get("architecture"):
        sections["architecture"].append(say("Planned design: "+spec["architecture"],"planned","Project brief"))
    sections["summary"] = [say(f"{p.title} addresses this problem: {problem[0].lower()+problem[1:]}.","planned","Project brief")]
    if own:
        sections["summary"].append(say(f"My commits cover {', '.join(phrase(label(k)) for k,_ in own[:4])}.","evidenced","; ".join(ref(r) for _,r in own[:2])))
    elif found:
        sections["summary"].append(say("Describe your own contribution here. The analysis could not establish it.","reported"))
    readme = next((a.summary["readme"] for a in f["analyses"].values() if a.summary["readme"]),None)
    tips = []
    if f["names"] and not readme:
        tips.append("Create a README with the problem, setup, results and limitations.")
    if readme and not readme["setup"]:
        tips.append("Add exact setup and run commands.")
    if readme and not readme["limits"]:
        tips.append("Add a limitations section.")
    if spec["datasets"]:
        tips.append("Name the data source and its terms: "+", ".join(d["name"] for d in spec["datasets"])+".")
    sections["readme"] = [say(t,"planned") for t in tips or ["Review the README after each milestone, and keep results you can reproduce."]]
    talk = [say(f"Be ready to explain {phrase(label(k))}: {r['note']}","evidenced",ref(r)) for k,r in list(found.items())[:5]]
    if spec.get("interview"):
        talk.insert(0,say(spec["interview"],"planned","Project brief"))
    if f["viva"] and f["viva"].report:
        talk += [say(f"Strengthen {phrase(w['topic'])}: {w['missing'][0]}" if w["missing"] else f"Strengthen {phrase(w['topic'])}.","evidenced","Technical viva") for w in f["viva"].report["weaknesses"][:3]]
    sections["interview"] = talk or [say("Submit work first, so that preparation notes can refer to it.","planned")]
    review = evaluate(db,uid,p,f)
    sections["improvements"] = [say(t,"planned") for t in review["improve"][:4]+spec["extensions"][:2]]
    sections["report"] = [say(f"{d['label']}: {d['result']}.","evidenced" if d["met"] is not None else "reported",d["source"]) for d in review["dimensions"]]
    sections["report"] += [say(f"{r['note'].rstrip('.')} ({label(k)}).","evidenced",ref(r)) for k,r in list(found.items())[:10]]
    return dict(title=p.title,sections=[dict(key=k,label=SECTIONS[k],items=v) for k,v in sections.items() if v],
        notice="Results, users, performance and deployment are not included, because nothing here can verify them. Add them only if you can prove them.")


def language(path):
    from app.services.code_analysis import language as kind
    return kind(path) or "code"


def tool_used(name, f):
    """Whether a planned technology appears in imports, manifests in use, languages or configuration."""
    n = name.lower()
    fixed = {"docker":"docker","docker compose":"compose","github actions":"ci","kubernetes":"kubernetes","helm":"kubernetes","terraform":"iac","prometheus":"monitoring","sql":"sql_query",
             "postgresql":"postgres","airflow":"orchestration","spark":"spark","pgvector":"vector_db","react":"frontend","typescript":"typescript","fastapi":"fastapi","pytest":"testing"}
    if n in fixed:
        return fixed[n] in f["best"] and f["best"][fixed[n]]["level"]>=4
    if n in ("python","java","javascript"):
        return any(l.lower()==n or n=="python" and l=="Jupyter Notebook" for a in f["analyses"].values() for l in a.summary["languages"])
    word = {"scikit-learn":"sklearn","sentence transformers":"sentence_transformers","pytorch":"torch"}.get(n,n)
    return any(word in a.summary.get("imports",[]) for a in f["analyses"].values())


def generate(db, uid, pid):
    p = projects.owned(db,uid,pid,True)
    if p.status=="saved":
        raise HTTPException(409,"Start the project first")
    save(db,uid,pid,"portfolio",portfolio(db,uid,p))
    return current(db,uid,pid,"portfolio")


def edit(db, uid, pid, version, sections):
    """The candidate's wording. It is stored beside the generated text and labelled as theirs."""
    projects.owned(db,uid,pid,True)
    r = saved(db,pid,"portfolio")
    if not r:
        raise HTTPException(404,"Generate the portfolio first")
    if r.version!=version:
        raise HTTPException(409,"This portfolio changed. Refresh before editing.")
    allowed = {s["key"] for s in r.data["sections"]}
    if not set(sections)<=allowed:
        raise HTTPException(422,"Unknown portfolio section")
    edits = {**(r.edits or {}),**{k:v.strip() for k,v in sections.items()}}
    edits = {k:v for k,v in edits.items() if v}
    db.execute(update(O).where(O.c.id==r.id).values(edits=edits,version=r.version+1,updated=svc.now()))
    db.commit()
    return current(db,uid,pid,"portfolio")


MARK = dict(evidenced="",reported="[Not verified] ",planned="[Plan or suggestion] ")


def markdown(data, edits):
    lines = [f"# {data['title']}",""]
    for s in data["sections"]:
        lines += [f"## {s['label']}",""]
        if edits and s["key"] in edits:
            lines += [edits[s["key"]],"","*Edited by the candidate. Not checked.*",""]
        else:
            for i in s["items"]:
                lines.append(f"- {MARK[i['status']]}{i['text']}"+(f" (Evidence: {i['evidence']})" if i["evidence"] and i["status"]!="planned" else ""))
            lines.append("")
    return "\n".join(lines+["---",data["notice"],""])


def docx(data, edits):
    from docx import Document
    clean = lambda t: re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]","",t)
    doc = Document()
    doc.core_properties.author = ""
    doc.core_properties.title = clean(data["title"])
    doc.add_heading(clean(data["title"]),0)
    for s in data["sections"]:
        doc.add_heading(s["label"],1)
        if edits and s["key"] in edits:
            for part in edits[s["key"]].split("\n"):
                if part.strip():
                    doc.add_paragraph(clean(part))
            doc.add_paragraph().add_run("Edited by the candidate. Not checked.").italic = True
        else:
            for i in s["items"]:
                para = doc.add_paragraph(style="List Bullet")
                if MARK[i["status"]]:
                    para.add_run(MARK[i["status"]]).bold = True
                para.add_run(clean(i["text"]))
                if i["evidence"] and i["status"]!="planned":
                    para.add_run(f" Evidence: {clean(i['evidence'])}.").italic = True
    doc.add_paragraph(data["notice"])
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def export(db, uid, pid, kind):
    r = current(db,uid,pid,"portfolio")
    if not r:
        raise HTTPException(404,"Generate the portfolio first")
    name = re.sub(r"[^a-z0-9]+","-",r["data"]["title"].lower()).strip("-")[:60] or "project"
    if kind=="docx":
        return docx(r["data"],r["edits"]),"application/vnd.openxmlformats-officedocument.wordprocessingml.document",name+".docx"
    return markdown(r["data"],r["edits"]).encode(),"text/markdown; charset=utf-8",name+".md"

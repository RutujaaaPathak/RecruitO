"""Requirement-level matching of one resume with one job. Every state cites the words behind it.

    demonstrated   described in work, an internship, a project or an activity
    related        described work with a skill that implies it, or with the same meaning
    listed         named in a skills list, summary or certificate, without described use
    insufficient   the resume cannot settle it, or the wording is too weak
    missing        nothing found

The ATS score and the meaning score are reported beside this. See match_score and semantic_matcher.
None of these numbers is a probability of being hired.
"""
from datetime import date
import re

from app.services import job_requirements, resume_retriever, resume_structure as structure, resume_terms as terms
from app.services.project_index import bm25, tokens
from app.services.match_score import WEAK, denied, job_text
from app.services.resume_parser import compute_match_score
from app.services.semantic_matcher import compute_semantic_score

ALGORITHM = "requirements-1"
STATES = ("demonstrated","related","listed","insufficient","missing")
CREDIT = dict(demonstrated=1.,related=.5,listed=.5,insufficient=0.,missing=0.)      # Only for ordering resumes in the offline comparison.
# Chosen on the development pairs in tests/resume_eval.py, not on the held-out pairs. Cross-encoder support
# separated right from wrong there, while cosine similarity alone did not, so cosine never decides by itself.
SURE, MAYBE, NEAR = .75, .25, .38
RERANK = 12         # Most requirements per resume that are read by the cross-encoder.
LEVELS = [(3,r"ph\.?\s?d|doctor"),(2,r"master|m\.?\s?tech|m\.?\s?sc|\bmca\b|\bmba\b|\bm\.?e\b|m\.?\s?com"),(1,r"bachelor|b\.?\s?tech|b\.?\s?sc|\bbca\b|\bbba\b|\bb\.?e\b|b\.?\s?com|\bb\.?a\b|undergraduate|graduate|degree"),(0,r"diploma|associate")]
FIELDS = re.compile(r"\b(computer|software|information technology|electronics?|electrical|mechanical|civil|data science|mathematics|statistics|commerce|business|economics|finance|physics|chemistry|biology|design|marketing|law|medicine|artificial intelligence|cyber ?security)\b",re.I)
COMPUTING = {"computer","software","information technology","data science","artificial intelligence","cyber security","cybersecurity"}


def cite(u):
    return dict(section=u["section"],heading=u["heading"],item=u["item"],title=u["title"],part=u["part"],index=u["index"],text=u["text"][:400])


def named(names, units):
    """(state, reason, cited units) from explicit wording, or None."""
    used, claimed, weak = [], [], []
    for u in units:
        hit = next((n for n in names if terms.mentions(n,u["text"]) and not denied(n,u["text"])),None)
        if not hit:
            continue
        if WEAK.search(u["text"]) and u["part"]!="tag":
            weak.append(u)
        elif u["kind"] in structure.WORK:
            used.append(u)
        else:
            claimed.append(u)
    if used:
        best = sorted(used,key=lambda u:(u["part"]!="bullet",u["part"]!="text",-len(u["text"])))
        only = all(u["part"]=="tag" for u in used)
        return "demonstrated","Named as a technology of this entry. Describe how you used it." if only else "Named in described work.",best[:3]
    if claimed:
        return "listed","Named without a description of how you used it.",claimed[:2]
    if weak:
        return "insufficient","The wording shows interest or basic familiarity, not use.",weak[:2]


def implied(names, units):
    """Work with a skill that also shows the requested one."""
    out = []
    for u in units:
        if u["kind"] in structure.WORK and not WEAK.search(u["text"]):
            found = terms.names(u["text"])
            via = next((f for n in names for f in sorted(found) if f in terms.shown_by(n) and not denied(f,u["text"])),None)
            if via:
                out.append((u,via))
    return out


def vectors(texts):
    model = resume_retriever.get_model() if texts else None
    found = resume_retriever.embed_texts(model,texts) if model is not None else None
    return found


def rank(query, units, query_vector, unit_vectors, k=3):
    """Hybrid retrieval: reciprocal rank fusion of BM25 and embedding order. Returns (unit, cosine)."""
    words = bm25(tokens(query),[tokens(u["text"]+" "+(u["title"] or "")) for u in units])
    order = sorted((i for i in range(len(units)) if words[i]>0),key=lambda i:-words[i])
    near = [0.]*len(units)
    score = [0.]*len(units)
    for n,i in enumerate(order[:30],1):
        score[i] += 1/(60+n)
    if query_vector is not None and unit_vectors is not None:
        near = [1-resume_retriever._cosine_distance(query_vector,v) for v in unit_vectors]
        for n,i in enumerate(sorted(range(len(units)),key=lambda i:-near[i])[:30],1):
            score[i] += 1/(60+n)
    best = sorted((i for i in range(len(units)) if score[i]>0),key=lambda i:-score[i])[:k]
    return [(units[i],round(near[i],3),round(words[i],2)) for i in best]


def entailed(query, texts, skill=True):
    """How far each text supports the requirement, from the local cross-encoder. None when it is unavailable."""
    from app.services import technical_grading
    try:
        claim = f"This person has worked with {query}." if skill else f"This person did this: {query}."
        return [p["entailment"] for p in technical_grading._predict([(t,claim) for t in texts])]
    except Exception:
        return None


def rerank(r, ranked):
    """Put the passage that supports the requirement best first. Adds that support as a fourth value."""
    support = entailed(spoken(r).rstrip("."),[u["text"] for u,_,_ in ranked],r["kind"]!="duty") if ranked else None
    if support is None:
        return [(u,c,w,None) for u,c,w in ranked]
    return sorted(((u,c,w,round(s,3)) for (u,c,w),s in zip(ranked,support)),key=lambda x:-x[3])


def spoken(r):
    """What to search for: the skill in words, or the sentence itself."""
    if r["kind"] in ("skill","soft"):
        return " ".join(terms.label(n) for n in r["skills"])
    return r["text"]


def experience(r, content, today):
    items = [i for s in content["sections"] if s["kind"]=="experience" and s["visible"] for i in s["items"]]
    about = r["skills"]
    if about:
        items = [i for i in items if any(terms.mentions(n,t) or terms.names(t)&terms.shown_by(n) for n in about for t in [" . ".join([i["title"],i["text"],*i["bullets"],*i["tags"]])])]
    where = " that names "+terms.label(about[0]) if about else ""
    months, unknown = structure.duration(items,today)
    found = [dict(section=s["id"],heading=s["title"],item=i["id"],title=i["title"],part="dates",index=None,text=structure.headline(i)) for s in content["sections"] for i in s["items"] if i in items][:4]
    said = f"{months//12} year{'s'*(months//12!=1)} {months%12} month{'s'*(months%12!=1)}"
    if not r["years"]:
        return "demonstrated","Entry-level candidates may apply.",[]
    if not items:
        return "missing",f"No dated work experience{where} was found. Internships and projects are not counted as years of employment.",[]
    if months>=r["years"]*12:
        return "demonstrated",f"Dated work experience{where} adds up to {said}.",found
    if unknown:
        return "insufficient",f"Dated experience{where} adds up to {said}, and {unknown} entr{'ies have' if unknown>1 else 'y has'} no readable dates.",found
    return ("insufficient" if months>=r["years"]*9 else "missing"),f"Dated work experience{where} adds up to {said}, below {r['years']:g} years.",found


def education(r, content):
    rows = [(s,i) for s in content["sections"] if s["kind"]=="education" and s["visible"] for i in s["items"]]
    level = lambda t: next((n for n,p in LEVELS if re.search(p,t,re.I)),None)
    wanted = min((n for n,p in LEVELS if re.search(p,r["text"],re.I)),default=1)
    found = [(level(i["title"]+" "+i["subtitle"]+" "+i["text"]),s,i) for s,i in rows]
    fit = [(s,i) for n,s,i in found if n is not None and n>=wanted]
    as_cite = lambda s,i: dict(section=s["id"],heading=s["title"],item=i["id"],title=i["title"],part="title",index=None,text=structure.headline(i)[:400])
    if not fit:
        return ("insufficient","The education section has no recognizable degree level.",[as_cite(s,i) for _,s,i in found[:2]]) if rows else ("missing","No education section was found.",[])
    fields = {f.lower() for f in FIELDS.findall(r["text"])}
    for s,i in fit:
        own = {f.lower() for f in FIELDS.findall(structure.headline(i)+" "+i["text"])}
        if not fields or own&fields or own&COMPUTING and fields&COMPUTING:
            return "demonstrated","The degree level"+(" and field match." if fields else " matches."),[as_cite(s,i)]
    return "insufficient","The degree level matches, but the field differs or is not stated. The employer decides what counts as related.",[as_cite(*fit[0])]


def described(ranked):
    return [x for x in ranked if x[0]["kind"] in structure.WORK and x[0]["part"] in ("bullet","text") and not WEAK.search(x[0]["text"])]


def judge(r, content, units, ranked, today, deep=True):
    """(state, reason, citations) for one requirement."""
    kind = r["kind"]
    if kind=="experience":
        return experience(r,content,today)
    if kind=="education":
        return education(r,content)
    if kind=="eligibility":
        return "insufficient","A resume usually does not show this. Be ready to confirm it.",[]
    if kind=="certification":
        held = [u for u in units if u["kind"]=="certifications"]
        about = [n for n in terms.names(r["text"])]
        fit = [u for u in held if any(n in terms.names(u["text"]) for n in about)] if about else []
        if fit:
            return "demonstrated","A matching certificate is listed.",[cite(u) for u in fit[:2]]
        return ("insufficient","Certificates are listed, but the match could not be confirmed.",[cite(u) for u in held[:2]]) if held else ("missing","No certificate is listed.",[])
    if kind in ("skill","soft"):
        direct = named(r["skills"],units)
        if direct and direct[0]=="demonstrated":
            return direct[0],direct[1],[cite(u) for u in direct[2]]
        via = implied(r["skills"],units)
        if via:
            tool = terms.label(via[0][1])
            if direct and direct[0]=="listed":
                return "related",f"Listed, and your work with {tool} also involves it. Name it in that entry too, if that is accurate.",[cite(via[0][0]),cite(direct[2][0])]
            return "related",f"Your work with {tool} also involves this. The exact name does not appear.",[cite(u) for u,_ in via[:2]]
        if kind=="soft":
            shown = [u for n in r["skills"] for u in units if u["kind"] in structure.WORK and (p:=terms.SHOWN.get(n.replace(" ","_"))) and re.search(p,u["text"],re.I)]
            if shown:
                return "related","Described work suggests this.",[cite(u) for u in shown[:2]]
            if not direct:
                return "insufficient","This is best shown with an example. None was recognized.",[]
        if direct:
            return direct[0],direct[1],[cite(u) for u in direct[2]]
        family = {n for s in r["skills"] for n in terms.IMPLIES.get(s,())}
        # Similar tools are close in meaning but are different skills. Mention them, without credit.
        near = [u for u in units if u["kind"] in structure.WORK and terms.names(u["text"])&(family|{x for f in family for x in terms.shown_by(f)})-set(r["skills"])] if family else []
        if near:
            return "missing","Not found. You have work with a related tool, which is not the same skill.",[cite(near[0])]
        best = next((x for x in rerank(r,described(ranked)) if x[3] is not None and x[3]>=SURE),None) if deep else None
        if best:
            return "insufficient",f"This work may involve {r['text']}, but it does not say so. Name it if that is accurate.",[cite(best[0])]
        return "missing","Not found in this resume.",[]
    # Duties: meaning decides, because there is no single name to look for.
    work = rerank(r,described(ranked)) if deep else [(u,c,w,None) for u,c,w in described(ranked)]
    for u,c,_,support in work:
        if (support or 0)>=SURE or terms.names(r["text"])&terms.names(u["text"]) and c>=NEAR:
            return "related","Described work is close in meaning.",[cite(u)]
    if work and ((work[0][3] or 0)>=MAYBE or work[0][3] is None and max(c for _,c,_,_ in work)>=NEAR):
        return "insufficient","The closest described work only partly supports this.",[cite(work[0][0])]
    return "insufficient","No clearly similar work was recognized. This check misses some paraphrases, so judge it yourself.",[]


def match(content, text, target, requirements, today=None):
    """The whole report. `requirements` are rows with text, kind, importance, skills, years and quote."""
    today = today or date.today()
    units = structure.units(content)
    asked = [spoken(r) for r in requirements]
    found = vectors([u["text"] for u in units]+asked) if units else None
    unit_vectors,ask_vectors = (found[:len(units)],found[len(units):]) if found else (None,None)
    rows, read = [], 0
    for n,r in enumerate(requirements):
        ranked = rank(asked[n],units,ask_vectors[n] if ask_vectors else None,unit_vectors,6) if units else []
        settled = r["kind"] not in ("skill","duty") or r["kind"]=="skill" and (named(r["skills"],units) or implied(r["skills"],units))
        read += not settled
        state,reason,evidence = judge(r,content,units,ranked,today,read<=RERANK)
        rows.append(dict({k:r[k] for k in ("text","kind","importance","skills","years","quote","origin")},state=state,reason=reason,evidence=evidence))
    # Entries ordered by how many requirements they support.
    support = {}
    for r in rows:
        if r["state"] in ("demonstrated","related"):
            for i in {e["item"] for e in r["evidence"]}:
                support.setdefault(i,[]).append(r["text"])
    entries = [dict(section=s["id"],kind=s["kind"],item=i["id"],title=i["title"] or i["subtitle"],supports=support.get(i["id"],[]))
               for s in content["sections"] if s["kind"] in structure.WORK and s["visible"] for i in s["items"]]
    entries.sort(key=lambda e:-len(e["supports"]))
    about = job_text(target.get("title"),target["skills"],target["description"])
    meaning = compute_semantic_score(text,about) if text.strip() and about else None
    return dict(algorithm=ALGORITHM,ats=compute_match_score(text,target["skills"],target["description"]),
        semantic=dict(score=meaning.score,cosine=meaning.cosine_similarity,model=meaning.embedding_model,fallback=meaning.used_fallback,explanation=meaning.explanation) if meaning else None,
        embeddings=bool(found),requirements=rows,counts=counts(rows),
        projects=[e for e in entries if e["kind"]=="projects"],experience=[e for e in entries if e["kind"]!="projects"],improvements=improvements(rows))


def counts(rows):
    out = {}
    for level in ("mandatory","preferred","mentioned"):
        some = [r for r in rows if r["importance"]==level]
        out[level] = dict({s:sum(r["state"]==s for r in some) for s in STATES},total=len(some))
    return out


def strength(rows):
    """Weighted share of requirements with support. Used to order resumes offline, never shown as a score."""
    weights = dict(mandatory=2.,preferred=1.,mentioned=.5)
    total = sum(weights[r["importance"]] for r in rows)
    return sum(weights[r["importance"]]*CREDIT[r["state"]] for r in rows)/total if total else 0.


def improvements(rows):
    out = []
    rank_ = dict(mandatory=0,preferred=1,mentioned=2)
    for r in sorted(rows,key=lambda r:rank_[r["importance"]]):
        if r["kind"] in ("duty","eligibility","experience","education"):
            continue
        if r["state"]=="listed":
            out.append(dict(kind="wording",requirement=r["text"],text=f"Show where you used {r['text']} in a project or role, if you did."))
        elif r["state"]=="related" and r["kind"]=="skill":
            out.append(dict(kind="wording",requirement=r["text"],text=f"Name {r['text']} in the entry that shows it, if that is accurate."))
        elif r["state"]=="missing" and r["kind"] in ("skill","certification"):
            out.append(dict(kind="learning",requirement=r["text"],text=f"{r['text']} is a genuine gap in this resume. Learn and practise it before adding it."))
    return out[:15]


def requirements_for(title, description, skills, experience):
    return job_requirements.extract(title,description,skills,experience)

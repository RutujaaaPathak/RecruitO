"""Finding candidates in two stages, with reasons a recruiter can check.

1. SQL applies consent and the stated filters. Three lists are fused: embedding order, shared skills and full text.
   fused(c) = sum over lists of 1 / (60 + rank of c)
2. The best candidates are compared requirement by requirement with the passages they shared.
   match = .45 coverage + .15 evidence + .20 meaning + .10 role + .10 preferences

An unknown part counts PRIOR (.35). `match` orders candidates for review. It is not a hiring probability, nobody
is rejected by it, and missing information is reported as not shared, not as a missing skill.
"""
from datetime import date, timedelta
import re

from fastapi import HTTPException
from sqlalchemy import cast, func, literal, or_, select, text as sql
from sqlalchemy.dialects.postgresql import ARRAY
import sqlalchemy as sa

from app import models as m
from app.models import discovery_tables, talent_tables as T
from app.services import job_fields as fields, job_index, job_requirements as asked, job_score as scoring, job_search, resume_match, resume_retriever, resume_structure as structure, resume_terms as terms
from app.services.hiring import talent
from app.services.project_index import bm25, tokens

P, I, S = T["profiles"], T["index"], T["passages"]
ALGORITHM = "talent-1"
WEIGHTS = dict(coverage=.45,evidence=.15,meaning=.20,role=.10,preferences=.10)
CREDIT = dict(demonstrated=1.,related=.5,listed=.5,insufficient=.25,not_shared=scoring.PRIOR,not_demonstrated=0.)
PROOF = dict.fromkeys(CREDIT,0.)|dict(demonstrated=1.,related=.4,not_shared=scoring.PRIOR)
STATES = dict(demonstrated="Demonstrated",related="Related evidence",listed="Listed by the candidate",insufficient="Insufficient evidence",not_shared="Information not shared",not_demonstrated="Not demonstrated")
RRF, DEEP, PAGE = 60, 150, 12
EMPTY = dict(role=None,about=None,required=[],preferred=[],modes=[],locations=[],employment=[],experience=None,graduation_from=None,graduation_to=None,available=None,notice=None,budget=None,domains=[],proven=False)
DOMAINS = dict(finance=r"fin-?tech|finance|financial|banking|payments?",healthcare=r"health-?care|health|medical|hospital",ecommerce=r"e-?commerce|online store|retail|shopping",education=r"ed-?tech|education|e-?learning",
    logistics=r"logistics|supply chain|delivery",travel=r"travel|tourism|hotel",gaming=r"gaming|games?",agriculture=r"agri-?tech|agriculture|farming",security=r"cyber-?security|security",social=r"social media|social network|chat app",analytics=r"analytics|dashboards?|reporting")
UNFAIR = [(k,re.compile(p,re.I)) for k,p in dict(
    gender=r"\b(?:(?:only |preferably )?(?:fe)?males?|m[ae]n|wom[ae]n|girls?|boys?|ladies|lady|gentlem[ae]n|gender)\b(?: only| candidates?)?",
    age=r"\b(?:young(?:er)?|old(?:er)?|youthful|(?:below|under|above|over) \d{2}(?: years?(?: old| of age)?)?(?! ?(?:days?|months?|lpa|k|years? (?:of )?exp))|age(?:d)?(?: (?:limit|between|under|below|over))?(?: \d+)?(?:\s*(?:-|to|and)\s*\d+)?)\b",
    marriage_and_family=r"\b(?:un)?married\b|\bsingle (?:candidates?|m[ae]n|wom[ae]n)\b|\bpregnan\w+|\bwithout (?:kids|children)\b",religion=r"\b(?:hindu|muslim|christian|sikh|jain|buddhist|jewish|religio\w+)\b",caste=r"\b(?:brahmin|dalit|caste|obc|general category)\b",
    ethnicity_or_nationality=r"\b(?:race|ethnic\w*|nationality|(?:white|black|asian|indian|american|european) (?:only|candidates?|people|nationals?)|(?:north|south) indians?)\b",disability=r"\b(?:disab\w+|handicap\w*|able-?bodied|physically fit)\b",
    appearance=r"\b(?:good[- ]looking|attractive|beautiful|handsome|fair (?:skin|complexion)|photo(?:graph)?s?|height|weight)\b",orientation=r"\b(?:gay|lesbian|straight|sexual orientation|transgender)\b").items()]


# "Someone who automates releases" describes work and names no role.
CLAUSE = re.compile(r"\b(?:who|that|which|whose)\b",re.I)
ANYBODY = set("a an the any some one someone somebody anyone person people engineer engineers developer developers analyst analysts specialist expert professional candidate candidates i we need want find looking for me us our team".split())


def unfair(text):
    """(text without protected or irrelevant personal criteria, what was found)."""
    found = []
    for name,p in UNFAIR:
        hits = [h[0].strip() for h in p.finditer(text)]
        if hits:
            found.append(dict(kind=name.replace("_"," "),words=list(dict.fromkeys(hits))[:5]))
            text = p.sub("  ",text)
    return text,found


def parse(query, today=None):
    """A sentence as editable filters. Fixed rules only, so the same words always give the same filters."""
    today = today or date.today()
    text,found = unfair(" ".join(query.split()))
    f, notes = {k:(list(v) if isinstance(v,list) else v) for k,v in EMPTY.items()}, []
    for x in found:
        notes.append(dict(kind="rejected",text=f"“{', '.join(x['words'])}” was not used. {x['kind'].capitalize()} is not a hiring criterion in RecruitO."))
    rest = text
    soon = re.search(r"\b(?:available|join(?:ing)?|start(?:ing)?|can (?:join|start))\s+(?:immediately|now|at once|right away)\b|\bimmediate(?:ly)? (?:joiners?|available|joining|start)\b",rest,re.I)
    within = re.search(r"\b(?:available|join(?:ing)?|start(?:ing)?|notice(?: period)?)(?:\s+(?:in|within|under|of|less than|up to|below|at most))*\s+(\d{1,3})\s*(days?|weeks?|months?)\b",rest,re.I)
    if soon:
        f["available"], f["notice"] = today.isoformat(), 0
        rest = rest.replace(soon[0]," ")
    elif within:
        days = int(within[1])*dict(d=1,w=7,m=30)[within[2][0].lower()]
        f["notice"] = min(days,365)
        rest = rest.replace(within[0]," ")
    f["proven"] = bool(re.search(r"\b(?:proven|demonstrated|verified|practical evidence|real projects?|project evidence|hands-on)\b",rest,re.I))
    for name,p in DOMAINS.items():
        hit = re.search(rf"\b(?:{p})\s+(?:projects?|domain|experience|background|apps?|applications?|products?|industry)\b|\b(?:projects?|experience|background|worked) (?:in|on|with)(?: an?| the)? (?:{p})\b",rest,re.I)
        if hit:
            f["domains"].append(name)
            rest = rest.replace(hit[0]," projects ")
    # "Docker preferred" and "good to have: Kafka" are wishes, the other skills are required.
    wished = [s for clause in re.split(r"[,;]|\bbut\b|\bwith\b",rest) if asked.NICE.search(clause) for s,_,_ in terms.find(clause)]
    if not wished:
        tail = re.search(r"\b(?:preferably|ideally|nice to have|good to have|bonus|plus)\b(.*)$",rest,re.I)
        wished = [s for s,_,_ in terms.find(tail[1])] if tail else []
    clause = CLAUSE.search(rest)
    if clause:
        f["about"] = " ".join(re.sub(r"\s+([,.;])",r"\1",text).split())[:300]
    got,more = job_search.parse(re.sub(r"\b(?:candidates?|people|persons?|someone|freshers?|students?|graduates?|talent|profiles?)\b",lambda h: h[0] if re.match("fresher|graduat",h[0],re.I) else " ",rest))
    f.update(role=got["role"],locations=got["locations"],modes=got["modes"],employment=got["employment"],budget=got["salary"],graduation_from=got["graduation"],graduation_to=got["graduation"])
    f["preferred"] = [s for s in dict.fromkeys(wished)]
    f["required"] = [s for s in got["skills"] if s not in f["preferred"]]
    f["experience"] = float(h[1]) if (h:=re.search(r"(\d{1,2})(?:\s*(?:-|–|to)\s*\d{1,2})?\s*\+?\s*(?:years?|yrs?)\b",rest,re.I)) else None if got["experience"]==0 else got["experience"]
    notes += [dict(kind="note",text=n.replace("You did not say","The search does not say")) for n in more]
    if f["role"] and re.fullmatch(r"(?:projects?|experience|preferred|preferably|proven|demonstrated|practical|evidence|available|\W|and|with|skills?)+",f["role"],re.I):
        f["role"] = None
    if clause:
        said = re.findall(r"[\w+#.]+",rest[:clause.start()])
        f["role"] = " ".join(said)[:80] if set(w.lower() for w in said)-ANYBODY and not terms.names(" ".join(said)) else None
    return f,notes


def tidy(f):
    """Filters from the page, in the shared spelling. Unknown keys never get this far."""
    f = dict(EMPTY,**f)
    f["required"] = list(dict.fromkeys(filter(None,(terms.canonical(s) for s in f["required"]))))[:20]
    f["preferred"] = [s for s in dict.fromkeys(filter(None,(terms.canonical(s) for s in f["preferred"]))) if s not in f["required"]][:20]
    f["locations"] = list(dict.fromkeys(p for x in f["locations"] for p in fields.places(x)))
    if f["role"]:
        f["role"],bad = unfair(f["role"])
        f["role"] = " ".join(f["role"].split()) or None
        if bad:
            raise HTTPException(422,"Search by role and skills. Personal characteristics are not used in RecruitO.")
    if f["about"]:
        f["about"] = " ".join(unfair(f["about"])[0].split())[:300] or None
    return f


def describe(f):
    out = [dict(key="role",text="Role: "+f["role"])] if f["role"] else []
    out += [dict(key="about",text=f"Work like: “{f['about']}”")] if f["about"] else []
    out += [dict(key="required",value=s,text="Needs "+terms.label(s)) for s in f["required"]]+[dict(key="preferred",value=s,text="Prefers "+terms.label(s)) for s in f["preferred"]]
    out += [dict(key="domains",value=d,text=d.title()+" projects") for d in f["domains"]]+[dict(key="locations",value=p,text="In "+p.title()) for p in f["locations"]]
    out += [dict(key="modes",value=x,text=fields.MODES[x]) for x in f["modes"]]+[dict(key="employment",value=x,text=fields.EMPLOYMENT[x]) for x in f["employment"]]
    for key,text in dict(experience="At least {:g} years of experience",notice="Notice period up to {} days",available="Available by {}",budget="Pay up to ₹{:,.0f} per month",graduation_from="Graduated in {} or later",graduation_to="Graduated in {} or earlier").items():
        if f[key] is not None:
            out.append(dict(key=key,text=text.format(f[key])))
    if f["proven"]:
        out.append(dict(key="proven",text="Required skills shown in work"))
    return out


def for_job(db, job):
    """(filters, requirement rows, words, embedding) from a listing."""
    if not job_index.ready(db):
        raise HTTPException(503,"Job facts are not available yet.")
    X = discovery_tables["index"]
    if db.scalar(select(X.c.job).where(X.c.job==job.id)) is None:
        job_index.refresh(db,[job.id])
    x = db.execute(select(X).where(X.c.job==job.id)).mappings().one()
    rows = [r for r in x["requirements"] if r["kind"] in ("skill","experience","education","certification")]
    skills = lambda level: [r["skills"][0] for r in rows if r["kind"]=="skill" and r["importance"]==level]
    f = dict(EMPTY,role=" ".join(unfair(job.title)[0].split()) or None,required=skills("mandatory"),preferred=skills("preferred"),modes=[x["mode"]] if x["mode"] else [],locations=x["places"] if x["mode"]!="remote" else [],employment=[x["employment"]] if x["employment"] else [],
        experience=x["years_min"] or None,graduation_from=x["graduation_from"],graduation_to=x["graduation_to"],budget=x["monthly_max"] or None)
    return f,rows,x["document"],x["embedding"]


def rows_for(f):
    """Requirement rows for a search without a listing."""
    make = lambda s,level: dict(text=terms.label(s),kind="skill",importance=level,skills=[s],years=None,quote=None,origin="search")
    out = [make(s,"mandatory") for s in f["required"]]+[make(s,"preferred") for s in f["preferred"]]
    if f["experience"]:
        out.append(dict(text=f"At least {f['experience']:g} years of experience",kind="experience",importance="mandatory",skills=[],years=f["experience"],quote=None,origin="search"))
    return out


def conditions(f):
    """A profile that contradicts a filter is out. One that does not say stays, and is labelled."""
    out, empty = [], lambda c: func.cardinality(c)==0
    text = lambda v: cast(v,ARRAY(sa.Text))
    if f["modes"]:
        out.append(or_(empty(P.c.modes),P.c.modes.overlap(text(f["modes"]))))
    if f["employment"]:
        out.append(or_(empty(P.c.employment),P.c.employment.overlap(text(f["employment"]))))
    if f["locations"]:
        out.append(or_(empty(P.c.locations),P.c.relocate.is_(True),P.c.locations.overlap(text(job_search.region(f["locations"])))))
    if f["graduation_from"]:
        out.append(or_(P.c.graduation.is_(None),P.c.graduation>=f["graduation_from"]))
    if f["graduation_to"]:
        out.append(or_(P.c.graduation.is_(None),P.c.graduation<=f["graduation_to"]))
    if f["notice"] is not None:
        out.append(or_(P.c.notice_days.is_(None),P.c.notice_days<=f["notice"]))
    if f["available"]:
        out.append(or_(P.c.available.is_(None),P.c.available<=date.fromisoformat(str(f["available"]))))
    if f["experience"]:
        out.append(or_(P.c.years.is_(None),P.c.years>=f["experience"]*.75))
    if f["budget"]:
        share = sa.case((P.c.period=="year",P.c.salary_min/12),else_=P.c.salary_min)
        out.append(or_(P.c.salary_min.is_(None),P.c.currency!="INR",P.c.period.is_(None),P.c.period=="hour",share<=f["budget"]))
    return out


def unstated(f, r):
    pairs = (("modes","modes","work mode"),("employment","employment","employment type"),("locations","locations","location"),("notice","notice_days","notice period"),("available","available","availability date"),("experience","years","years of experience"),("budget","salary_min","pay expectation"))
    return [text for a,b,text in pairs if f[a] not in (None,[]) and r[b] in (None,[])]


def spoken(f, words=""):
    return ". ".join(filter(None,(f["role"],", ".join(terms.label(s) for s in [*f["required"],*f["preferred"]])," ".join(f["domains"]),f["about"],words)))


def vector(text):
    model = resume_retriever.get_model() if text.strip() else None
    found = resume_retriever.embed_texts(model,[text]) if model is not None else None
    return found[0] if found else None


def retrieve(db, company, f, meaning, words, most=DEEP, mode="hybrid"):
    """Stage 1. Candidate ids in fused order. Consent is part of every one of these queries."""
    base = talent.source(company,P.c.user_id).where(*conditions(f))
    lists, skills = [], [*f["required"],*f["preferred"]]
    if meaning is not None and mode in ("hybrid","semantic"):
        # An index scan that filters afterwards can run short, so it continues until the limit is met.
        db.execute(sql("set local hnsw.iterative_scan = strict_order"))
        db.execute(sql("set local hnsw.ef_search = 200"))
        lists.append(list(db.scalars(base.where(I.c.embedding.is_not(None)).order_by(I.c.embedding.cosine_distance(meaning)).limit(most))))
    if mode in ("hybrid","keyword"):
        if skills:
            wide = sorted({n for s in skills for n in (s,*terms.shown_by(s))})
            hit = [sa.case((I.c.names.any(s),weight),else_=0) for group,weight in ((f["required"],2),(f["preferred"],1)) for s in group]
            lists.append(list(db.scalars(base.where(I.c.names.overlap(cast(wide,ARRAY(sa.Text)))).order_by(sum(hit,literal(0)).desc(),P.c.user_id).limit(most))))
        terms_ = [t for t in dict.fromkeys(re.findall(r"[a-z0-9][a-z0-9+#.]*[a-z0-9+#]"," ".join(filter(None,(f["role"],*map(terms.label,skills),*f["domains"],f["about"],words[:400]))).lower())) if t not in job_search.FILLER][:40]
        if terms_:
            q = func.to_tsquery("simple"," | ".join("'"+t.replace("'","")+"'" for t in terms_))
            doc = func.to_tsvector(sa.literal_column("'simple'"),I.c.document)
            lists.append(list(db.scalars(base.where(doc.op("@@")(q)).order_by(func.ts_rank_cd(doc,q,1).desc(),P.c.user_id).limit(most))))
    if not lists:
        lists.append(list(db.scalars(base.order_by(I.c.updated.desc(),P.c.user_id).limit(most))))
    fused = {}
    for ids in lists:
        for n,x in enumerate(ids,1):
            fused[x] = fused.get(x,0)+1/(RRF+n)
    return sorted(fused,key=lambda x:(-fused[x],x))[:most]


def judge(row, r, today=None):
    """One requirement against the shared copy: (state, reason, evidence)."""
    content, today = row["content"], today or date.today()
    units = row.setdefault("_units",structure.units(content))
    resume = any(s["id"]!="recruito" for s in content["sections"])
    if r["kind"]=="skill":
        for s in r["skills"]:
            if s in row["evidence"]:
                return "demonstrated",row["evidence"][s]["reason"],[dict(source="RecruitO evidence",label=terms.label(s),text=row["evidence"][s]["reason"])]
        state,reason,cited = resume_match.judge(r,content,units,[],today,False) if units else ("missing","",[])
        where = [dict(source="RecruitO project" if c["section"]=="recruito" else "Shared resume",label=" · ".join(filter(None,(c["heading"],c["title"]))),text=c["text"]) for c in cited]
        if state=="demonstrated":
            return state,"Described in shared work.",where
        via = next((x for s in r["skills"] for x in row["evidence"] if x in terms.shown_by(s)),None)
        if via or state=="related":
            return "related",f"Checked work with {terms.label(via)} also involves it." if via else "Shared work with a related technology also involves it.",where or [dict(source="RecruitO evidence",label=terms.label(via),text=row["evidence"][via]["reason"])]
        said = next((s for s in r["skills"] if s in row["technologies"]),None)
        if state=="listed" or said:
            return "listed","The candidate names it, and nothing shared shows it in use.",where or [dict(source="Public profile",label="Technologies",text=terms.label(said))]
        if state=="insufficient":
            return "insufficient","The shared wording shows interest or basic familiarity.",where
        return ("not_demonstrated","The shared material does not show it.",[]) if units else ("not_shared","The candidate has not shared a resume or projects, so this is unknown.",[])
    if r["kind"]=="experience" and not r["skills"] and row["years"] is not None:
        fits = row["years"]>=(r["years"] or 0)
        return ("listed" if fits else "not_demonstrated"),f"The candidate states {row['years']:g} years of experience.",[dict(source="Public profile",label="Experience",text=f"{row['years']:g} years")]
    if not resume:
        return "not_shared","The candidate has not shared a resume, so this is unknown.",[]
    state,reason,cited = resume_match.judge(r,content,units,[],today,False)
    state = dict(missing="not_demonstrated").get(state,state)
    return state,reason,[dict(source="Shared resume",label=" · ".join(filter(None,(c["heading"],c["title"]))),text=c["text"]) for c in cited]


def preferences(f, r):
    """1 fits, 0 does not, None is unknown."""
    out = {}
    if f["modes"]:
        out["Work mode"] = None if not r["modes"] else float(bool(set(f["modes"])&set(r["modes"])))
    if f["locations"]:
        out["Location"] = 1. if r["relocate"] else None if not r["locations"] else float(fields.near(f["locations"],r["locations"]) or fields.near(r["locations"],f["locations"]))
    if f["employment"]:
        out["Employment type"] = None if not r["employment"] else float(bool(set(f["employment"])&set(r["employment"])))
    if f["budget"]:
        low = fields.monthly(r["salary_min"],r["salary_max"],r["currency"],r["period"])[0]
        out["Pay"] = None if low is None else float(low<=f["budget"])
    if f["available"] or f["notice"] is not None:
        out["Availability"] = None if r["available"] is None and r["notice_days"] is None else 1.
    return out


def score(row, f, rows, meaning, mode="full"):
    """Stage 2 for one candidate."""
    judged = []
    for r in rows:
        state,reason,evidence = judge(row,r)
        judged.append(dict(text=r["text"],kind=r["kind"],importance=r["importance"],skills=r["skills"],state=state,label=STATES[state],reason=reason,evidence=evidence))
    known = preferences(f,row)
    near = scoring.near(scoring.cosine(meaning,row["embedding"]))
    values = dict(coverage=scoring.steady(judged,CREDIT),evidence=scoring.steady(judged,PROOF),meaning=near,role=scoring.titles(row["roles"]+([row["headline"]] if row["headline"] else []),f["role"]) if f["role"] and (row["roles"] or row["headline"]) else None,
        preferences=sum(scoring.PRIOR if v is None else v for v in known.values())/len(known) if known else None)
    total = sum(WEIGHTS[k]*(scoring.PRIOR if v is None else v) for k,v in values.items())
    return dict(score=round(total,4),parts={k:None if v is None else round(v,3) for k,v in values.items()},requirements=judged,preferences=known)


def search(db, c, f, rows=None, words="", meaning=None, page=1, sort="match", size=PAGE):
    """Both stages for one company. Results are computed for each request, so revoked consent applies at once."""
    company = c.company.id
    f = tidy(f)
    rows = rows_for(f) if rows is None else rows
    asked_for = spoken(f,words[:600])
    meaning = vector(asked_for) if meaning is None else meaning
    ids = retrieve(db,company,f,meaning,words)
    found, out = talent.load(db,company,ids), []
    if f["about"] and not rows and not f["role"]:
        # Nothing to judge one by one, so the order of the word and meaning search stands.
        place = {x:n for n,x in enumerate(ids)}
    else:
        place = {}
    floor = f["role"] or f["required"] or f["preferred"] or f["domains"]
    for x in ids:
        if x not in found:
            continue
        r = found[x]
        s = score(r,f,rows,meaning)
        skills = [q for q in s["requirements"] if q["kind"]=="skill" and q["importance"]=="mandatory"]
        if f["proven"] and any(q["state"]!="demonstrated" for q in skills):
            continue
        # A filter list alone is no relation to the words. Require one sign that the profile is about them.
        if floor and not any(q["state"] in ("demonstrated","related","listed") for q in s["requirements"]) and not (s["parts"]["role"] or 0)>=.5 and not (s["parts"]["meaning"] or 0)>=.5:
            continue
        if place and meaning is not None and not s["parts"]["meaning"]:
            continue
        out.append(dict(talent.card(r),match=s,unstated=unstated(f,r)))
    keys = dict(match=lambda x:(place.get(x["id"],0),-x["match"]["score"],x["id"]),recent=lambda x:(-x["updated"].timestamp(),x["id"]),experience=lambda x:(-(x["years"] or -1),x["id"]))
    out.sort(key=keys[sort])
    part = out[(page-1)*size:page*size]
    for x in part:
        x["reasons"] = reasons(x["match"])
    return dict(filters=f,reading=describe(f),algorithm=ALGORITHM,semantic=meaning is not None,total=len(out),page=page,size=size,candidates=part)


def reasons(s):
    by = lambda *states: [r["text"] for r in s["requirements"] if r["state"] in states]
    out = []
    if by("demonstrated"):
        out.append("Shows "+scoring.join(by("demonstrated"))+" in shared work or checks.")
    if by("listed","related"):
        out.append("Lists or has related work in "+scoring.join(by("listed","related"))+".")
    if by("not_shared"):
        out.append("Has not shared enough to judge "+scoring.join(by("not_shared"))+".")
    good = [k.lower() for k,v in s["preferences"].items() if v==1]
    if good:
        out.append("Fits the "+scoring.join(good)+".")
    return out


def explain(db, c, uid, job=None, f=None):
    """Everything behind one match: what is claimed, what is shown, what is open and what to ask."""
    row = talent.one(db,c.company.id,uid)
    if job is not None:
        f,rows,words,meaning = for_job(db,job)
        meaning = meaning if meaning is not None else vector(spoken(f,words[:600]))
    else:
        f = tidy(f or {})
        rows,meaning = rows_for(f),vector(spoken(f))
    s = score(row,tidy(f),rows,meaning)
    return dict(profile=talent.full(row),match=s,reasons=reasons(s),unstated=unstated(f,row),questions=questions(s["requirements"]),algorithm=ALGORITHM,weights=WEIGHTS,
        unresolved=[dict(text=r["text"],state=r["state"],label=r["label"],reason=r["reason"]) for r in s["requirements"] if r["state"] not in ("demonstrated",)],
        note="This order is a review aid. It is not a hiring probability and it does not decide anything.")


def questions(rows):
    """Structured questions. The same requirement state always gives the same question."""
    ask = dict(demonstrated="Walk me through your work with {}. Which decisions were yours, and what would you change now?",related="Your work touches {} indirectly. Where have you used it directly?",
        listed="You list {}. Describe one problem you solved with it, step by step.",insufficient="How far have you worked with {} in practice?",not_shared="What is your experience with {}?",not_demonstrated="Have you worked with {}? If not, how would you approach learning it for this role?")
    out = [dict(topic=r["text"],importance=r["importance"],question=ask[r["state"]].format(r["text"]),look_for="A specific situation, the candidate's own part, and the result.") for r in rows if r["kind"]=="skill"]
    level = dict(mandatory=0,preferred=1,mentioned=2)
    return sorted(out,key=lambda q:level[q["importance"]])[:10]


def compare(db, c, ids, job):
    """Up to four authorized candidates against the same requirements, in the order they were chosen."""
    f,rows,words,meaning = for_job(db,job)
    f = tidy(f)
    meaning = meaning if meaning is not None else vector(spoken(f,words[:600]))
    found = talent.load(db,c.company.id,ids)
    if set(ids)-set(found):
        raise HTTPException(404,"One of these candidates is not available to your company any more.")
    out = []
    for x in ids:
        s = score(found[x],f,rows,meaning)
        out.append(dict(talent.card(found[x]),requirements=s["requirements"],preferences=s["preferences"],unstated=unstated(f,found[x])))
    return dict(job=dict(id=job.id,title=job.title),requirements=[dict(text=r["text"],importance=r["importance"],kind=r["kind"]) for r in rows],candidates=out,
        note="Compare requirement by requirement. “Information not shared” means unknown, not unmet. RecruitO does not name a best candidate.")


# Answers from shared material ------------------------------------------------

SURE = .27          # Cosine that a passage needs without a shared word. Chosen on the development questions of tests/hiring_eval.py.
# Everyday words for parts of a resume. The model places "study" and "Bachelor of Engineering" far apart.
TOPICS = [(re.compile(a,re.I),re.compile(b,re.I)) for a,b in ((r"\b(?:stud(?:y|ied)|education|degree|qualifications?|college|university|graduat\w+)\b",r"\b(?:bachelors?|masters?|degree|diploma|ph\.?d|b\.?\s?tech|m\.?\s?tech|b\.?\s?sc|m\.?\s?sc|b\.?\s?e|bca|mca|mba|university|college|education)\b"),
    (r"\bcertif\w+",r"\bcertif\w+"))]
STOP = set("the a an of in on for to and or with is are was were be been has have had do does did this that these those their they them who what which how when where why any candidate candidates about work worked working experience tell me show give can could would should used use using know knows skill skills much many long".split())


def passages(db, company, uid, question, k=5):
    """Hybrid retrieval over one candidate's shared passages. The consent rule is in the query."""
    rows = [dict(r) for r in db.execute(select(S.c.id,S.c.source,S.c.label,S.c.text,S.c.observed,S.c.embedding).where(S.c.user_id==uid,S.c.user_id.in_(talent.source(company,P.c.user_id))).order_by(S.c.id)).mappings()]
    if not rows:
        return []
    query = [t for t in tokens(question) if t not in STOP]
    words = bm25(query,[tokens(r["label"]+" "+r["text"]) for r in rows])
    ask = vector(question)
    near = [scoring.cosine(ask,r["embedding"]) or 0. for r in rows]
    named = terms.names(question)
    for i,r in enumerate(rows):
        if named&terms.names(r["text"]):
            words[i] += 5
    about = {i for asks,says in TOPICS if asks.search(question) for i,r in enumerate(rows) if says.search(r["label"]+" "+r["text"])}
    for i in about:
        words[i] += 5
    fused = [0.]*len(rows)
    for values in (words,near):
        for n,i in enumerate(sorted((i for i in range(len(rows)) if values[i]>0),key=lambda i:-values[i])[:30],1):
            fused[i] += 1/(RRF+n)
    best = sorted(range(len(rows)),key=lambda i:-fused[i])
    # A shared ordinary word is weak support, so it must be a named skill or also be close in meaning.
    sure = [i for i in best if i in about or near[i]>=SURE or named&terms.names(rows[i]["text"]) or words[i]>0 and near[i]>=.2 or ask is None and words[i]>0]
    if named:
        sure = [i for i in sure if named&terms.names(rows[i]["text"]) or any(terms.names(rows[i]["text"])&terms.shown_by(n) for n in named)]
    return [dict(id=rows[i]["id"],source=rows[i]["source"],label=rows[i]["label"],text=rows[i]["text"],observed=rows[i]["observed"],similarity=round(near[i],3)) for i in sure[:k]]


SOURCES = dict(profile="Public profile",resume="Shared resume",project="RecruitO project",skill="RecruitO evidence")


def answer(db, c, uid, question, job=None):
    """A cited answer from the shared copy, or a plain statement that it does not contain one."""
    row = talent.one(db,c.company.id,uid)
    clean,bad = unfair(question)
    if bad:
        return dict(answer=f"RecruitO does not answer questions about {scoring.join([b['kind'] for b in bad])}. Ask about skills, projects or experience.",sources=[],abstained=True,method="rules",as_of=row["updated"])
    found = passages(db,c.company.id,uid,clean)
    named = sorted(terms.names(clean))
    lines = []
    for s in named[:5]:
        state,reason,_ = judge(row,dict(kind="skill",skills=[s],text=terms.label(s),years=None,importance="mentioned",quote=None))
        lines.append(f"{terms.label(s)}: {STATES[state].lower()}. {reason}")
    sources = [dict(number=n,id=p["id"],source=SOURCES[p["source"]],label=p["label"],text=p["text"],observed=p["observed"]) for n,p in enumerate(found,1)]
    if not sources:
        lines.append("The material this candidate shares does not answer this. That is not evidence against them, so ask them directly.")
    else:
        lines += [f"“{shorten(s['text'])}” [{s['number']}]" for s in sources[:3]]
    if job is not None and named:
        need = {n:r["importance"] for r in for_job(db,job)[1] for n in r["skills"]}
        lines += [f"{job.title} asks for {terms.label(s)} ({need[s]})." for s in named if s in need]
    return dict(answer="\n".join(lines),sources=sources,abstained=not sources,method="extracts",as_of=row["updated"])


def shorten(text, most=280):
    return text if len(text)<=most else text[:most].rsplit(" ",1)[0]+"…"

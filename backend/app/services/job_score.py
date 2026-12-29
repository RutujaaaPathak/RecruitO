"""The recommendation score. Pure arithmetic on facts that are shown to the candidate.

    score = eligibility * sum(weight[p] * value[p]),  with value[p] = PRIOR when p is unknown

Good preferences and a recent date count in full only for a job near the candidate's field.

Every value is in 0..1. The score orders jobs for one candidate. It is not an ATS score, not a
learned model and not a chance of being hired. JOB_RECOMMENDATIONS.md gives every formula.
"""
import numpy as np

from app.services import job_candidate, job_fields, resume_terms as terms

ALGORITHM = "discovery-2"
# Chosen on the development part of tests/discovery_eval.py. The held-out part was not used.
WEIGHTS = dict(coverage=.34,evidence=.12,meaning=.20,role=.12,preferences=.14,freshness=.04,feedback=.04)
LABELS = dict(coverage="Requirements you cover",evidence="Backed by practical work",meaning="Similar to your profile",role="Fits your target role",
              preferences="Fits your preferences",freshness="Recently posted",feedback="Similar to jobs you liked")
# An unknown part counts below average, so leaving information out never helps a listing.
PRIOR = .35
ASKED = dict(mandatory=1.,preferred=.5,mentioned=.25)
HALF_LIFE = 30              # Days after which freshness halves.
LOW, HIGH = .15, .65        # Cosine range of unrelated and closely related texts for this model.
FACTOR = dict(ok=1.,short=.9,blocked=.45)      # A rule that cannot be checked yet costs nothing.
THIN = 1.                   # Requirement weight that PRIOR adds, so one matched skill is not a perfect fit.
TOPIC, NEAR = ("coverage","role","meaning"), .6       # Topical closeness from which preferences count in full.
DIVERSITY, COMPANY, SEEN = .1, .5, .02


def clip(x):
    return max(0.,min(1.,x))


def cosine(a, b):
    if a is None or b is None:
        return None
    a,b = np.asarray(a,float),np.asarray(b,float)
    size = np.linalg.norm(a)*np.linalg.norm(b)
    return float(a@b/size) if size else 0.


def near(value):
    return None if value is None else clip((value-LOW)/(HIGH-LOW))


def coverage(rows, credit=job_candidate.CREDIT):
    """Weighted share of the skill requirements, or None when the listing names no skill."""
    rows = [r for r in rows if r["kind"]=="skill"]
    total = sum(ASKED[r["importance"]] for r in rows)
    return sum(ASKED[r["importance"]]*credit[r["state"]] for r in rows)/total if total else None


PROOF = dict.fromkeys(job_candidate.CREDIT,0.)|dict(proven=1.,shown=.7,partial=.5)     # Listing a skill adds nothing here.


def steady(rows, credit=job_candidate.CREDIT):
    """Coverage pulled towards PRIOR when a listing names few skills."""
    share = coverage(rows,credit)
    total = sum(ASKED[r["importance"]] for r in rows if r["kind"]=="skill")
    return None if share is None else (share*total+PRIOR*THIN)/(total+THIN)


def fit(prefs, f):
    """(value, parts) over the preferences the candidate stated. 1 fits, 0 does not, PRIOR is unknown."""
    parts = {}
    if prefs["modes"]:
        parts["Work mode"] = None if f["mode"] is None else float(f["mode"] in prefs["modes"])
    if prefs["locations"]:
        want = [p for x in prefs["locations"] for p in job_fields.places(x)]
        parts["Location"] = 1. if f["mode"]=="remote" else None if not f["places"] else float(job_fields.near(want,f["places"]))
    if prefs["employment"]:
        parts["Employment type"] = None if f["employment"] is None else float(f["employment"] in prefs["employment"])
    if prefs["salary"]:
        top = f["monthly_max"] if f["monthly_max"] is not None else f["monthly_min"]
        parts["Pay"] = None if top is None else 1. if top>=prefs["salary"] else clip(1-2*(prefs["salary"]-top)/prefs["salary"])
    if not parts:
        return None,{}
    return sum(PRIOR if v is None else v for v in parts.values())/len(parts),parts


def titles(roles, title):
    """Share of the words of a target role in the job title. The best role counts."""
    stop = {"and","of","the","a","for","in","junior","senior","jr","sr","intern","internship","trainee","associate","lead","i","ii"}
    same = dict(developer="engineer",dev="engineer",programmer="engineer",engineering="engineer",frontend="front-end",backend="back-end",analytics="analyst",analysis="analyst",ml="machine",ai="artificial")
    words = lambda t: {same.get(w,w) for w in t.lower().replace("front end","frontend").replace("back end","backend").replace("/"," ").replace(",", " ").split() if w not in stop}
    have = words(title)
    return max((len(words(r)&have)/len(words(r)) for r in roles if words(r)),default=None)


def role(who, f, title, similarity):
    """Words of the title and the skills the target technologies name."""
    direct = titles(who["roles"],title)
    tech = [t for t in who["technologies"] if t]
    share = sum(t in f["skills"] for t in tech)/len(tech) if tech and f["skills"] else None
    known = [v for v in (max(direct,near(similarity) or 0) if direct is not None else None,share) if v is not None]
    return max(known) if known else None


def counted(values, known=True):
    """What each part adds. Pay, place and date must not lift a job from another field, so their advantage over PRIOR
    shrinks with topical closeness. A disadvantage always counts. Nothing shrinks for a candidate without any known field."""
    use = {k:PRIOR if v is None else v for k,v in values.items()}
    if known:
        close = min(1.,sum(WEIGHTS[k]*use[k] for k in TOPIC)/sum(WEIGHTS[k] for k in TOPIC)/NEAR)
        for k in ("preferences","freshness"):
            use[k] = PRIOR+(use[k]-PRIOR)*close if use[k]>PRIOR else use[k]
    return use


def score(who, job, embedding=None, role_similarity=None):
    """Everything about one job for one candidate. `job` has id, company, title, age, views and the index facts."""
    f = job["facts"]
    rows = [job_candidate.judge(who,r) for r in f["requirements"] if r["kind"]=="skill"]
    status,checks = job_candidate.eligibility(who,f)
    known = not job_candidate.empty(who)
    liked,parts = fit(who["prefs"],f)
    values = dict(coverage=steady(rows) if known else None,evidence=steady(rows,PROOF) if known else None,
        meaning=near(cosine(who["vector"],embedding)),role=role(who,f,job["title"],role_similarity),preferences=liked,
        freshness=.5**(max(0,job["age"])/HALF_LIFE),feedback=taste(who["taste"],embedding))
    use = counted(values,known or bool(who["roles"] or who["technologies"]))
    raw = sum(WEIGHTS[k]*v for k,v in use.items())
    factor = FACTOR["blocked" if status=="blocked" else "short" if any(c.get("short") for c in checks) else "ok"]
    return dict(job=job["id"],score=round(raw*factor,4),factor=factor,share=coverage(rows) if known else None,proof=coverage(rows,PROOF) if known else None,values={k:None if v is None else round(v,4) for k,v in values.items()},counted={k:round(v,4) for k,v in use.items()},
        eligible=status,checks=checks,preferences=parts,rows=rows)


def taste(centres, embedding):
    """Closeness to liked jobs minus closeness to disliked ones, around a neutral .5. None without feedback."""
    if centres is None or embedding is None:
        return None
    good,bad = (cosine(c,embedding) if c is not None else None for c in centres)
    return clip(.5+((good if good is not None else .3)-(bad if bad is not None else .3)))


def diversify(items, vectors, most=None, share=DIVERSITY):
    """Maximal marginal relevance. Each pick pays for being close to earlier picks or from the same company, and a little for being seen before."""
    pool, out = sorted(items,key=lambda i:(-i["score"],-i["job"])),[]
    if not pool:
        return []
    width = next((len(v) for v in vectors.values() if v is not None),1)
    unit = np.array([vectors[i["job"]] if vectors.get(i["job"]) is not None else np.zeros(width) for i in pool],float)
    size = np.linalg.norm(unit,axis=1,keepdims=True)
    close = np.clip((np.divide(unit,size,out=np.zeros_like(unit),where=size>0)@np.divide(unit,size,out=np.zeros_like(unit),where=size>0).T-.5)*2,0,1)
    place = {i["job"]:n for n,i in enumerate(pool)}
    worst = dict.fromkeys(place,0.)
    while pool and (most is None or len(out)<most):
        best = max(pool,key=lambda i:((1-share)*(i["score"]-SEEN*min(3,i.get("views",0)))-share*worst[i["job"]],-i["job"]))
        pool.remove(best)
        out.append(best)
        if most is None and len(out)>=60:       # Beyond the first pages plain score order is enough.
            break
        for i in pool:
            worst[i["job"]] = max(worst[i["job"]],float(close[place[best["job"]],place[i["job"]]]),COMPANY if i["company"]==best["company"] else 0.)
    return out+pool


def reasons(who, result, job):
    """Plain sentences for the parts that helped, strongest first. Only facts that were computed above."""
    f,v,rows = job["facts"],result["values"],result["rows"]
    out = []
    shown = [r for r in rows if r["state"] in job_candidate.KNOWN]
    if shown:
        out.append((WEIGHTS["coverage"]*(v["coverage"] or 0)+WEIGHTS["evidence"]*(v["evidence"] or 0),f"You have shown {join([r['text'] for r in shown])}, which it asks for."))
    listed = [r for r in rows if r["state"] in ("listed","related")]
    if listed and len(shown)<3:
        out.append((WEIGHTS["coverage"]*(v["coverage"] or 0)*.6,f"You list or have related work in {join([r['text'] for r in listed])}."))
    if (v["role"] or 0)>=.5 and who["roles"]:
        out.append((WEIGHTS["role"]*v["role"],f"It fits your target role, {who['roles'][0]}."))
    good = [k.lower() for k,x in result["preferences"].items() if x==1.]
    if good:
        out.append((WEIGHTS["preferences"]*(v["preferences"] or 0),f"It fits your preferred {join(good)}."))
    if (v["meaning"] or 0)>=.55:
        out.append((WEIGHTS["meaning"]*v["meaning"]*.8,"The description is close in meaning to your profile."))
    if (v["feedback"] or 0)>=.65:
        out.append((WEIGHTS["feedback"]*v["feedback"],"It resembles jobs you liked, saved or applied to."))
    if job["age"]<=7:
        out.append((WEIGHTS["freshness"],"It was posted in the last week."))
    out = [t for _,t in sorted(out,key=lambda x:-x[0])]
    return out[:4] or ["RecruitO knows little about you or this listing, so it is shown because it is open and recent."]


def join(names):
    names = list(dict.fromkeys(names))
    rest = len(names)-4
    names = names[:4]
    return ", ".join(names)+f" and {rest} more" if rest>0 else " and ".join(filter(None,(", ".join(names[:-1]),names[-1])))

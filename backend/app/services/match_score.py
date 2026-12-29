"""The two numbers a candidate and an employer see for one resume and one job.

    skills match   weighted share of the skills the job asks for that the resume names (the ATS score)
    meaning        how closely the resume reads like the job (semantic_matcher)

    skills match = 100 * sum(weight * credit) / sum(weight)

    weight   listed or required 1, preferred 1/2, only mentioned 1/4. Soft skills count half of that.
    credit   named in any known spelling 1, shown by a related tool or only being learned 1/2, otherwise 0

A job that asks for no recognizable skill has no skills match. That is None, not 0. Neither number is a
probability of being hired.
"""
import re

from app.services import job_requirements, resume_terms as terms

ALGORITHM = "skills-2"
WEIGHT = dict(mandatory=1.,preferred=.5,mentioned=.25)
CREDIT = dict(found=1.,related=.5,learning=.5,missing=0.)
SHORT = 40          # Words below which a description says too little on its own.
# "Learning" is weak wording, "machine learning" is a skill.
WEAK = re.compile(r"\b(?:currently learning|(?<!machine )(?<!deep )(?<!reinforcement )(?<!transfer )(?<!supervised )(?<!federated )(?<!e-)learning(?! (?:platform|management|app|system|rate|model|algorithm|resource|portal))|studying|interested in|interest in|eager to|want to learn|plan(?:ning)? to|basic(?: knowledge| understanding)?|beginner|familiar(?:ity)? with|exposure to|aware(?:ness)? of|introductory|coursework)\b",re.I)
DENIED = re.compile(r"\b(?:no|not|never|without|lack(?:ing)?)\b(?: \w+){0,4}$",re.I)


def denied(name, text):
    """"No experience with Kafka" names Kafka but does not support it."""
    spots = [a for n,a,_ in terms.find(text) if n==name] or [m.start() for m in terms.literal(name).finditer(text)]
    return bool(spots) and all(DENIED.search(text[:a].rstrip()) for a in spots)


def lines(text):
    return [s for line in (text or "").splitlines() if (s:=line.strip(" \t•●▪◦*·-"))]


def listing(line):
    """True for a bare list such as "Skills: Python, SQL, Docker"."""
    parts = [p for p in re.split(r"[,;|•·/]",line.split(":",1)[-1]) if p.strip()]
    return len(parts)>=3 and sum(len(p.split()) for p in parts)/len(parts)<=2.5


def look(name, rows):
    """(state, line) for one canonical skill. Described use wins over a list, and that over weak wording."""
    weak = listed = None
    for row in rows:
        if terms.mentions(name,row) and not denied(name,row):
            if WEAK.search(row):
                weak = weak or row
            elif listing(row) or len(row.split())<=3:
                listed = listed or row
            else:
                return "found",row
    if listed:
        return "found",listed
    if weak:
        return "learning",weak
    for row in rows:
        if not WEAK.search(row):
            via = next((v for v in sorted(terms.names(row)&terms.shown_by(name)) if not denied(v,row)),None)
            if via:
                return "related",row,terms.label(via)
    return "missing",None


def has(name, text):
    return look(terms.canonical(name),lines(text))[0]=="found"


def asked(skills, description):
    """Every skill the job asks for, the listed ones first."""
    rows = job_requirements.extract("",description or "",skills or [])
    return [r for r in rows if r["kind"] in ("skill","soft")]


def report(resume, skills, description):
    """The skills match with everything it was made from."""
    rows, out = lines(resume), []
    # The employer's own words for a listed skill, such as GitHub for what is matched as Git.
    said = {terms.canonical(s):" ".join(str(s).split()) for s in skills or []}
    def name(r):
        own = said.get(r["skills"][0]) if r["origin"]=="listed" else None
        return own if own and own.lower()!=r["text"].lower() else r["text"]
    for r in asked(skills,description):
        state,line,*via = max((look(n,rows) for n in r["skills"]),key=lambda x:CREDIT[x[0]])
        out.append(dict(name=name(r),importance=r["importance"],soft=r["kind"]=="soft",state=state,line=line and line[:200],listed=state=="found" and (listing(line) or len(line.split())<=3),via=via[0] if via else None))
    weight = lambda r: WEIGHT[r["importance"]]*(.5 if r["soft"] else 1.)
    total = sum(map(weight,out))
    score = round(100*sum(weight(r)*CREDIT[r["state"]] for r in out)/total) if total else None
    return dict(score=score if rows else 0,skills=out)


def job_text(title, skills, description):
    """What to compare by meaning. A very short description is completed with the title and skills.

    Without any description there is nothing to compare, and a title alone would only give a misleading low score.
    """
    description = (description or "").strip()
    if not description or len(description.split())>=SHORT:
        return description
    named = ", ".join(str(s) for s in skills or [])
    return "\n".join(p for p in ((title or "").strip(),"Work with "+named if named else "",description) if p)

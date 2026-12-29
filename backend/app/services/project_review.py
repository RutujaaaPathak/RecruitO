"""Rubric checks for milestone submissions. Pure functions, no AI and no database.

A requirement about code needs code. A requirement about a decision needs a specific
written answer. Clicking "completed" never enters this module.
"""
import re

from app.services import code_analysis
from app.services.capabilities import CAPABILITIES, LEVELS, label, phrase

EXTENSIONS = {"python":"py","javascript":"js","typescript":"ts","java":"java","sql":"sql"}
# Statements that say the work is not done must not count as doing it.
UNDONE = re.compile(r"\b(have|has|did|do|does|was|were|is|am|are)(n'?t| not)\b(?! only)|\bnot (yet|done|implemented|started|finished)\b|\btodo\b|\bto do\b"
                    r"|\b(will|plan to|going to|need to|want to|would) (add|do|implement|handle|write|build|create|test)\b|\bskipped\b",re.I)
SERIOUS = {"secret","sql_injection","dynamic_code","possible_leakage"}
STATUS = {"submitted":"Submitted","reviewing":"Under review","demonstrated":"Requirements demonstrated","partial":"Partially demonstrated",
          "needs_improvement":"Needs improvement","insufficient":"Insufficient evidence"}


LINKING = set("a an the and or but if so that which who when while to of in on at by for from with without as than then it its this these those is are was were be been has have had "
              "do does did not no can could should would will may i we they my our their one each every all any only after before because into".split())


def words(text):
    return re.findall(r"[a-z0-9@+#]+",text.lower())


def sentences(text):
    """Usable statements: specific enough, not a keyword list, and not about unfinished work."""
    keep = []
    for s in re.split(r"(?<=[.!?])\s+|\n+",text or ""):
        w = words(s)
        if len(w)>=6 and len(set(w))>=.6*len(w) and s.count(",")<=len(w)/3 and sum(x in LINKING for x in w)>=.2*len(w) and not UNDONE.search(s):
            keep.append(s.strip())
    return keep


def written(text, groups):
    """How many of the expected ideas the account covers, and the sentence that does it best."""
    rows = sentences(text)
    def hit(sentence, group):
        w = set(words(sentence))
        return any(t in w or any(len(t)>3 and x.startswith(t) for x in w) for t in group)
    covered = [any(hit(s,g) for s in rows) for g in groups]
    best = max(rows,key=lambda s:sum(hit(s,g) for g in groups),default=None)
    used = sum(len(words(s)) for s in rows if any(hit(s,g) for g in groups))
    return sum(covered) if used>=10 else 0, best if any(covered) else None


def snippet_facts(code, language):
    """Capabilities shown by a pasted snippet."""
    if not (code or "").strip():
        return [], []
    data = code_analysis.analyze_file("submission."+EXTENSIONS.get(language,"py"),code.encode())
    return data["findings"], data["issues"]


def review(stage, content, evidence=(), issues=()):
    """Compare one submission with the stage rubric.

    evidence: repository findings the candidate may use, each with capability, level, path, start, commit, attribution.
    """
    snippet, problems = snippet_facts(content.get("snippet"),content.get("language","python"))
    text = "\n".join(filter(None,(content.get(k) for k in ("explanation","documentation","results"))))
    results, used = [], []
    for q in stage["requirements"]:
        found, state, reason, cited = None, "missing", "", None
        code = [dict(e,source="repository") for e in evidence if e["capability"] in q["code"]]
        code += [dict(e,source="snippet") for e in snippet if e["capability"] in q["code"]]
        if code:
            rank = {"candidate":2,"sole":1}
            found = max(code,key=lambda e:(e["level"],rank.get(e.get("attribution"),0),e["source"]=="repository"))
        covered,quote = written(text,q["terms"])
        whole = covered==len(q["terms"])
        if q["code"]:
            names = " or ".join(phrase(label(c)) for c in q["code"][:3])
            if found and found["level"]>=5:
                state, reason = "demonstrated", found["note"]
                if found["source"]=="repository" and found.get("attribution")=="unknown":
                    state, reason = "partial", found["note"]+" It is not established that you wrote it. Explain it in your own words or in the viva."
            elif found and found["level"]==4:
                state, reason = "partial", f"{found['note']} The rubric expects a fuller implementation."
            elif covered:
                state, reason = "partial", f"You describe it, but no code showing {names} was found."
            else:
                reason = f"No code showing {names} was found." + (f" It is only {LEVELS[found['level']].lower()}." if found else "")
        elif whole:
            state, reason = "demonstrated", "Your explanation covers this."
        elif covered:
            state = "partial"
            absent = next((g for g in q["terms"] if not any(written(text,[g])[:1])),q["terms"][-1])
            reason = f"Be more specific. Mention, for example, the {absent[0]}."
        else:
            reason = "Your explanation does not address this yet."
        if found:
            cited = {k:found.get(k) for k in ("source","path","start","end","commit","attribution","capability")}
            used.append(found.get("path"))
        results.append(dict(id=q["id"],text=q["text"],state=state,reason=reason,evidence=cited,
                            quote=quote if not q["code"] and state!="missing" else None))
    relevant = [dict(i,source="snippet") for i in problems]+[dict(i,source="repository") for i in issues if i["path"] in used]
    states = [r["state"] for r in results]
    if len(words(text))<12 and not any(r["evidence"] for r in results):
        status = "insufficient"
    elif any(i["kind"] in SERIOUS for i in relevant):
        status = "needs_improvement"
    elif all(s=="demonstrated" for s in states):
        status = "demonstrated"
    elif any(s!="missing" for s in states):
        status = "partial"
    else:
        status = "needs_improvement"
    todo = [r for r in results if r["state"]!="demonstrated"]
    skills = list(dict.fromkeys(s for q,r in zip(stage["requirements"],results) if r["state"]!="demonstrated" for c in q["code"] for s in CAPABILITIES[c][1]))
    return dict(status=status,requirements=results,mistakes=relevant[:8],skills=skills[:4],
        next=[f"{r['text']}. {r['reason']}" for r in todo[:4]] or ["Move on to the next milestone, or strengthen this one with tests."],
        method="Rubric checks on your text and static code analysis. Nothing was executed.",ai=None)

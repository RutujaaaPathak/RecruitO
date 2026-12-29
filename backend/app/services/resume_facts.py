"""The rule that new wording may not say more than its sources.

`problems(new, sources)` lists every number, skill, name, contribution level or outcome in the
new text that no source contains. Automatic suggestions with problems are dropped. A candidate's
own edit is kept, and the same list is shown as a warning.
"""
import re

from app.services import resume_terms as terms

WORDS = {w:n for n,w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}
AMOUNT = re.compile(r"\b(?:dozens?|hundreds?|thousands?|millions?|billions?|lakhs?|crores?|half|double[ds]?|triple[ds]?|twice|thrice|percent|percentage)\b",re.I)
# Words that raise the level of contribution or claim an outcome. Each needs the same idea in a source.
CLAIMS = [("a leadership role",r"\b(?:led|lead|leading|managed|managing|headed|directed|supervised|oversaw|spearheaded|mentored|owned)\b"),
    ("sole authorship",r"\b(?:single-?handedly|independently|sole(?:ly)?|from scratch|end-to-end|architected)\b"),
    ("deployment or live use",r"\b(?:deploy(?:ed|ing|ment)?|production|launched|released|shipped|went live|live)\b"),
    ("users or customers",r"\b(?:users?|customers?|clients?|downloads?)\b"),
    ("a measured improvement",r"\b(?:increas(?:ed|ing|e)|decreas(?:ed|ing|e)|reduc(?:ed|ing|tion)|improv(?:ed|ing|ement)|boost(?:ed|ing)|cut|sav(?:ed|ing)|accelerat(?:ed|ing)|optimi[sz](?:ed|ing|ation)|faster|higher accuracy|outperform\w*)\b"),
    ("a certificate or award",r"\b(?:certified|certification|award(?:ed)?|won|winner|prize|patent(?:ed)?|published)\b"),
    ("a proficiency level",r"\b(?:expert(?:ise)?|advanced|master(?:y|ed)|senior|proficient|extensive|deep knowledge|seasoned|specialist)\b"),
    ("scale or quality",r"\b(?:scalable|high-performance|enterprise|robust|large-scale|world-class|cutting-edge|industry-leading|state-of-the-art|secure|reliable|efficient)\b"),
    ("professional experience",r"\b(?:years?|experienced|professional experience)\b")]
CLAIMS = [(n,re.compile(p,re.I)) for n,p in CLAIMS]
COMMON = set("a an the and or of for to in on at by with from into using used via as is are was were that which this i my".split())


def numbers(text):
    found = {f"{float(n.replace(',','')):g}" for n in re.findall(r"\d+(?:,\d{2,3})*(?:\.\d+)?",text)}
    return found|{str(WORDS[w]) for w in re.findall(r"[a-z]+",text.lower()) if w in WORDS and w!="one"}


def names(text):
    """Capitalized words that are not only sentence starts."""
    out = set()
    for sentence in re.split(r"(?<=[.!?:;])\s+|\n+",text):
        for n,m in enumerate(re.finditer(r"[A-Za-z][\w+#'’-]*(?:\.\w+)*",sentence)):
            w = m[0]
            if (n or re.search(r"[A-Z]",w[1:])) and re.search(r"[A-Z]",w):
                out.add(re.sub(r"['’]s$","",w).lower())
    return out


def stem(word):
    return re.sub(r"(?:ing|ed|es|s|ment|ion|ions|e)$","",word) if len(word)>4 else word


def problems(new, sources):
    source = "\n".join(s for s in sources if s)
    low = source.lower()
    out = []
    extra = numbers(new)-numbers(source)
    if extra:
        out.append("a number that no source contains ("+", ".join(sorted(extra))+")")
    for m in dict.fromkeys(x.lower() for x in AMOUNT.findall(new)):
        if m.rstrip("sd") not in low:
            out.append(f"an amount that no source contains ({m})")
    known = terms.names(source)
    added = {n for n in terms.names(new) if n not in known}
    if added:
        out.append("skills that no source names ("+", ".join(sorted(terms.label(n) for n in added))+")")
    plain = set(re.findall(r"[a-z][\w+#'’-]*(?:\.\w+)*",low))
    spelled = {w for n in terms.names(new) for w in re.findall(r"[\w+#.'-]+",(terms.label(n)+" "+n).lower())}
    odd = {w for w in names(new) if w not in plain and w not in COMMON and w not in spelled and w.rstrip("s") not in plain}
    if odd:
        out.append("names that no source contains ("+", ".join(sorted(odd))+")")
    for label,pattern in CLAIMS:
        lost = {m.lower() for m in pattern.findall(new)}
        if lost and not pattern.search(source):
            out.append(f"{label} ({', '.join(sorted(lost))})")
        elif lost and label in ("a measured improvement","a leadership role","deployment or live use","a certificate or award","scale or quality","a proficiency level"):
            stems = {stem(m.lower()) for m in pattern.findall(source)}
            if not {stem(x) for x in lost}<=stems:
                out.append(f"{label} ({', '.join(sorted(x for x in lost if stem(x) not in stems))})")
    return out

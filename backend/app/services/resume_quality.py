"""General resume checks. Each is met, unmet or not assessed, and points at the words behind it.

There is deliberately no overall score, and nothing here depends on a job.
"""
from collections import Counter
import re

from app.services import resume_structure as structure, resume_terms as terms
from app.services.resume_facts import AMOUNT

ALGORITHM = "quality-1"
VERBS = set("""achieved adapted added administered analyzed analysed applied arranged assembled assessed assisted audited authored automated balanced benchmarked built calculated
calibrated captured catalogued centralized championed clarified cleaned coached coded collaborated collected combined compared compiled completed composed computed conducted configured
consolidated constructed containerized converted coordinated created curated customized cut debugged decreased defined delivered demonstrated deployed derived designed detected determined
developed devised diagnosed directed documented drafted drove edited eliminated enabled engineered enhanced ensured established estimated evaluated examined executed expanded experimented
explained explored extended extracted facilitated fixed forecast formatted formulated founded gathered generated guided handled headed identified implemented improved increased indexed
initiated inspected installed integrated interpreted interviewed introduced investigated launched led logged maintained managed mapped measured mentored merged migrated modeled modelled
moderated modernized modularized monitored negotiated normalized operated optimized optimised orchestrated organized organised overhauled packaged parsed partnered performed piloted planned
prepared presented prioritized processed produced profiled programmed proposed prototyped provided published queried ran rebuilt recommended redesigned reduced refactored refined released
removed reorganized replaced reported represented researched resolved restructured reviewed revised rewrote saved scaled scheduled scraped scripted secured segmented selected set shipped
simplified simulated solved sourced specified spearheaded standardized streamlined structured studied summarized supervised supported taught tested tracked trained transformed translated
troubleshot tuned unified updated upgraded used validated verified visualized volunteered won wrote""".split())
WEAK = re.compile(r"^(?:was |were |i was |i |we )?(?:responsible for|worked on|worked with|worked in|working on|helped(?: with| in| to)?|involved in|participated in|assisted(?: with| in)?|duties included|tasked with|in charge of|part of|handled|did|made|learned|gained|got)\b",re.I)
MEASURE = re.compile(r"\d|"+AMOUNT.pattern,re.I)
PASSIVE = re.compile(r"\b(?:was|were|been|being|is|are) (?:\w+ly )?(?:\w{3,}ed|built|made|done|given|written|taken)\b",re.I)
SPELLING = dict(recieve="receive",recieved="received",seperate="separate",acheive="achieve",acheived="achieved",developement="development",enviroment="environment",managment="management",
    experiance="experience",knowlege="knowledge",proffesional="professional",succesful="successful",succesfully="successfully",implimented="implemented",occured="occurred",definately="definitely",
    responsiblity="responsibility",responsibilites="responsibilities",langauge="language",langauges="languages",maintainance="maintenance",collage="college",algorithim="algorithm",
    databse="database",intergrated="integrated",accross="across",wich="which",teh="the",untill="until",begining="beginning",commited="committed",refered="referred",perfomance="performance",
    excellant="excellent",independant="independent",calender="calendar",sucess="success",comunication="communication",techincal="technical",certifcate="certificate")
BOAST = re.compile(r"\b(?:expert(?:ise)?|guru|ninja|rockstar|world-class|best[- ]in[- ]class|unparalleled|exceptional|outstanding|100%|flawless|perfect|master of|unmatched)\b",re.I)
FILLER = re.compile(r"\b(?:hard[- ]?working|go-getter|team player|self[- ]?motivated|detail[- ]oriented|results?[- ]driven|think outside the box|synergy|dynamic|passionate|quick learner|fast learner)\b",re.I)


def bullets(content, kinds=structure.WORK):
    return [u for u in structure.units(content) if u["kind"] in kinds and (u["part"]=="bullet" or u["part"]=="text" and len(u["text"].split())>3)]


def at(u, tip):
    return dict(section=u["section"],item=u["item"],part=u["part"],index=u["index"],where=" · ".join(filter(None,(u["heading"],u["title"]))),excerpt=u["text"][:300],tip=tip)


def check(key, text, found, detail="", total=None):
    """`found` lists the problems. None means it could not be assessed."""
    return dict(key=key,text=text,state="unknown" if found is None else "unmet" if found else "met",detail=detail,findings=(found or [])[:12],total=total)


def note(where, tip, excerpt=""):
    return dict(section=None,item=None,part=None,index=None,where=where,excerpt=excerpt,tip=tip)


def contact(content):
    c = content["contact"]
    lost = [note("Contact details",f"Add your {n}.") for n,v in (("name",c["name"]),("email address",c["email"]),("phone number",c["phone"]),("location",c["location"])) if not v]
    odd = [note("Contact details","Check this email address.",c["email"])] if c["email"] and not re.fullmatch(structure.EMAIL.pattern,c["email"]) else []
    links = [] if c["links"] else [note("Contact details","Add a professional link, such as GitHub, LinkedIn or a portfolio, if you have one.")]
    return [check("contact_complete","Name, email, phone and location are present",lost),check("contact_valid","The email address is readable",odd if c["email"] else None),
            check("contact_links","A professional link is present",links)]


def sections(content):
    have = {s["kind"] for s in content["sections"] if s["visible"] and any(i["title"] or i["text"] or i["bullets"] or i["tags"] for i in s["items"])}
    need = [note(structure.KINDS[k],f"Add a {structure.KINDS[k].lower()} section.") for k in ("education","skills") if k not in have]
    if not have&{"experience","internships","projects"}:
        need.append(note("Work evidence","Add work experience, an internship or a project."))
    summary = [] if "summary" in have else [note("Summary","Add two or three sentences on what you do and the role you want.")]
    empty = [note(s["title"] or structure.KINDS[s["kind"]],"This section has no content. Fill it in or remove it.") for s in content["sections"] if s["visible"] and s["kind"] not in have]
    return [check("sections_core","Education, skills and work evidence are present",need),check("sections_summary","A summary is present",summary),check("sections_empty","No section is empty",empty)]


def summary(content):
    text = " ".join(u["text"] for u in structure.units(content) if u["kind"]=="summary")
    if not text:
        return [check("summary_length","The summary is two to five sentences",None),check("summary_specific","The summary names concrete skills or work",None)]
    size = len(text.split())
    long = [note("Summary",f"It has {size} words. About 25 to 80 are easier to read.",text[:200])] if not 15<=size<=90 else []
    vague = [note("Summary","Name the tools or kind of work you know.",text[:200])] if not terms.names(text) else []
    vague += [note("Summary","Replace general praise with something you did.",m[0]) for m in FILLER.finditer(text)][:3]
    return [check("summary_length","The summary is two to five sentences",long),check("summary_specific","The summary names concrete skills or work",vague)]


def writing(content):
    rows = bullets(content)
    if not rows:
        return [check(k,t,None) for k,t in (("bullet_verb","Bullets start with an action verb"),("bullet_weak","Bullets say what you did"),("bullet_length","Bullets are a readable length"),("bullet_result","Some bullets state a result"))]
    first = lambda u: re.sub(r"[^a-z]","",u["text"].lower().split()[0]) if u["text"].split() else ""
    points = [u for u in rows if u["part"]=="bullet"]
    weak = [at(u,"Say what you did yourself, for example what you built, tested or decided.") for u in points if WEAK.search(u["text"])]
    # Gerunds and present tense are style choices. Only a missing verb is a finding.
    verbs = [at(u,"Start with the action you took.") for u in points if not WEAK.search(u["text"]) and first(u) not in VERBS and not first(u).endswith("ing") and first(u)+"ed" not in VERBS and first(u)+"d" not in VERBS]
    size = [at(u,"Split or shorten this." if len(u["text"].split())>35 else "Add what it was for and how you did it.") for u in points if not 5<=len(u["text"].split())<=35]
    measured = [u for u in rows if MEASURE.search(re.sub(r"\b(?:19|20)\d{2}\b","",u["text"]))]
    entries = {u["item"]:u for u in rows}
    none = [at(u,"If you know a result, such as a count, a time or a score, add it. Leave it out if you do not.") for i,u in entries.items() if i not in {m["item"] for m in measured}]
    return [check("bullet_verb","Bullets start with an action verb",verbs if points else None,total=len(points)),check("bullet_weak","Bullets say what you did",weak if points else None,total=len(points)),
            check("bullet_length","Bullets are a readable length",size if points else None,total=len(points)),check("bullet_result","Every entry states a measurable result",none,f"{len(measured)} of {len(rows)} statements contain a number or amount.",len(entries))]


def repeated(content):
    rows = [u for u in structure.units(content) if u["part"] in ("bullet","text") and len(u["text"].split())>=4]
    bags = [set(w for w in structure.words(u["text"]) if len(w)>2) for u in rows]
    same = []
    for n,(u,a) in enumerate(zip(rows,bags)):
        other = next((rows[k] for k in range(n) if a and bags[k] and len(a&bags[k])/len(a|bags[k])>=.75),None)
        if other:
            same.append(at(u,f"This repeats a statement in {other['title'] or other['heading']}."))
    starts = Counter(u["text"].split()[0].lower() for u in rows if u["part"]=="bullet")
    often = [note("Bullets",f"{n} bullets start with this word. Vary it where another verb is accurate.",w) for w,n in starts.items() if n>=4]
    tags = [t.lower() for s in content["sections"] if s["kind"]=="skills" and s["visible"] for i in s["items"] for t in i["tags"]]
    twice = [note("Skills","This skill is listed more than once.",terms.label(k)) for k,n in Counter(map(terms.canonical,tags)).items() if n>1]
    return [check("repeat_statements","No statement is repeated",same),check("repeat_words","Opening verbs vary",often),check("repeat_skills","No skill is listed twice",twice)]


def projects(content):
    rows = [(s,i) for s in content["sections"] if s["kind"]=="projects" and s["visible"] for i in s["items"]]
    if not rows:
        return [check("project_detail","Each project says what it does and what you built",None),check("project_stack","Each project names its technologies",None),check("project_link","Projects have a link",None)]
    spot = lambda s,i,tip: dict(section=s["id"],item=i["id"],part="title",index=None,where=s["title"],excerpt=i["title"],tip=tip)
    thin = [spot(s,i,"Add the problem, what you built and what came out of it.") for s,i in rows if len((i["text"]+" "+" ".join(i["bullets"])).split())<15]
    bare = [spot(s,i,"Name the technologies you used.") for s,i in rows if not i["tags"] and not terms.names(" ".join([i["title"],i["text"],*i["bullets"]]))]
    link = [spot(s,i,"Add a repository or demo link if it can be shared.") for s,i in rows if not i["link"] and not structure.LINK.search(" ".join([i["text"],*i["bullets"]]))]
    return [check("project_detail","Each project says what it does and what you built",thin,total=len(rows)),check("project_stack","Each project names its technologies",bare,total=len(rows)),check("project_link","Projects have a link",link,total=len(rows))]


def dates(content):
    rows = [(s,i) for s in content["sections"] if s["kind"] in ("experience","internships") and s["visible"] for i in s["items"]]
    if not rows:
        return [check("dates","Work entries have readable dates",None)]
    from datetime import date
    bad = [dict(section=s["id"],item=i["id"],part="dates",index=None,where=s["title"],excerpt=structure.headline(i)[:200],tip="Add a start and end month and year.") for s,i in rows if structure.duration([i],date.today())[1]]
    return [check("dates","Work entries have readable dates",bad,total=len(rows))]


def language(content):
    rows = [u for u in structure.units(content) if u["part"] in ("bullet","text")]
    found = []
    for u in rows:
        t = u["text"]
        for m in re.finditer(r"\b(\w+)\s+\1\b",t,re.I):
            if m[1].lower() not in ("that","had"):
                found.append(at(u,f'"{m[1]}" is repeated.'))
        for w in re.findall(r"[A-Za-z]+",t):
            if w.lower() in SPELLING:
                found.append(at(u,f'"{w}" is usually spelled "{SPELLING[w.lower()]}".'))
        if re.search(r"(?<![\w.])i(?=\s|'m|'ve)(?!\.e)",t):
            found.append(at(u,'Write "I" with a capital, or leave it out.'))
        if re.search(r" ,| \.(?:\s|$)|,,|\s{2,}|\(\s|\s\)",t):
            found.append(at(u,"Check the spacing around punctuation."))
        if re.search(r"\b(?:a) (?=[aeiou](?!ne\b|ni|se|u))",t,re.I) and re.search(r"\ba (?=(?:api|app|application|error|index|internal|online|algorithm|automated|interactive|end)\b)",t,re.I):
            found.append(at(u,'Use "an" before a vowel sound.'))
    person = [at(u,"Resume bullets usually leave out I, my and we.") for u in rows if u["kind"] in structure.WORK and re.search(r"\b(?:I|my|we|our)\b",t:=u["text"])]
    passive = [at(u,"Say who did it. If it was you, start with the verb.") for u in rows if u["kind"] in structure.WORK and PASSIVE.search(u["text"])]
    points = [u["text"] for u in rows if u["part"]=="bullet"]
    ends = Counter(t[-1]=="." for t in points)
    mixed = [note("Bullets",f"{ends[True]} bullets end with a full stop and {ends[False]} do not. Use one style.")] if len(points)>=4 and min(ends[True],ends[False])>=1 else []
    return [check("language_errors","No common spelling, spacing or repeated-word errors were found",found,"Rule-based. It does not replace proofreading."),check("language_person","Bullets avoid first person",person),
            check("language_passive","Bullets use active voice",passive),check("language_style","Bullet punctuation is consistent",mixed)]


def claims(content):
    """Statements an interviewer could question. Not an accusation."""
    units = structure.units(content)
    work = {n for u in units if u["kind"] in structure.WORK for n in terms.names(u["text"])}
    shown = work|{x for n in work for x in terms.SHOWS.get(n,())}
    alone = [u for u in units if u["kind"]=="skills" and u["part"]=="tag" and terms.names(u["text"]) and not terms.names(u["text"])&shown and not terms.names(u["text"])<=terms.SOFT]
    big = [at(u,"Be ready to prove this, or describe the work instead.") for u in units if u["part"] in ("bullet","text") and BOAST.search(u["text"])]
    how = [at(u,"Say how it was measured and compared with what.") for u in units if u["part"]=="bullet" and re.search(r"\d+(?:\.\d+)?\s*(?:%|x\b|times)",u["text"]) and not re.search(r"\b(?:from|compared|measured|based on|test set|baseline|against|using|by (?:adding|using|\w+ing)|on \w+ (?:data|set))\b",u["text"],re.I)]
    return [check("claims_skills","Listed skills appear in described work",[at(u,"Listed, but no entry shows it. Add where you used it, or remove it.") for u in alone] if any(u["kind"]=="skills" for u in units) else None),
            check("claims_words","No absolute claims",big),check("claims_numbers","Percentages say how they were measured",how)]


def formatting(content, issues, text):
    found = [note("File",i) for i in issues]
    size = len(text.split())
    length = [note("Length",f"The resume has {size} words. Add detail about your work." if size<150 else f"The resume has {size} words. Consider removing older or weaker points.")] if not 150<=size<=1100 else []
    odd = [note(s["title"],"Use a common heading, such as Skills or Projects, so parsers recognize it.") for s in content["sections"] if s["kind"]=="custom" and s["visible"] and s["title"] and not structure.heading(s["title"][0].upper()+s["title"][1:])]
    return [check("format_file","No parsing problems were found in the file",found),check("format_length","The length suits a one or two page resume",length),check("format_headings","Section headings are standard",odd)]


GROUPS = [("contact","Contact details",contact),("sections","Sections",sections),("summary","Summary",summary),("writing","Bullet points",writing),("projects","Projects",projects),("dates","Dates",dates),
          ("repetition","Repetition",repeated),("language","Grammar and clarity",language),("claims","Claims to be ready to support",claims)]


def analyze(content, issues=(), text=None):
    text = structure.text(content) if text is None else text
    groups = [dict(key=k,label=l,checks=f(content)) for k,l,f in GROUPS]+[dict(key="format",label="Formatting and parsing",checks=formatting(content,list(issues),text))]
    for g in groups:
        known = [c for c in g["checks"] if c["state"]!="unknown"]
        g["met"],g["known"] = sum(c["state"]=="met" for c in known),len(known)
    skills = {}
    for u in structure.units(content):
        for n in terms.names(u["text"]):
            skills.setdefault(n,dict(name=n,label=terms.label(n),soft=n in terms.SOFT,listed=False,used=0,where=[]))
            s = skills[n]
            s["listed"] |= u["kind"]=="skills"
            s["used"] += u["kind"] in structure.WORK
            if u["kind"] in structure.WORK and u["title"] and u["title"] not in s["where"]:
                s["where"].append(u["title"])
    words = Counter(w for w in structure.words(text) if len(w)>3 and w not in "with from that this have using were been into your their which also more than when they them".split())
    return dict(algorithm=ALGORITHM,groups=groups,met=sum(g["met"] for g in groups),known=sum(g["known"] for g in groups),
        skills=sorted(skills.values(),key=lambda s:(-s["used"],s["label"])),keywords=[dict(word=w,count=n) for w,n in words.most_common(20) if n>1],
        words=len(text.split()),notice="These are general writing and structure checks. They are not an ATS score and do not predict how any employer will rank you.")

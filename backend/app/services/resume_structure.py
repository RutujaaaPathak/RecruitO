"""The structured resume: reading a document, finding its sections and writing it back as text.

Nothing is dropped. Lines that fit no known shape stay as plain text in their section, and
`coverage` reports whether every word of the source is still present.
"""
import io
import re
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

KINDS = dict(summary="Summary",education="Education",skills="Technical skills",experience="Work experience",internships="Internships",
    projects="Projects",certifications="Certifications",achievements="Achievements",leadership="Leadership and activities",custom="Additional information")
WORK = ("experience","internships","projects","leadership")
Short = Annotated[str,StringConstraints(strip_whitespace=True,max_length=300)]
Tag = Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=120)]
Bullet = Annotated[str,StringConstraints(strip_whitespace=True,max_length=1200)]
Key = Annotated[str,StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,40}$")]


def uid():
    return uuid4().hex[:10]


def clean(text):
    """Printable text only. Control characters break exports."""
    text = re.sub(r"(?m)^(\s*)\x7f(?=\s)",r"\1•",str(text)).replace("\u00a0"," ").replace("\u200b","").replace("\ufeff","")
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]","",text)


class Part(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*",mode="before")
    @classmethod
    def printable(cls, value):
        return clean(value) if isinstance(value,str) else [clean(v) if isinstance(v,str) else v for v in value] if isinstance(value,list) else value


class Item(Part):
    id: Key = Field(default_factory=uid)
    title: Short = ""
    subtitle: Short = ""
    place: Short = ""
    start: Annotated[str,StringConstraints(strip_whitespace=True,max_length=40)] = ""
    end: Annotated[str,StringConstraints(strip_whitespace=True,max_length=40)] = ""
    link: Short = ""
    text: Annotated[str,StringConstraints(strip_whitespace=True,max_length=4000)] = ""
    bullets: list[Bullet] = Field(default_factory=list,max_length=25)
    tags: list[Tag] = Field(default_factory=list,max_length=60)


class Section(Part):
    id: Key = Field(default_factory=uid)
    kind: Literal["summary","education","skills","experience","internships","projects","certifications","achievements","leadership","custom"]
    title: Annotated[str,StringConstraints(strip_whitespace=True,max_length=80)] = ""
    visible: bool = True
    items: list[Item] = Field(default_factory=list,max_length=40)


class Contact(Part):
    name: Short = ""
    headline: Short = ""
    email: Short = ""
    phone: Annotated[str,StringConstraints(strip_whitespace=True,max_length=40)] = ""
    location: Short = ""
    links: list[Short] = Field(default_factory=list,max_length=8)


class Content(Part):
    contact: Contact = Field(default_factory=Contact)
    sections: list[Section] = Field(default_factory=list,max_length=20)

    @model_validator(mode="after")
    def distinct(self):
        ids = [s.id for s in self.sections]+[i.id for s in self.sections for i in s.items]
        if len(ids)!=len(set(ids)):
            raise ValueError("Section and entry identifiers must be unique")
        if len(self.model_dump_json())>150_000:
            raise ValueError("This resume is too long")
        return self


# Reading a file -------------------------------------------------------------

def docx_text(data):
    """Paragraphs and tables in document order, with what may confuse a parser."""
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    doc = Document(io.BytesIO(data))
    out, issues, tables = [], [], 0
    def paragraph(p):
        text = p.text.replace("\t"," | ").strip()
        listed = p._p.pPr is not None and p._p.pPr.numPr is not None or (p.style is not None and p.style.name.startswith("List"))
        return "• "+text if text and listed and not BULLET.match(text) else text
    for child in doc.element.body.iterchildren():
        if child.tag.endswith("}p"):
            out.append(paragraph(Paragraph(child,doc)))
        elif child.tag.endswith("}tbl"):
            tables += 1
            for row in Table(child,doc).rows:
                seen, cells = set(), []
                for cell in row.cells:
                    if id(cell._tc) not in seen:
                        seen.add(id(cell._tc))
                        cells.append(cell)
                if all("\n" not in c.text.strip() for c in cells):
                    out.append(" | ".join(c.text.strip() for c in cells if c.text.strip()))
                else:
                    out += [paragraph(p) for c in cells for p in c.paragraphs]
    xml = doc.element.xml
    head = [p.text.strip() for s in doc.sections for part in (s.header,s.footer) for p in part.paragraphs if p.text.strip()]
    if tables:
        issues.append(f"The document uses {tables} table{'s'*(tables>1)}. Some parsers read table cells in a different order.")
    if "txbxContent" in xml:
        issues.append("The document contains text boxes. Their text is often skipped by parsers.")
    if re.search(r'<w:cols [^>]*w:num="[2-9]"',xml):
        issues.append("The document uses columns. Some parsers mix lines from different columns.")
    if "<w:drawing" in xml or "<w:pict" in xml:
        issues.append("The document contains images or shapes. Text inside them cannot be read.")
    if head:
        issues.append("There is text in the page header or footer. The existing ATS check does not read it, so keep contact details in the body.")
        out = list(dict.fromkeys(head))+out
    return "\n".join(out), issues


def pdf_issues(data):
    from pypdf import PdfReader
    issues = []
    try:
        pages = PdfReader(io.BytesIO(data)).pages
        empty = [n for n,p in enumerate(pages,1) if not (p.extract_text() or "").strip()]
        if empty:
            issues.append(f"No selectable text was found on page {', '.join(map(str,empty[:5]))}. It may be a scanned image.")
        if len(pages)>2:
            issues.append(f"The resume has {len(pages)} pages. One or two are usual for most roles.")
        if any("/XObject" in (p.get("/Resources") or {}) for p in pages):
            issues.append("The PDF contains images or embedded graphics. Text inside them cannot be read.")
    except Exception:
        issues.append("The page layout could not be checked.")
    return issues


def read(data, extension, parsed):
    """Text for structuring plus formatting findings. Falls back to the existing parser's text."""
    text, issues = parsed, []
    if extension=="docx":
        try:
            text, issues = docx_text(data)
        except Exception:
            issues = ["The layout could not be checked, so the plain text was used."]
    elif extension=="pdf":
        issues = pdf_issues(data)
    if re.search(r"\(cid:\d+\)|\ufffd",text):
        issues.append("Some characters could not be decoded. Export the PDF again with embedded fonts.")
    return text or parsed, issues


# Finding structure ----------------------------------------------------------

BULLET = re.compile(r"^\s*(?:[•●▪◦‣∙·■□➢➤►✓\uf0b7*]|[-–—](?=\s)|o(?=\s+[A-Z]))\s*")
MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
POINT = rf"(?:{MONTH}\s*'?,?\s*(?:19|20)?\d{{2}}|(?:0?[1-9]|1[0-2])\s*/\s*(?:19|20)\d{{2}}|(?:19|20)\d{{2}})"
RANGE = re.compile(rf"\(?\s*(?P<a>{POINT})\s*(?:-|–|—|to|until)\s*(?P<b>{POINT}|present|current|now|ongoing|till date|today)\s*\)?",re.I)
SINGLE = re.compile(rf"\(?\s*(?P<a>{POINT})\s*\)?\s*$",re.I)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?<![\w/])\+?\(?\d[\d\s().-]{7,16}\d(?!\w)")
LINK = re.compile(r"(?:https?://|www\.)\S+|\b(?:github|gitlab|linkedin|kaggle|behance|leetcode|medium)\.com/\S+|\b[\w-]+\.(?:github\.io|netlify\.app|vercel\.app|dev|me)(?:/\S*)?",re.I)
TECH = re.compile(r"^(?:tech(?:nologies|nology|nical)?(?: stack| used)?|tools?(?: used| and technologies)?|stack|built with|environment)\s*[:\-–]\s*(.+)$",re.I)
GRADE = re.compile(r"\b(?:cgpa|gpa|percentage|grade|score)\b.{0,20}\d|\d{1,2}(?:\.\d+)?\s*(?:%|/\s*10|/\s*4)",re.I)
DEGREE = re.compile(r"\b(?:b\.?\s?tech|m\.?\s?tech|b\.?\s?e\b|m\.?\s?e\b|b\.?\s?sc|m\.?\s?sc|b\.?\s?com|m\.?\s?com|b\.?\s?a\b|m\.?\s?a\b|bca|mca|bba|mba|ph\.?\s?d|bachelor|master|doctor|diploma|associate|higher secondary|hsc|ssc|class (?:x|10))",re.I)
HEADINGS = [("summary",r"(?:professional |career |executive )?(?:summary|profile|objective)|about(?: me)?|career objective|personal statement"),
    ("internships",r"internships?(?: experience)?|industrial training"),
    ("education",r"education(?:al)?(?: background| qualifications?| and training| details)?|academics?(?: background| qualifications?| details)?|qualifications"),
    ("skills",r"(?:technical |key |core |professional |it |relevant )*(?:skills?|competenc(?:y|ies)|technologies|tech stack|proficienc(?:y|ies))(?: summary| set)?(?: (?:and|&) (?:tools|technologies|interests|abilities|expertise))?|tools(?: (?:and|&) technologies)?|areas of expertise"),
    ("projects",r"(?:(?:academic|personal|key|selected|relevant|major|minor|college|technical|recent) )*projects?(?: (?:experience|work|undertaken))?|portfolio"),
    ("experience",r"(?:work|professional|employment|relevant|industry|career)?\s*(?:experience|history)|employment|work"),
    ("certifications",r"(?:licen[cs]es? (?:and|&) )?certifi(?:cations?|cates?)(?: (?:and|&) (?:courses|training|licen[cs]es))?|courses(?: (?:and|&) certifications?)?|online courses|training"),
    ("achievements",r"(?:key )?(?:achievements?|accomplishments|awards?|honou?rs)(?: (?:and|&) (?:awards?|honou?rs|achievements|recognition))?|publications?(?: (?:and|&) \w+)?"),
    ("leadership",r"leadership(?: (?:and|&) \w+)?(?: experience)?|(?:extra|co)[- ]?curriculars?(?: activities)?|activities|volunteer(?:ing)?(?: experience| work)?|positions? of responsibility|community(?: service)?"),
    ("custom",r"(?:languages?|interests?|hobbies|hobbies (?:and|&) interests|references?|declaration|personal (?:details|information)|additional(?: information)?|strengths)")]
HEADINGS = [(k,re.compile(f"(?:{p})$",re.I)) for k,p in HEADINGS]


def heading(line):
    """(kind, title) when the whole line is a section heading."""
    text = line.strip().strip(":-–—_=#*•| ").strip()
    if not text or len(text)>60 or len(text.split())>6 or EMAIL.search(text) or re.search(r"\d",text):
        return None
    if re.fullmatch(r"(?:[A-Z]\s){3,}[A-Z]",text):       # "S K I L L S"
        text = text.replace(" ","")
    for kind,pattern in HEADINGS:
        if pattern.match(text):
            # A lowercase word inside a paragraph is not a heading.
            return (kind,text) if text[0].isupper() else None
    return None


def split_tags(text):
    out, depth, part = [], 0, ""
    for ch in text:
        depth += (ch=="(")-(ch==")")
        if ch in ",;|•·" and depth<=0:
            out.append(part)
            part = ""
        else:
            part += ch
    return list(dict.fromkeys(t[:120] for t in (p.strip(" .\t") for p in out+[part]) if t))


def dates(line):
    """(start, end, line without the dates)."""
    m = RANGE.search(line)
    if m:
        return m["a"].strip(),m["b"].strip(),tidy(line[:m.start()]+" | "+line[m.end():])
    m = SINGLE.search(line)
    if m and len(line.split())>1:
        return "",m["a"].strip(),tidy(line[:m.start()])
    return "","",line.strip()


def tidy(text):
    return re.sub(r"\s*\|\s*(?:\|\s*)+"," | ",text).strip(" |,;–—-\t")


def pieces(line):
    parts = [p.strip(" ,") for p in re.split(r"\s+\|\s+|\s+[–—]\s+|\s+-\s+|\t+|\s{3,}",line) if p.strip(" ,")]
    if len(parts)==1:
        m = re.match(r"(.{3,80}?)\s+(?:at|@)\s+([A-Z].+)$",line)
        if m:
            parts = [m[1].strip(),m[2].strip()]
    return parts


def header(item, line):
    """Spread one heading line over the fields that are still empty."""
    start,end,rest = dates(line)
    if start or end:
        item["start"],item["end"] = item["start"] or start,item["end"] or end
    found = LINK.search(rest)
    if found and not item["link"]:
        item["link"] = found[0].rstrip(").,;|")
        rest = tidy(rest.replace(found[0]," | ") if found[0]!=rest else "")
    for part in pieces(rest) if rest else []:
        free = next((f for f in ("title","subtitle","place") if not item[f]),None)
        if free and len(part)<=300:
            item[free] = part
        else:
            item["text"] = (item["text"]+"\n"+part).strip()


def blank():
    return dict(id=uid(),title="",subtitle="",place="",start="",end="",link="",text="",bullets=[],tags=[])


def entries(lines):
    """Entries with heading lines followed by bullets."""
    items, item, last = [], None, None
    for raw in lines:
        line = raw.strip()
        if not line:
            last = "gap" if last else last
            continue
        dated = bool(RANGE.search(line)) or bool(SINGLE.search(line) and len(line.split())<=14)
        tech = TECH.match(BULLET.sub("",line))
        if item and tech:
            item["tags"] = list(dict.fromkeys(item["tags"]+split_tags(tech[1])))
            last = "tech"
        elif BULLET.match(line):
            if item is None:
                item = blank()
                items.append(item)
            text = BULLET.sub("",line).strip()
            if text:
                item["bullets"].append(text)
                last = "bullet"
        elif item and last=="tech" and line[0].islower():
            item["tags"] = list(dict.fromkeys(item["tags"]+split_tags(line)))
        elif item and last=="bullet" and not dated and (line[0].islower() or line[0] in "(&%$" or
                not re.search(r"[.!?:;]$",item["bullets"][-1]) and len(item["bullets"][-1])>60 and " | " not in line):
            item["bullets"][-1] += " "+line         # A wrapped line of the same bullet.
        elif item is None or last in ("bullet","tech") or (dated and (item["start"] or item["end"])) or (last=="gap" and (item["bullets"] or item["text"])):
            item = blank()
            items.append(item)
            header(item,line)
            last = "head"
        elif last=="prose" or not dated and len(line)>110:
            item["text"] = (item["text"]+" "+line).strip()
            last = "prose"
        else:
            header(item,line)
            last = "head"
    for i in items:         # Never exceed the editable limits, and never lose a line.
        if len(i["bullets"])>25:
            i["text"],i["bullets"] = "\n".join([i["text"]]+i["bullets"][25:]).strip(),i["bullets"][:25]
    return items


def education(lines):
    items = entries(lines)
    for i in items:
        if not DEGREE.search(i["title"]) and DEGREE.search(i["subtitle"]):
            i["title"],i["subtitle"] = i["subtitle"],i["title"]
        if GRADE.search(i["place"]):
            i["text"],i["place"] = (i["text"]+"\n"+i["place"]).strip(),""
    return items


def skills(lines):
    groups, loose = [], []
    for raw in lines:
        line = BULLET.sub("",raw).strip()
        if not line:
            continue
        m = re.match(r"([A-Z][\w &/+-]{1,45}?)\s*[:–]\s+(.+)$",line) or re.match(r"([A-Z][\w &/+-]{1,45}?)\s*:\s*(.+)$",line)
        if m:
            groups.append(dict(blank(),title=m[1].strip(),tags=split_tags(m[2])))
        elif groups and not loose and (line[0].islower() or groups[-1]["tags"] and raw.startswith(" ")):
            groups[-1]["tags"] = groups[-1]["tags"]+split_tags(line)
        else:
            loose += split_tags(line)
    loose = list(dict.fromkeys(loose))
    return groups+[dict(blank(),tags=loose[n:n+60]) for n in range(0,len(loose),60)]


def listed(lines):
    """One entry per line, for certifications and achievements."""
    items = []
    for raw in lines:
        line = raw.strip()
        text = BULLET.sub("",line).strip()
        if not text:
            continue
        if items and not BULLET.match(line) and line[0].islower():
            items[-1]["text"] += " "+text
        else:
            items.append(dict(blank(),text=text))
    return items


def certificates(lines):
    out = []
    for i in listed(lines):
        text, i["text"] = i["text"], ""
        header(i,text)
        out.append(i)
    return out


def prose(lines):
    text = "\n".join(l.strip() for l in lines if l.strip())
    # Joins wrapped lines but keeps separate paragraphs and bullets.
    text = re.sub(r"(?<![.!?:])\n(?=[a-z(])"," ",text)
    return [dict(blank(),text=text[n:n+4000]) for n in range(0,len(text),4000)]


READERS = dict(summary=prose,education=education,skills=skills,certifications=certificates,achievements=listed,custom=prose)


def contact(lines):
    out = dict(name="",headline="",email="",phone="",location="",links=[])
    left = []
    for raw in lines:
        line = raw.strip()
        m = EMAIL.search(line)
        if m and not out["email"]:
            out["email"] = m[0]
            line = line.replace(m[0]," | ")
        for l in LINK.findall(line):
            if len(out["links"])<8:
                out["links"].append(l.rstrip(").,;|"))
                line = line.replace(l," | ")
        m = PHONE.search(line)
        if m and not out["phone"] and 8<=len(re.sub(r"\D","",m[0]))<=15:
            out["phone"] = m[0].strip()
            line = line.replace(m[0]," | ")
        line = re.sub(r"\b(?:e-?mail|phone|mobile|mob|tel|contact|address|location|linkedin|github|portfolio|website)\s*(?:no\.?)?\s*[:\-](?=\s|$)"," | ",line,flags=re.I)
        for part in re.split(r"\s*[|•·●]\s*|\t+|\s{3,}",line):
            part = part.strip(" ,;:-–")
            if not part:
                continue
            words = part.split()
            if not out["name"] and 1<=len(words)<=5 and not re.search(r"\d",part) and part[0].isalpha() and part.lower() not in ("resume","curriculum vitae","cv"):
                out["name"] = part
            elif not out["location"] and re.fullmatch(r"[A-Z][\w. ]+,\s*[A-Z][\w. ]+(?:,\s*[A-Z][\w. ]+)?(?:\s+\d{5,6})?",part) and len(words)<=7:
                out["location"] = part
            elif not out["headline"] and len(words)<=12 and len(part)<=160 and part[-1]!=".":
                out["headline"] = part
            elif part.lower() not in ("resume","curriculum vitae","cv"):
                left.append(part)
    return out,left


def parse(text):
    """Structured content from plain text."""
    text = clean(text).replace("\r\n","\n").replace("\r","\n")
    # Some PDFs put the bullet sign on a line of its own.
    lines = re.sub(r"(?m)^\s*([•●▪◦‣■▶➢\uf0b7])\s*\n(?=\s*\S)",r"\1 ",text).split("\n")
    parts, kind, title, buffer = [], None, "", []
    for line in lines:
        found = heading(line)
        inline = None if found else re.match(r"^((?:Technical |Key )?Skills|Summary|Objective|Certifications?|Achievements)\s*:\s*(\S.+)$",line.strip(),re.I)
        # "Skills: Python" inside an existing skills section is only a label.
        if inline and heading(inline[1].capitalize()) and heading(inline[1].capitalize())[0]!=kind:
            found = heading(inline[1][0].upper()+inline[1][1:])
        else:
            inline = None
        if found:
            parts.append((kind,title,buffer))
            kind,title = found
            buffer = [inline[2]] if inline else []
        else:
            buffer.append(line)
    parts.append((kind,title,buffer))
    who,left = contact([l for l in parts[0][2] if l.strip()][:200])
    sections = []
    if left:
        sections.append(dict(id=uid(),kind="summary",title=KINDS["summary"],items=prose(left)))
    for kind,title,body in parts[1:]:
        items = READERS.get(kind,entries)(body)
        if not items:
            continue
        title = title.title() if title.isupper() else title
        same = next((s for s in sections if s["kind"]==kind and s["title"]==title),None)
        if same:
            same["items"] += items
        else:
            sections.append(dict(id=uid(),kind=kind,title=title,items=items))
    extra = []
    for s in sections:          # A very long list continues in another section instead of being cut.
        while len(s["items"])>40:
            extra.append(dict(s,id=uid(),items=s["items"][40:80]))
            s["items"] = s["items"][:40]+s["items"][80:]
        for i in s["items"]:
            for f in ("title","subtitle","place","link"):
                if len(i[f])>300:
                    i["text"],i[f] = (i["text"]+"\n"+i[f]).strip()[:4000],""
            if len(i["tags"])>60:
                i["text"],i["tags"] = (i["text"]+"\n"+", ".join(i["tags"][60:])).strip(),i["tags"][:60]
            i["bullets"] = [b[:1200] for b in i["bullets"]]
            i["text"] = i["text"][:4000]
    who = {k:v if isinstance(v,list) else v[:300] for k,v in who.items()}
    return Content(contact=who,sections=(sections+extra)[:20]).model_dump()


# Writing it back ------------------------------------------------------------

def span(item):
    return " - ".join(filter(None,(item["start"],item["end"])))


def headline(item):
    return " | ".join(filter(None,(item["title"],item["subtitle"],item["place"],span(item),item["link"])))


def blocks(content):
    """Ordered (style, text) pairs. Every export and the plain text use this one order."""
    c = content["contact"]
    out = [("name",c["name"]),("headline",c["headline"]),("contact"," | ".join(filter(None,[c["email"],c["phone"],c["location"],*c["links"]])))]
    for s in content["sections"]:
        rows = []
        for i in s["items"]:
            if s["kind"]=="skills":
                if i["tags"]:
                    rows.append(("line",(i["title"]+": " if i["title"] else "")+", ".join(i["tags"])))
                rows += [("line",i["text"])] if i["text"] else []
                rows += [("bullet",b) for b in i["bullets"] if b]
                continue
            head = headline(i)
            if head:
                rows.append(("entry" if s["kind"] in WORK+("education",) else "bullet",head))
            if i["text"]:
                rows += [("bullet" if s["kind"]=="achievements" else "line",t) for t in i["text"].split("\n") if t.strip()]
            rows += [("bullet",b) for b in i["bullets"] if b]
            if i["tags"]:
                rows.append(("line","Technologies: "+", ".join(i["tags"])))
        if rows and s["visible"]:
            out += [("section",s["title"] or KINDS[s["kind"]])]+rows
    return [(k,clean(t).strip()) for k,t in out if t.strip()]


def text(content):
    return "\n".join(("• " if k=="bullet" else "")+t for k,t in blocks(content))


def words(value):
    return re.findall(r"[^\W_]+",value.lower())


def coverage(source, content):
    """Share of distinct source words still present, and the missing ones."""
    kept = set(words(text(content)))
    wanted = set(words(source))
    lost = sorted(wanted-kept-{"resume","curriculum","vitae","cv","email","phone","mobile","linkedin","github","address","location","portfolio","tech","stack","tools","used"})
    return (1-len(lost)/len(wanted) if wanted else 1.),lost


def units(content):
    """Everything citable, with its place in the document."""
    out = []
    def add(s, i, part, value, n=None):
        if value and value.strip():
            out.append(dict(section=s["id"],kind=s["kind"],heading=s["title"] or KINDS[s["kind"]],item=i["id"],title=i["title"] or i["subtitle"],part=part,index=n,text=value.strip()))
    for s in content["sections"]:
        if not s["visible"]:
            continue
        for i in s["items"]:
            add(s,i,"title"," | ".join(filter(None,(i["title"],i["subtitle"]))))
            for n,t in enumerate(re.split(r"\n+|(?<=[.!?])\s+(?=[A-Z])",i["text"])):
                add(s,i,"text",t,n)
            for n,b in enumerate(i["bullets"]):
                add(s,i,"bullet",b,n)
            for n,t in enumerate(i["tags"]):
                add(s,i,"tag",t,n)
    return out


MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def month(value, today, last=False):
    """Months since year 0, or None when unreadable."""
    v = value.strip().lower().replace("."," ")
    if re.fullmatch(r"present|current|now|ongoing|till date|today",v):
        return today.year*12+today.month-1
    m = re.search(r"(?:19|20)\d{2}",v)
    if m:
        year = int(m[0])
    else:
        m = re.search(r"'?\s*(\d{2})$",v)
        if not m:
            return None
        year = 2000+int(m[1])
    number = re.match(r"(\d{1,2})\s*/",v)
    name = next((n for n,k in enumerate(MONTHS) if v.startswith(k)),None)
    return year*12+(int(number[1])-1 if number else name if name is not None else 11 if last else 0)


def duration(items, today):
    """(months without double counting overlaps, number of entries whose dates cannot be read)."""
    spans, unknown = [], 0
    for i in items:
        a,b = month(i["start"],today) if i["start"] else None,month(i["end"],today,True) if i["end"] else None
        if a is None or b is None or b<a:
            unknown += 1
        else:
            spans.append((a,min(b,today.year*12+today.month-1)+1))
    total, reach = 0, 0
    for a,b in sorted(spans):
        total += max(0,b-max(a,reach))
        reach = max(reach,b)
    return total,unknown

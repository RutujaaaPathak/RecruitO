"""Structured facts from a listing. Pure and repeatable.

Employer-entered fields win. Otherwise the existing text is read. Anything the listing
does not say stays None, and an ambiguous value is explained in `notes` instead of guessed.
"""
import re

from app.services import job_requirements, resume_terms as terms

EMPLOYMENT = dict(full_time="Full-time",part_time="Part-time",internship="Internship",contract="Contract")
MODES = dict(remote="Remote",hybrid="Hybrid",onsite="On-site")
PERIODS = dict(hour="per hour",month="per month",year="per year")
FACTS = ("employment","mode","salary_min","salary_max","currency","period","years_min","years_max","graduation_from","graduation_to","education")
# "Internal", "international" and "internet" are not internships.
INTERN = re.compile(r"\bintern(?:s|ship|ships)?\b",re.I)
TYPES = [("internship",INTERN),("part_time",re.compile(r"\bpart[\s_-]*time\b",re.I)),
    ("contract",re.compile(r"\b(?:contract(?:ual|or)?|freelance|temporary|fixed[\s-]term)\b",re.I)),("full_time",re.compile(r"\b(?:full[\s_-]*time|permanent|regular)\b",re.I))]
MODE = [("hybrid",re.compile(r"\bhybrid\b",re.I)),("remote",re.compile(r"\b(?:fully remote|remote(?:ly)?|work[\s-]from[\s-]home|wfh|anywhere)\b",re.I)),
    ("onsite",re.compile(r"\b(?:on[\s-]?site|in[\s-]office|work from office|wfo)\b",re.I))]
NOTREMOTE = re.compile(r"\b(?:not|no|isn'?t|non)[\s-]+(?:a |an |available |offered |possible )?(?:fully )?remote|\bremote (?:work )?(?:is )?(?:not|un)\s?(?:available|possible|allowed|offered)?|remote (?:teams?|servers?|sensing|desktop|access|debugging|monitoring|procedure|control|repositor\w+)",re.I)
# Spellings of the same city, and well-known parts of a metropolitan region.
CITIES = {"mumbai":"bombay","bengaluru":"bangalore|banglore|blr","delhi":"new delhi","gurugram":"gurgaon","noida":"greater noida","chennai":"madras","kolkata":"calcutta",
    "pune":"poona","hyderabad":"secunderabad","thiruvananthapuram":"trivandrum","kochi":"cochin","ahmedabad":"","jaipur":"","indore":"","chandigarh":"mohali","nagpur":"","surat":"",
    "vadodara":"baroda","lucknow":"","bhopal":"","coimbatore":"","mysuru":"mysore","visakhapatnam":"vizag","nashik":"nasik","goa":"panaji","bhubaneswar":"","kalyan":"",
    "thane":"","navi mumbai":"new mumbai","dombivli":"","chembur":"","andheri":"","powai":"","borivali":"","bandra":"","london":"","new york":"nyc","singapore":"","dubai":"",
    "berlin":"","toronto":"","san francisco":""}
REGIONS = {"mumbai":{"mumbai","navi mumbai","thane","kalyan","dombivli","chembur","andheri","powai","borivali","bandra"},"delhi":{"delhi","noida","gurugram","ghaziabad","faridabad"}}
ALIAS = {a:k for k,v in CITIES.items() for a in [k,*filter(None,v.split("|"))]}
PLACE = re.compile(r"\b("+"|".join(sorted(map(re.escape,ALIAS),key=len,reverse=True))+r")\b",re.I)
BLANK = re.compile(r"^\s*(?:not (?:specified|set|disclosed|mentioned)|n/?a|none|-+|unspecified|tbd|as per .*|competitive|negotiable|best in industry)?\s*$",re.I)
SIGNS = [("INR",re.compile(r"₹|\b(?:rs|inr|rupees?|lpa|lakhs?|lacs?|crores?)\b",re.I)),("USD",re.compile(r"\$|\busd\b",re.I)),("EUR",re.compile(r"€|\beur\b",re.I)),("GBP",re.compile(r"£|\bgbp\b",re.I))]
NUMBER = r"(\d[\d,]*(?:\.\d+)?)\s*(k|lpa|lakhs?|lacs?|l|crores?|cr)?(?![a-z])"
MONEY = re.compile(NUMBER+r"(?:\s*(?:-|–|—|to|and)\s*(?:₹|rs\.?|inr|\$|€|£)?\s*"+NUMBER+")?",re.I)
SCALE = dict(k=1e3,l=1e5,lpa=1e5,lakh=1e5,lakhs=1e5,lac=1e5,lacs=1e5,cr=1e7,crore=1e7,crores=1e7)
GRAD = re.compile(r"\b(?:(?:graduat\w+|batch|passing out|pass(?:ed)?[\s-]?out|class)(?: (?:in|of|year|from|between|batch|years?|the))*)\s*:?\s*((?:20)\d{2})(?:\s*(?:-|–|to|or|/|and|,)\s*((?:20)?\d{2}))?"
    r"|\b(20\d{2})(?:\s*(?:-|–|to|or|/|and|,)\s*(20\d{2}))?\s*(?:graduat\w+|batch|pass(?:ed)?[\s-]?outs?|passing out)",re.I)


# Inside a description these words often mean something else, such as a hybrid cloud or a remote server.
STATED = [(k,re.compile(p,re.I)) for k,p in (("hybrid",r"\bhybrid (?:work\w*|role|position|model|mode|setup|schedule|job)\b|\b(?:work (?:mode|type)|mode|location)\s*:\s*hybrid"),
    ("remote",r"\b(?:fully|100%) remote\b|\bremote(?:ly)? (?:work\w*|role|position|job|internship|opportunity|first|within|from|in india)\b|\b(?:work (?:mode|type)|mode|location)\s*:\s*remote|\bwork(?:ing)? (?:remotely|from home)\b|\brole is remote\b"),
    ("onsite",r"\b(?:work from office|on[\s-]?site (?:role|position|work|job)|in[\s-]office (?:role|position|work))\b"))]


def employment(kind, title=""):
    """The type field decides. Only a listing without a recognizable type is read by its title."""
    found = next((k for k,p in TYPES if p.search(kind or "")),None)
    return found or ("internship" if INTERN.search(title or "") else None)


def mode(text):
    clean = NOTREMOTE.sub(" ",text or "")
    return next((k for k,p in MODE if p.search(clean)),None)


def stated_mode(text):
    clean = NOTREMOTE.sub(" ",text or "")
    return next((k for k,p in STATED if p.search(clean)),None)


def places(text):
    """Known cities by one spelling. An unknown place keeps its own words."""
    if BLANK.match(text or ""):
        return []
    out = list(dict.fromkeys(ALIAS[x.lower()] for x in PLACE.findall(text)))
    if out:
        return out
    rest = [re.sub(r"[()]"," ",p).strip().lower() for p in re.split(r"[,/|;]|\s-\s",text)]
    return [p for p in dict.fromkeys(rest) if p and not mode(p) and p not in ("india","pan india")][:4]


def near(wanted, have):
    """The same place, or one inside the wanted region."""
    return any(w==h or h in REGIONS.get(w,()) for w in wanted for h in have)


def salary(text):
    """(min, max, currency, period, note). Units that the text does not state are not assumed."""
    text = text or ""
    if BLANK.match(text):
        return None,None,None,None,None
    if re.search(r"\bunpaid\b",text,re.I):
        return 0.,0.,"INR","month",None
    m = MONEY.search(text)
    if not m:
        return None,None,None,None,"The pay text has no readable amount."
    low,high = (float(v.replace(",","")) if v else None for v in (m[1],m[3]))
    units = [(m[2] or "").lower(),(m[4] or "").lower()]
    if high is not None and not units[0]:       # "12-18 LPA" gives both ends the same unit.
        units[0] = units[1]
    if high is not None and not units[1]:
        units[1] = units[0]
    low *= SCALE.get(units[0],1)
    high = high*SCALE.get(units[1],1) if high is not None else low
    if re.search(r"\b(?:up ?to|maximum|max)\b",text[:m.start()],re.I):
        low = None
    currency = next((c for c,p in SIGNS if p.search(text)),"INR" if units[0] in ("l","cr","lpa") else None)
    period = "year" if "lpa" in units or re.search(r"\b(?:lpa|p\.?\s?a\.?|per (?:year|annum)|annual(?:ly)?|yearly|ctc|/\s*(?:yr|year))\b|/\s*(?:yr|year)",text,re.I) else \
        "month" if re.search(r"\b(?:p\.?\s?m\.?|per month|monthly|a month)\b|/\s*(?:mo|month)",text,re.I) else "hour" if re.search(r"\b(?:per hour|hourly|an hour)\b|/\s*(?:hr|hour)",text,re.I) else None
    if low is not None and high<low:
        return None,None,currency,period,"The pay range runs from high to low, so it was not read."
    note = None
    if period is None:
        note = "The listing gives an amount but not whether it is monthly or yearly."
    elif currency is None:
        note = "The listing gives an amount but not its currency."
    return low,high,currency,period,note


def monthly(low, high, currency, period):
    """Comparable rupees per month, only when the unit is known."""
    if currency!="INR" or period not in ("month","year"):
        return None,None
    share = 1 if period=="month" else 12
    return (round(low/share,2) if low is not None else None),(round(high/share,2) if high is not None else None)


def years(text):
    if re.search(r"\b(?:fresher|entry[\s-]level|no experience)\b",text or "",re.I) and not re.search(r"\d",text or ""):
        return 0.,None
    m = job_requirements.YEARS.search(text or "")
    if not m:
        return None,None
    low,high = float(m[1]),float(m[2]) if m[2] else None
    return low,high if high is None or high>=low else None


def graduation(text):
    m = GRAD.search(text or "")
    if not m:
        return None,None
    low = int(m[1] or m[3])
    late = m[2] or m[4]
    high = int(late) if late and len(late)==4 else 2000+int(late) if late else low
    return (low,high) if low<=high<=low+10 else (low,low)


def read(title, location, kind, experience, pay, skills, description, details=None):
    """Everything the index keeps, except the embedding."""
    description, notes, sources = description or "", [], {}
    # Benefits and company text can mention things that are not about this job, so only the first match counts.
    low,high,currency,period,note = salary(pay)
    found = dict(employment=employment(kind,title),mode=mode(location) or mode(kind) or mode(title) or stated_mode(description),
        salary_min=low,salary_max=high,currency=currency,period=period)
    found["years_min"],found["years_max"] = years(experience)
    rows = job_requirements.extract(title or "",description,skills or [],experience)
    if found["years_min"] is None:
        # A general requirement in the text. Years with one tool are kept as a requirement only.
        found["years_min"] = next((r["years"] for r in rows if r["kind"]=="experience" and r["importance"]=="mandatory" and not r["skills"]),None)
    found["graduation_from"],found["graduation_to"] = graduation(description)
    found["education"] = next((r["text"] for r in rows if r["kind"]=="education" and r["importance"]!="mentioned"),None)
    for k in FACTS:
        if found[k] is not None:
            sources[k] = "listing"
    given = {k:v for k,v in (details or {}).items() if k in FACTS and v is not None}
    for group in (("salary_min","salary_max","currency","period"),("years_min","years_max"),("graduation_from","graduation_to"),("employment",),("mode",),("education",)):
        if any(k in given for k in group):
            for k in group:
                found[k] = given.get(k)
                sources.pop(k,None)
                if k in given:
                    sources[k] = "employer"
            if "salary_min" in group:
                note = None
    if note:
        notes.append(note)
    if found["salary_min"] is None and found["salary_max"] is None and not note:
        notes.append("The listing does not state pay.")
    for k,label in dict(employment="the employment type",mode="whether it is remote, hybrid or on-site").items():
        if found[k] is None:
            notes.append(f"The listing does not state {label}.")
    if not (skills or description.strip()):
        notes.append("The listing has no skills or description, so its requirements are unknown.")
    where = places(location)
    names = list(dict.fromkeys(n for r in rows if r["kind"]=="skill" for n in r["skills"]))
    least,most = monthly(found["salary_min"],found["salary_max"],found["currency"],found["period"])
    document = " . ".join(filter(None,(title,", ".join(terms.label(n) for n in names[:25]),description[:2500])))
    return dict(found,monthly_min=least,monthly_max=most,places=where,skills=names,requirements=rows,sources=sources,notes=notes,document=document)


def pay(f):
    """The pay in words, exactly as far as it is known."""
    if f["salary_max"] is None and f["salary_min"] is None:
        return None
    if f["salary_max"]==0:
        return "Unpaid"
    sign = dict(INR="₹",USD="$",EUR="€",GBP="£").get(f["currency"] or "","")
    show = lambda v: sign+(f"{v/1e5:g} lakh" if f["currency"]=="INR" and f["period"]=="year" and v>=1e5 else f"{v:,.0f}")
    low,high = f["salary_min"],f["salary_max"]
    text = f"Up to {show(high)}" if low is None else f"From {show(low)}" if high is None else show(low) if low==high else f"{show(low)} to {show(high)}"
    return text+(" "+PERIODS[f["period"]] if f["period"] else ", period not stated")


def public(f):
    """What a listing shows, with explicit gaps."""
    return dict({k:f[k] for k in FACTS},employment_label=EMPLOYMENT.get(f["employment"]),mode_label=MODES.get(f["mode"]),pay=pay(f),
                monthly_min=f["monthly_min"],monthly_max=f["monthly_max"],places=f["places"],notes=f["notes"],sources=f["sources"])

"""Chat answers about the candidate's own account: interviews, offers, joining, applications, tests, invitations and jobs.

Everything is read from RecruitO when it is asked. Nothing here is sent to a model. The caller decides who `user` is.
"""
from datetime import datetime, timezone
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session, joinedload

from app import models as m

PAGE = "/dashboard/"
INDIA = "Asia/Kolkata"

# Words that ask for advice, not for a record.
ADVICE = re.compile(r"\b(?:how (?:do|does|should|can|could|to)|should i|prepar\w*|tips?|negotiat\w*|questions?|mock|write|draft|example|explain|kaise|why)\b",re.I)
ASKS = [(kind,re.compile(pattern,re.I),strict) for kind,pattern,strict in (
    ("today",r"\bwhat (?:should|do|can|must) i (?:need to |have to )?do (?:today|now|next|first)\W*$|\bwhat(?:'s| is| are) (?:my )?(?:pending|next steps?|due)\b|\bmy next steps?\b|\banything (?:pending|due|to do)\b|\b(?:my )?to.?do list\b|\bpending (?:tasks?|things?|work|items?)\b|\baaj kya kar",False),
    ("profile",r"\bprofile\b.*\b(?:complet\w*|incomplete|strength|missing|finish\w*)\b|\b(?:complete|incomplete)\b.*\bprofile\b",True),
    ("results",r"\b(?:scored?|scores|marks|results?|how did i do)\b.*\b(?:tests?|assessments?|aptitude|coding|mcqs?|practice|mock)\b|\b(?:tests?|assessments?|aptitude|coding|mcqs?|practice|mock)\b.*\b(?:scores?|marks|results?)\b",False),
    ("match",r"\bapplications?\b.*\b(?:best|highest|strongest|lowest)\b.*\b(?:match|score|ats)\b|\b(?:best|highest|strongest)\b.*\b(?:match|ats)\b.*\bapplications?\b|\b(?:my|what(?:'s| is)(?: my)?)\b.{0,12}\b(?:ats|match)(?: match)? (?:scores?|percent\w*)\b|\bapplications?\b.*\bmatch(?:es)? (?:me |my \w+ )?best\b",True),
    ("joining",r"\bjoining (?:date|day|steps?|checklist|items?|documents?|formalit\w+|process|status)\b|\bwhen (?:do|will) i (?:join|start (?:work\w*|the job|my job))\b|\bbefore i join\b|\bonboarding (?:steps?|status|checklist)\b",True),
    ("offers",r"\b(?:my|any|new|pending|mera)\s+(?:job |new |pending )*offers?\b|\b(?:do i have|did i get|have i (?:got|received|gotten)|is there)\b.{0,20}\boffers?\b|\boffer (?:status|expir\w*|details)\b|\boffer\b.*\bexpir\w*",True),
    ("invitations",r"\b(?:any|my|new|pending|do i have|show)\b.{0,20}\binvitations?\b|\b(?:has|have|did|who|which)\b.{0,25}\binvited? me\b",True),
    ("tests",r"\b(?:any|my|pending|upcoming|due|do i have|new|assigned|when|deadline)\b.*\b(?:tests?|assessments?)\b|\b(?:tests?|assessments?)\b.*\b(?:pending|due|deadline|assigned|left)\b",True),
    ("interviews",r"\b(?:when|what time|what day|next|upcoming|schedul\w+|do i have|any|where|tomorrow|kab)\b.*\binterviews?\b|\binterviews?\b.*\b(?:when|schedul\w+|what time|date|link|kab|tomorrow|details)\b",True),
    ("jobs",r"\b(?:which|what|any|suggest|recommend|find|show|best|suitable|new)\b.*\b(?:jobs?|roles?|internships?|openings?|vacanc\w+)\b.*\b(?:suits?|suitable|for me|match\w*|fits?|apply|right|my skills|my profile)\b|\b(?:recommend|suggest|find|show)\b(?: me)?(?: some| a| new| any| good)* (?:jobs?|internships?|openings?)\b|\b(?:suitable|matching|recommended) (?:jobs?|internships?)\b",False),
    ("applications",r"\b(?:my|mera|meri|all)\b.{0,12}\bapplications?\b|\bapplications?\b.{0,25}\b(?:status|progress|updates?|stage)\b|\b(?:status|progress|updates?|stage)\b.{0,30}\b(?:applications?|applied)\b|\b(?:where|which (?:jobs?|companies|roles?)|what jobs?|how many (?:jobs?|companies|applications?))\b.{0,20}\bi\b.{0,12}\bappl\w+|\b(?:am|was|did|have) i\b.{0,20}\bshortlist\w*",True))]
# A question about skills or the resume is not a question for a list of jobs or records.
OTHER = re.compile(r"\b(?:skills? (?:do|are|should)|learn|study|missing|gaps?|resume|cv|version|requirements?|companies ask|reject\w*|follow.?up)\b",re.I)

HOW = [(re.compile(pattern,re.I),text,links) for pattern,text,links in (
    (r"\b(?:change|reset|forgot|update)\b.{0,15}\bpassword\b","To change your password:\n1. Sign out.\n2. On the sign-in page, choose **Forgot password?**\n3. Follow the steps sent to your email address.",()),
    (r"\b(?:upload|add|replace|where|submit)\b.{0,25}\b(?:resume|cv)\b(?!.{0,30}\b(?:gap|project|section|summary|skill)s?\b)","Open **Resume** in the menu and choose the upload button. PDF, DOC, DOCX and TXT files work. RecruitO reads the text, and you can keep several versions.",(("Open Resume","resume"),)),
    (r"\bwithdraw\b.{0,25}\bapplication\b|\bcancel\b.{0,12}\bapplication\b","To withdraw an application:\n1. Open **Applications** and choose the job.\n2. Open **Progress and next steps**.\n3. Choose **Withdraw application** and confirm.\n\nOpen interviews and offers for that job end too.",(("Open Applications","applications"),)),
    (r"\b(?:reschedul\w*|change|move|another)\b.{0,25}\binterview\b.{0,12}(?:time|date|slot)?|\bcan'?t (?:attend|make)\b.{0,15}\binterview\b","Open **Interview** in the menu. On the scheduled interview, choose **Request rescheduling**. The company then decides about a new time.",(("Open Interview","interview"),)),
    (r"\bhow (?:do|can|to)\b.{0,8}\b(?:accept|decline)\b.{0,15}\boffer\b","Open **Offers and Joining**, read the terms, then choose **Accept offer** or **Decline**. You can also ask a question before you decide.",(("Open Offers and Joining","offers"),)),
    (r"\bhow (?:do|can|to)\b.{0,8}\bapply\b(?!.{0,20}\b(?:skill|knowledge)).{0,25}$|\bwhere\b.{0,15}\b(?:apply|find jobs)\b","Open **Jobs** or **Internships**, read the details, then choose **Apply Now**. Upload your resume first, because the company sees the version you apply with.",(("Browse Jobs","jobs"),("Browse Internships","internships"))),
    (r"\b(?:turn|switch|stop|disable|enable|change)\b.{0,20}\b(?:notifications?|emails?|alerts?)\b","Open **Settings**. **Email notifications** and **Job alerts** have their own switches. Choose **Save preferences** when you are done.",(("Open Settings","settings"),)),
    (r"\bdark (?:mode|theme)\b|\blight (?:mode|theme)\b","Open **Settings**, switch **Dark mode** on or off, then choose **Save preferences**.",(("Open Settings","settings"),)),
    (r"\b(?:two.?factor|2fa|two.?step)\b","Open **Settings**. Two-factor sign-in is at the bottom of the page.",(("Open Settings","settings"),)),
    (r"\bwho can see\b|\bhide\b.{0,15}\bprofile\b|\b(?:companies|recruiters|employers)\b.{0,20}\b(?:see|find) (?:me|my profile)\b","You decide which companies can find you. Open **Discoverability** to choose nobody, selected companies or all approved companies, and to see exactly what they would see.",(("Open Discoverability","discoverability"),)),
    (r"\b(?:change|update|edit|add)\b.{0,15}\b(?:my )?(?:phone|skills?|name|category|profile)\b(?!.{0,20}\b(?:resume|cv)\b).{0,20}$","Open **Profile** and choose edit. You can change your name, phone number, career category and skills there.",(("Open Profile","profile"),)),
    (r"\b(?:where|start|take|give|do)\b.{0,20}\b(?:mock|practi[cs]e) (?:interviews?|tests?)\b","Open **Mock Practice**. It has an HR interview, a technical interview, aptitude, multiple choice and coding tests.",(("Open Mock Practice","mock-practice"),)))]


def intent(message):
    """The record the message asks for, or None."""
    text = message.strip()
    if any(p.search(text) for p,_,_ in HOW):
        return "how"
    for kind,pattern,strict in ASKS:
        if pattern.search(text) and not (strict and ADVICE.search(text)) and not (kind in ("jobs","tests","applications","today","match") and OTHER.search(text)):
            return kind
    return None


def link(label, path):
    return f"[{label}]({PAGE}{path})"


def moment(value):
    if isinstance(value,str):
        value = datetime.fromisoformat(value.replace("Z","+00:00"))
    return value if value is None or value.tzinfo else value.replace(tzinfo=timezone.utc)


def when(value, zone=None):
    """A time in the given timezone, with its name. RecruitO uses India time where nothing else was chosen."""
    try:
        place = ZoneInfo(zone or INDIA)
    except (ZoneInfoNotFoundError,ValueError):
        zone,place = INDIA,ZoneInfo(INDIA)
    at = moment(value).astimezone(place)
    return f"{at:%a} {at.day} {at:%b %Y}, {at:%I:%M %p}".replace(", 0",", ")+(" India time" if (zone or INDIA)==INDIA else f" ({zone})")


def day(value):
    return f"{value.day} {value:%b %Y}"


def many(n, word):
    return f"{n} {word}{'' if n==1 else 's'}"


def place(item):
    return f"{item['job']['title']} at {item['company']}"


def hiring(db):
    from app.services.hiring import teams
    return teams.ready(db)


def sent(db, user):
    return db.query(m.Application).options(joinedload(m.Application.job).joinedload(m.Job.company)).filter_by(user_id=user.id).order_by(m.Application.created_at.desc(),m.Application.id.desc()).all()


def name(app):
    company = app.job.company.name if app.job and app.job.company else None
    return (app.job.title if app.job else "Job")+(f" at {company}" if company else "")


def meetings(db, user, application=None):
    """Interviews that are still to come, soonest first."""
    from app.services.hiring import rounds
    q = db.query(m.Interview).filter(m.Interview.user_id==user.id,m.Interview.status==m.InterviewStatusEnum.scheduled)
    if application:
        q = q.filter(m.Interview.application_id==application.id)
    now = datetime.now(timezone.utc)
    found = [r for r in rounds.views(db,q.limit(100).all(),True) if r["at"]]
    ahead = [r for r in found if moment(r["at"])>=now]
    return sorted(ahead,key=lambda r:moment(r["at"]))


def next_meeting(db, user):
    """The application behind "my interview", when only one application has an interview coming up."""
    if not hiring(db):
        return None
    found = {r["application"] for r in meetings(db,user)}
    return db.get(m.Application,found.pop()) if len(found)==1 else None


def open_tests(db, user):
    """Company tests that are not finished and still open."""
    now = datetime.utcnow()
    rows = db.query(m.AssessmentAssignment,m.Assessment,m.Company.name).join(m.Assessment,m.Assessment.id==m.AssessmentAssignment.assessment_id).outerjoin(m.Company,m.Company.id==m.Assessment.company_id).filter(
        m.AssessmentAssignment.candidate_id==user.id,m.AssessmentAssignment.status!=m.AssessmentAssignmentStatusEnum.submitted,m.Assessment.status==m.CompanyAssessmentStatusEnum.published).all()
    found = [(a,t,c) for a,t,c in rows if t.ends_at is None or t.ends_at>now]
    return sorted(found,key=lambda x:x[1].ends_at or datetime.max)


def interviews(db, user, application):
    if not hiring(db):
        return None
    rows = meetings(db,user,application)
    if not rows:
        about = f" for {name(application)}" if application else ""
        return f"You have no upcoming interview{about}. When a company schedules one, it appears on the Interview page and in your notifications.\n\n"+link("Open Interview","interview")
    lines = []
    for i,r in enumerate(rows[:4]):
        lines.append((f"Your next interview is **{when(r['at'],r['timezone'])}**.\n" if i==0 else "")+f"**{place(r)}**")
        lines.append(f"- {r['label']}, round {r['round']}, {r['minutes']} minutes"+(f"\n- Time: {when(r['at'],r['timezone'])}" if i else ""))
        if r["venue"]:
            lines.append("- Place: "+r["venue"])
        elif r["mode"]=="video" or r["link"]:
            lines.append("- By video. "+("The link is on the Interview page." if r["link"] else "The company has not added a link yet."))
        if r["panel"]:
            lines.append("- With "+", ".join(r["panel"]))
        lines.append("- "+{"accepted":"You accepted it.","pending":"**You have not answered yet.** Accept it or ask for another time."}.get(r["response"],"Your answer: "+str(r["response"]).replace("_"," ")+"."))
    return "\n".join(lines)+"\n\n"+link("Open Interview","interview")


def offers(db, user, application):
    if not hiring(db):
        return None
    from app.services.hiring import offers as service
    rows = [o for o in service.listing(db,user=user.id) if not application or o["application"]==application.id]
    if not rows:
        return "You have no offer yet. When a company sends one, it appears under Offers and Joining and in your notifications.\n\n"+link("Open Offers and Joining","offers")
    words = dict(issued="waiting for your answer",accepted="you accepted it",declined="you declined it",withdrawn="withdrawn by the company",expired="expired",revising="the company is changing it")
    lines = [f"You have {many(len(rows),'offer')}."]
    for o in rows[:5]:
        lines.append(f"- **{place(o)}**: {words.get(o['status'],o['status'].replace('_',' '))}"+(f", answer by {when(o['expires'])}" if o["status"]=="issued" and o["expires"] else "")+".")
    return "\n".join(lines)+"\n\n"+link("Open Offers and Joining","offers")


def joining(db, user, application):
    if not hiring(db):
        return None
    from app.services.hiring import offers as service
    rows = [r for r in service.joining(db,user=user.id) if not application or r["application"]==application.id]
    if not rows:
        return "You have no joining steps yet. They start after you accept an offer.\n\n"+link("Open Offers and Joining","offers")
    lines = []
    for r in rows[:3]:
        state = {"planned":"Please confirm this date.","confirmed":"You confirmed it.","change_requested":"You asked for another date"+(f", {day(r['proposed'])}." if r["proposed"] else "."),"joined":"You have joined.","withdrawn":"This joining was withdrawn."}.get(r["status"],"")
        lines.append((f"Your joining date is **{day(r['day'])}** for **{r['job']} at {r['company']}**. " if r["day"] else f"**{r['job']} at {r['company']}** has not set a joining date yet. ")+state)
        mine = [i for i in r["items"] if i["side"]=="candidate" and i["status"] in ("open","returned","pending")]
        if mine and r["status"] not in ("joined","withdrawn"):
            lines.append(f"Still to do ({len(mine)}):")
            lines += [f"- {i['title']}"+(" (sent back to you)" if i["status"]=="returned" else "")+("" if i["required"] else " (optional)") for i in mine[:8]]
        elif r["items"] and r["status"] not in ("joined","withdrawn"):
            lines.append("Nothing on the checklist is waiting for you.")
    return "\n".join(lines)+"\n\n"+link("Open Joining","offers?view=joining")


def said(text):
    """The recorded action in full words."""
    for action,words in ((": accept","you accepted"),(": decline","you declined"),(": request reschedule","you asked for another time")):
        if text.startswith("Interview round") and text.endswith(action):
            return text.removesuffix(action)+": "+words
    return text


def applications(db, user, application):
    if application and hiring(db):
        from app.services.hiring import tracking
        t = tracking.candidate(db,user,application.id)
        here = next((s for s in t["stages"] if s["status"]=="current"),None)
        lines = [f"**{name(application)}**: {t['status']}"+(f", now at the stage **{here['name']}**." if here else ".")]
        if t["pending"]:
            lines += ["Waiting for you:"]+[f"- {p['text']}"+(f", until {when(p['due'])}" if p["due"] else "") for p in t["pending"]]
        elif t["can_withdraw"]:
            lines.append("Nothing is waiting for you. The next step is with the company.")
        if t["events"]:
            lines.append("Latest updates:")
            lines += [f"- {day(e['at'].astimezone(ZoneInfo(INDIA)))}: {said(e['text'])}" for e in t["events"][-3:][::-1]]
        return "\n".join(lines)+"\n\n"+link("Open Applications","applications")
    rows = [application] if application else sent(db,user)
    if not rows:
        return "You have not applied to a job yet.\n\n"+link("Browse Jobs","jobs")
    lines = [f"You have {many(len(rows),'application')}."]+[f"- **{name(a)}**: {a.status.value}, applied {day(a.created_at)}" for a in rows[:10]]
    if len(rows)>10:
        lines.append(f"The other {len(rows)-10} are on the Applications page.")
    return "\n".join(lines)+"\n\n"+link("Open Applications","applications")


def match(db, user, application):
    rows = [application] if application else sent(db,user)
    if not rows:
        return "You have no application to compare yet.\n\n"+link("Browse Jobs","jobs")
    scored = sorted((a for a in rows if a.match_score is not None),key=lambda a:-a.match_score)
    if not scored:
        return "None of these applications has an ATS match score yet.\n\n"+link("Open Applications","applications")
    top = scored[0]
    lines = [f"**{name(top)}** has an ATS match of **{top.match_score}%**."] if application or len(scored)==1 else [f"Your best ATS match is **{name(top)}** with **{top.match_score}%**."]+[f"- {name(a)}: {a.match_score}%" for a in scored[1:8]]
    lines.append("The score compares your resume text with the job's requirements. It does not say how likely you are to be hired.")
    return "\n".join(lines)+"\n\n"+link("Open Applications","applications")


def tests(db, user, application):
    rows = open_tests(db,user)
    if not rows:
        return "You have no company test waiting for you.\n\n"+link("Practice instead","mock-practice")
    now = datetime.utcnow()
    lines = [f"{many(len(rows),'company test')} waiting for you:"]
    for a,t,c in rows[:8]:
        state = "started, not submitted" if a.status==m.AssessmentAssignmentStatusEnum.in_progress else f"opens {when(t.starts_at)}" if t.starts_at and t.starts_at>now else "not started"
        lines.append(f"- **{t.title}**"+(f" from {c}" if c else "")+f": {state}"+(f", {t.duration_minutes} minutes" if t.duration_minutes else "")+(f", closes {when(t.ends_at)}" if t.ends_at else ""))
    return "\n".join(lines)+"\n\n"+link("Open Company Assessments","company-assessments")


def results(db, user, application):
    from app.services.rag_chat import _practice_notes
    notes = _practice_notes(db,user.id)
    if not notes:
        return "You have no test or practice result yet.\n\n"+link("Open Mock Practice","mock-practice")
    own,company = [n for n in notes if not n.startswith("Company assessment")],[n for n in notes if n.startswith("Company assessment")]
    lines = (["Your recent practice, newest first in each kind:"]+["- "+n for n in own] if own else [])
    if company:
        lines += ["Company tests:"]+["- "+n.removeprefix("Company assessment: ").replace(" (private results unavailable)","") for n in company]+["Companies keep these results private, so I cannot see your score."]
    return "\n".join(lines)+"\n\n"+link("Open Mock Practice","mock-practice")


def invitations(db, user, application):
    if not hiring(db):
        return None
    from app.services.hiring import invitations as service
    rows = service.mine(db,user)
    waiting = [r for r in rows if r["status"]=="pending"]
    if not waiting:
        return ("No invitation is waiting for your answer." if rows else "No company has invited you yet. Companies can invite you when your profile is visible to them.")+"\n\n"+(link("Open Company Invitations","invitations") if rows else link("Open Discoverability","discoverability"))
    lines = [f"{many(len(waiting),'invitation')} waiting for your answer:"]+[f"- **{r['job']['title']}** from {r['company']['name']}, answer by {when(r['expires'])}" for r in waiting[:6]]
    return "\n".join(lines)+"\n\n"+link("Open Company Invitations","invitations")


def jobs(db, user, application):
    from app.services import job_feed
    try:
        with db.begin_nested():
            _,items,_ = job_feed.ranked(db,user)
            best = [i for i in items if i["eligible"]!="blocked"][:12]
            cards = {c["id"]:c for c in job_feed.cards(db,user.id,[i["job"] for i in best])}
    except Exception:       # The job list needs its own tables. Without them the Jobs page still works.
        return None
    best = [i for i in best if i["job"] in cards and not cards[i["job"]]["applied"] and cards[i["job"]]["state"]=="open"][:3]
    if not best:
        return "I found no open job that you have not applied to yet. Add your skills and target role so that new jobs can be matched.\n\n"+link("Browse Jobs","jobs")+"\n"+link("Open Profile","profile")
    lines = ["These open jobs fit your profile best right now:"]
    for i in best:
        c = cards[i["job"]]
        lines.append(f"**{c['title']}**"+(f" at {c['company']}" if c["company"] else "")+(f", {c['location']}" if c["location"] else ""))
        lines += ["- "+w for w in i["why"][:2]]
        if i["lack"]:
            lines.append("- Not shown in your profile yet: "+", ".join(i["lack"][:4]))
    lines.append("The order compares your profile with each job. It is not a chance of being hired.")
    return "\n".join(lines)+"\n\n"+link("Browse Jobs","jobs")


def gaps(user):
    return [word for word,value in (("your name",user.name),("your phone number",user.phone),("your career category",user.category),("your skills",user.skills)) if not value]


def profile(db, user, application):
    lack = gaps(user)
    resume = db.query(m.Resume.id).filter_by(user_id=user.id).first()
    if not lack and resume:
        return "Your profile is complete: name, phone number, career category, skills and a resume are all there.\n\n"+link("Open Profile","profile")
    lines = [f"Your profile is {100-25*len(lack)}% complete."]+(["Still missing:"]+["- "+x for x in lack] if lack else [])
    if not resume:
        lines.append("You have no resume yet. Most job matches depend on it.")
    return "\n".join(lines)+"\n\n"+link("Open Profile","profile")+("" if resume else "\n"+link("Open Resume","resume"))


def waiting(db, user):
    """[(text, page label, path)] for everything that waits for this person."""
    out = []
    if hiring(db):
        from app.services.hiring import invitations as invited, offers as service
        for o in service.listing(db,user=user.id):
            if o["status"]=="issued":
                out.append((f"Answer the offer for **{place(o)}**"+(f" by {when(o['expires'])}" if o["expires"] else ""),"Open Offers and Joining","offers"))
        for r in service.joining(db,user=user.id):
            if r["status"] in ("joined","withdrawn"):
                continue
            if r["status"]=="planned" and r["day"]:
                out.append((f"Confirm your joining date, {day(r['day'])}, for **{r['job']}**","Open Joining","offers?view=joining"))
            mine = [i["title"] for i in r["items"] if i["side"]=="candidate" and i["status"] in ("open","returned","pending")]
            if mine:
                out.append((f"Finish {many(len(mine),'joining item')}: {', '.join(mine[:4])}","Open Joining","offers?view=joining"))
        for x in meetings(db,user)[:3]:
            out.append((("Answer the interview invitation" if x["response"]=="pending" else "Get ready for the interview")+f" for **{place(x)}**, {when(x['at'],x['timezone'])}","Open Interview","interview"))
    for a,t,_ in open_tests(db,user)[:4]:
        out.append((f"Finish the test **{t.title}**"+(f" before {when(t.ends_at)}" if t.ends_at else ""),"Open Company Assessments","company-assessments"))
    if hiring(db):
        for r in invited.mine(db,user):
            if r["status"]=="pending":
                out.append((f"Answer the invitation for **{r['job']['title']}** from {r['company']['name']}","Open Company Invitations","invitations"))
    return out


def today(db, user, application):
    todo = waiting(db,user)
    lack = gaps(user)
    if lack:
        todo.append(("Add "+", ".join(lack)+" to your profile","Open Profile","profile"))
    if not db.query(m.Resume.id).filter_by(user_id=user.id).first():
        todo.append(("Upload your resume","Open Resume","resume"))
    if not todo:
        return "Nothing is waiting for you today. A good use of the time: apply to one more job that fits, or do one practice interview.\n\n"+link("Browse Jobs","jobs")+"\n"+link("Open Mock Practice","mock-practice")
    lines = [f"{many(len(todo),'thing')} to do, most urgent first:"]+[f"{n}. {text}" for n,(text,_,_) in enumerate(todo[:7],1)]
    pages = list(dict.fromkeys((label,path) for _,label,path in todo[:7]))[:3]
    return "\n".join(lines)+"\n\n"+"\n".join(link(*p) for p in pages)


READ = dict(interviews=interviews,offers=offers,joining=joining,applications=applications,match=match,tests=tests,results=results,invitations=invitations,jobs=jobs,profile=profile,today=today)
NEXT = dict(
    interviews=("How should I prepare for my interview?","What questions should I ask the interviewer?","How do I introduce myself?"),
    offers=("How do I negotiate salary?","What is left before I join?"),
    joining=("Do I have any offers?","How do I prepare for my first week?"),
    applications=("Which application has the best match?","When is my next interview?","How do I follow up on an application?"),
    match=("Which mandatory requirements are missing?","How can I improve my resume?"),
    tests=("How should I prepare for an assessment?","What did I score in my last test?"),
    results=("What should I practice based on my recent assessments?","Which jobs suit me?"),
    invitations=("Which jobs suit me?","Who can see my profile?"),
    jobs=("How can I improve my resume?","What is the status of my applications?"),
    profile=("How can I improve my resume?","Which jobs suit me?"),
    today=("When is my next interview?","What is the status of my applications?"),
    how=("What should I do today?","What can you do?"))


def answer(db: Session, user, message, application=None):
    """(kind, text) from the candidate's records, or None when the message asks for something else."""
    kind = intent(message)
    if kind is None:
        return None
    if kind=="how":
        text,links = next((t,l) for p,t,l in HOW if p.search(message.strip()))
        return kind,text+("\n\n"+"\n".join(link(*x) for x in links) if links else "")
    if re.search(r"\b(?:applications|offers|interviews|all)\b",message,re.I):
        application = None      # The plural asks for everything, also in a conversation about one job.
    text = READ[kind](db,user,application)
    text = text and re.sub(r"\n+(?=\*\*)","\n\n",text)      # Every part with a bold name stands on its own.
    return (kind,text) if text else None


def starters(db, user, application=None):
    """Up to six first questions that fit what is really in the account."""
    if application:
        return ["What is the status of this application?","Which mandatory requirements are missing?","How should I prepare for this role?","Which resume version should I use for this job?","Which projects should I highlight?","How do I introduce myself in the interview?"]
    out = ["What should I do today?"]
    if hiring(db):
        from app.services.hiring import offers as service
        ahead = meetings(db,user)
        if ahead:
            out += ["When is my next interview?",f"How should I prepare for {place(ahead[0])}?"]
        if any(o["status"]=="issued" for o in service.listing(db,user=user.id)):
            out.append("Do I have any offers?")
        if any(r["status"] not in ("joined","withdrawn") for r in service.joining(db,user=user.id)):
            out.append("What is left before I join?")
    if open_tests(db,user):
        out.append("Do I have any pending tests?")
    if db.query(m.Application.id).filter_by(user_id=user.id).first():
        out.append("What is the status of my applications?")
    out += ["Which jobs suit me?","How can I improve my resume?","Which mandatory requirements are missing?","How do I prepare for an HR interview?","How do I introduce myself?","What can you do?"]
    return out[:6]

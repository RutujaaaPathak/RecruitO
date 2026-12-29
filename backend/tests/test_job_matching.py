"""Pure job discovery logic. Synthetic text only, no database and no external service."""
from datetime import date

import pytest

from app.services import job_candidate as people, job_feed as feed, job_fields as fields, job_score as scoring, job_search as search, resume_structure as structure
from test_resume_intelligence import RESUME

TODAY = date(2026,12,25)


def listing(title="Backend Engineer", location="Pune", kind="Full-time", experience="0-2 years", pay="6 LPA", skills=("Python","PostgreSQL"), description="", details=None):
    return fields.read(title,location,kind,experience,pay,list(skills),description,details)


def job(n=1, age=1, company=1, title="Backend Engineer", **k):
    return dict(id=n,company=company,title=title,age=age,views=0,embedding=None,facts=listing(title=title,**k))


@pytest.mark.parametrize("text,monthly",[("12-18 LPA",(100000,150000)),("5 LPA",(41666.67,41666.67)),("₹15,000 per month",(15000,15000)),("Rs. 20,000 - 30,000 pm",(20000,30000)),
    ("up to 6 LPA",(None,50000)),("₹3 lakh to 6 lakh per year",(25000,50000)),("Unpaid",(0,0)),("15k",(None,None)),("$5000 per month",(None,None)),("Not specified",(None,None)),("Competitive",(None,None)),("",(None,None))])
def test_pay_is_read_but_never_guessed(text, monthly):
    low,high,currency,period,note = fields.salary(text)
    assert fields.monthly(low,high,currency,period)==monthly
    if text in ("15k","$5000 per month"):
        shown = fields.pay(dict(salary_min=low,salary_max=high,currency=currency,period=period))
        assert shown and ("not stated" in shown)==(text=="15k")
    assert bool(note)==(text=="15k")


@pytest.mark.parametrize("kind,title,expected",[("Internship","Analyst","internship"),("Full time ","AI developer","full_time"),(None,"Data Analyst Intern","internship"),(None,"Internal Auditor",None),
    (None,"International Sales",None),("Full-time","Internship Program Manager","full_time"),("Contract","Tester","contract"),("Part time","Writer","part_time"),(None,"Engineer",None),("Full-time / Internship","Trainee","internship")])
def test_employment_type(kind, title, expected):
    assert fields.employment(kind,title)==expected


def test_other_facts():
    assert fields.mode("Hybrid - Pune")=="hybrid" and fields.places("Hybrid - Pune")==["pune"]
    assert fields.mode("This role is not remote") is None and fields.stated_mode("Run a hybrid cloud and remote servers") is None
    assert fields.stated_mode("This is a fully remote role") =="remote"
    assert fields.places("Bangalore, India")==["bengaluru"] and fields.places("Not specified")==[] and fields.places("Remote")==[]
    assert fields.near(["mumbai"],["kalyan"]) and not fields.near(["kalyan"],["mumbai"])
    assert fields.graduation("For the 2026 or 2027 batch")==(2026,2027) and fields.graduation("Founded in 2019, budget for 2025")==(None,None)
    f = listing(pay="15k",location=None,kind=None,skills=())
    assert any("monthly or yearly" in n for n in f["notes"]) and any("employment type" in n for n in f["notes"]) and any("requirements are unknown" in n for n in f["notes"])


def test_employer_fields_win_as_a_group():
    f = listing(pay="5 LPA",details=dict(salary_min=20000,salary_max=25000,currency="INR",period="month",mode="hybrid"))
    assert (f["monthly_min"],f["monthly_max"],f["mode"])==(20000,25000,"hybrid") and f["sources"]["salary_min"]=="employer" and f["sources"]["years_min"]=="listing"
    half = listing(pay="5-9 LPA",details=dict(salary_min=30000,currency="INR",period="month"))
    assert half["salary_max"] is None and half["monthly_min"]==30000      # The old text does not fill the gap.


def test_example_sentence():
    f,_ = search.parse("Find remote data analyst internships for a 2027 graduate with Python and SQL knowledge paying at least ₹15,000 per month.")
    assert f==dict(role="data analyst",skills=["python","sql"],locations=[],salary=15000,experience=None,graduation=2027,employment=["internship"],modes=["remote"])


@pytest.mark.parametrize("text,want",[
    ("backend developer jobs in Pune above 8 LPA",dict(role="backend developer",locations=["pune"],salary=66666.67)),
    ("react developer with 2 years experience, hybrid, Bangalore",dict(role="react developer",skills=["react"],locations=["bengaluru"],experience=2,modes=["hybrid"])),
    ("fresher jobs in machine learning",dict(role=None,skills=["machine learning"],experience=0)),
    ("full time python jobs in Kolhapur for 2026 batch",dict(role=None,skills=["python"],locations=["kolhapur"],graduation=2026,employment=["full_time"])),
    ("not remote java jobs",dict(role=None,skills=["java"],modes=["hybrid","onsite"])),
    ("internships in data science",dict(role="data science",employment=["internship"])),
    ("jobs",dict(role=None,skills=[],salary=None))])
def test_sentences(text, want):
    f,_ = search.parse(text)
    assert {k:f[k] for k in want}==want


def test_unclear_amounts_are_explained():
    f,notes = search.parse("content writer 20k")
    assert f["salary"]==20000 and "read as per month" in notes[0]
    f,notes = search.parse("data scientist $5000 per month")
    assert f["salary"] is None and "rupees" in notes[0]
    f,_ = search.parse("top 10 companies hiring 2 testers")
    assert f["salary"] is None and f["experience"] is None


def test_model_may_only_repeat_the_sentence(monkeypatch):
    class Fake:
        def generate_json(self, *a, **k):
            return dict(role="chief wizard",skills=["Mulesoft","Kafka"],locations=["Paris"])
        def close(self):
            pass
    monkeypatch.setattr(search,"build_company_provider",Fake)
    f,_ = search.parse("openings with mulesoft")
    assert search.suggest("openings with mulesoft",dict(f,role=None))=={"skills":["mulesoft"]}
    monkeypatch.setattr(search,"build_company_provider",lambda:1/0)
    assert search.suggest("x",f) is None


def test_skill_states_and_sources():
    content = structure.parse(RESUME)
    who = people.build(content,["Python","Docker","Kafka"],proven=dict(kafka=dict(reason="Your assessments are verified.",excerpts=[],project=None)),studied=["Kubernetes"],today=TODAY)
    state = lambda *n: people.skill(who,list(n))[0]
    assert state("python")=="shown" and state("docker")=="listed" and state("kafka")=="proven" and state("kubernetes")=="studied" and state("rust")=="missing"
    assert state("rust","python")=="shown"           # One of the alternatives is enough.
    doubt = people.build(content,["Python"],conflicts=["python"],today=TODAY)
    assert people.skill(doubt,["python"])[0]=="unsettled" and "disagrees" in people.skill(doubt,["python"])[1]
    assert who["graduation"]==2020 and who["graduation_from"]=="resume" and who["months"]==36


def test_eligibility_only_blocks_on_stated_rules():
    who = people.build(structure.parse(RESUME),today=TODAY)
    status = lambda **k: people.eligibility(who,listing(**k))[0]
    assert status(experience="2 years")=="ok" and status(experience="4 years")=="unclear" and status(experience="8 years")=="blocked" and status(experience=None)=="ok"
    assert status(details=dict(graduation_from=2026,graduation_to=2027))=="blocked" and status(details=dict(graduation_from=2019))=="ok"
    assert people.eligibility(people.build(today=TODAY),listing(experience="5 years"))[0]=="unclear"      # Unknown is not a failure.


def test_score_formula_and_missing_values():
    who = people.build(None,["Python"],prefs=dict(modes=["remote"]),today=TODAY)
    r = scoring.score(who,job(age=30))
    assert r["values"]==dict(coverage=pytest.approx(.2833,abs=1e-4),evidence=pytest.approx(.1167,abs=1e-4),meaning=None,role=None,preferences=scoring.PRIOR,freshness=.5,feedback=None)
    w = scoring.WEIGHTS
    assert abs(sum(w.values())-1)<1e-9
    # The date counts less, because little is known about how near this job is to the candidate's field.
    near = (w["coverage"]*r["values"]["coverage"]+(w["role"]+w["meaning"])*scoring.PRIOR)/(w["coverage"]+w["role"]+w["meaning"])/scoring.NEAR
    fresh = scoring.PRIOR+(.5-scoring.PRIOR)*near
    expected = w["coverage"]*(.25*2+scoring.PRIOR)/3+w["evidence"]*scoring.PRIOR/3+(w["meaning"]+w["role"]+w["feedback"]+w["preferences"])*scoring.PRIOR+w["freshness"]*fresh
    assert r["score"]==pytest.approx(expected,abs=1e-4)
    # Leaving out a fact never beats stating a good one.
    good = scoring.score(who,job(location="Remote"))["score"]
    assert good>scoring.score(who,job(location=None))["score"]>scoring.score(who,job(details=dict(mode="onsite")))["score"]


def test_deadline_moment():
    from datetime import datetime, timezone
    from app.services import deadlines
    at = lambda *v: datetime(*v,tzinfo=timezone.utc)
    assert deadlines.closes(date(2026,12,28))==at(2026,12,28,18,30)                        # The end of the day in India.
    assert deadlines.closes(date(2026,12,28),"UTC")==at(2026,12,29)
    assert deadlines.closes(date(2026,1,15),"America/New_York")==at(2026,1,16,5)           # Winter
    assert deadlines.closes(date(2026,7,15),"America/New_York")==at(2026,7,16,4)           # Daylight saving
    assert deadlines.known("Asia/Kolkata") and not deadlines.known("India") and not deadlines.known("../etc")


def test_preferences_do_not_lift_other_fields():
    use = lambda topic,wish: scoring.counted(dict(coverage=topic,evidence=0.,meaning=topic,role=topic,preferences=wish,freshness=1.,feedback=None))
    assert use(.8,1.)["preferences"]==1 and use(.6,1.)["freshness"]==1                 # In the candidate's field they count in full.
    assert use(0.,1.)["preferences"]==scoring.PRIOR and use(.3,1.)["preferences"]==pytest.approx((1+scoring.PRIOR)/2)
    assert use(0.,0.)["preferences"]==use(1.,0.)["preferences"]==0                    # A misfit always counts.
    cold = scoring.counted(dict.fromkeys(scoring.WEIGHTS)|dict(preferences=1.,freshness=1.),False)
    assert cold["preferences"]==cold["freshness"]==1 and cold["coverage"]==scoring.PRIOR


def test_evidence_beats_a_claim():
    proof = dict(reason="Checked.",excerpts=[],project=None)
    claim = scoring.score(people.build(None,["Python","PostgreSQL"],today=TODAY),job())
    shown = scoring.score(people.build(None,[],proven=dict(python=proof,postgresql=proof),today=TODAY),job())
    assert shown["score"]>claim["score"] and claim["proof"]==0 and shown["proof"]==1


def test_cold_start_uses_preferences_and_date():
    who = people.build(prefs=dict(employment=["internship"]),today=TODAY)
    assert people.empty(who)
    rows = [scoring.score(who,job(1,age=1)),scoring.score(who,job(2,age=1,kind="Internship")),scoring.score(who,job(3,age=90,kind="Internship"))]
    assert [r["job"] for r in sorted(rows,key=lambda r:-r["score"])]==[2,3,1] and all(r["values"]["coverage"] is None for r in rows)


def test_one_matched_skill_is_not_a_perfect_fit():
    who = people.build(None,["Python","PostgreSQL","FastAPI"],proven={n:dict(reason="Checked.",excerpts=[],project=None) for n in ("python","postgresql","fastapi")},today=TODAY)
    thin,full = scoring.score(who,job(skills=("Python",))),scoring.score(who,job(skills=("Python","PostgreSQL","FastAPI")))
    assert thin["share"]==full["share"]==1 and full["score"]>thin["score"]


def test_an_unchecked_rule_costs_nothing():
    who = people.build(None,["Python"],today=TODAY)
    assert scoring.score(who,job(details=dict(graduation_from=2027)))["factor"]==1 and scoring.score(people.build(structure.parse(RESUME),today=TODAY),job(experience="4 years"))["factor"]==.9


def test_no_listed_requirement_is_unknown_not_perfect():
    who = people.build(None,["Python"],today=TODAY)
    empty = scoring.score(who,job(skills=()))
    assert empty["values"]["coverage"] is None and empty["score"]<scoring.score(who,job(skills=("Python",)))["score"]


def test_diversity_and_novelty():
    item = lambda n,s,c,v=0: dict(job=n,score=s,company=c,views=v)
    v = {1:[1,0],2:[1,.01],3:[0,1]}
    assert [i["job"] for i in scoring.diversify([item(1,.8,1),item(2,.79,1),item(3,.7,2)],v)]==[1,3,2]
    assert [i["job"] for i in scoring.diversify([item(1,.8,1),item(2,.79,2),item(3,.2,3)],{})]==[1,2,3]
    assert [i["job"] for i in scoring.diversify([item(1,.70,1,3),item(2,.69,2)],{})][0]==2
    assert scoring.diversify([],{})==[]


def test_a_job_appears_once_on_the_page():
    names = list(feed.SECTIONS)
    items = [dict(job=n,sections=names) for n in range(40)]
    belongs,out = feed.allocate(items)
    used = [i["job"] for v in out.values() for i in v]
    assert len(used)==len(set(used)) and all(len(v)==40 for v in belongs.values()) and all(out.values())


def test_feedback_moves_similar_jobs():
    assert scoring.taste(([1,0],None),[1,0])>.5>scoring.taste((None,[1,0]),[1,0]) and scoring.taste(None,[1,0]) is None


def test_internal_words_are_not_shown():
    who = people.build(structure.parse(RESUME),["Docker"],prefs=dict(roles=["Backend Engineer"],locations=["Pune"]),today=TODAY)
    j = job(skills=("Python","PostgreSQL","Docker"))
    r = scoring.score(who,j)
    text = " ".join(scoring.reasons(who,r,j))
    assert "Python" in text and "target role" in text and "location" in text and not any(w in text.lower() for w in ("chance","probability","none","hire"))

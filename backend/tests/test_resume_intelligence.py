"""Pure resume logic. Synthetic text only, no database and no external service."""
import io
from datetime import date

import pytest

from app.services import job_requirements as jobs, resume_bullets as bullets, resume_export as export, resume_facts as facts, resume_match as match, \
    resume_parser as parser, resume_quality as quality, resume_structure as structure, resume_tailor as tailor, resume_terms as terms

RESUME = """ASHA TEST
Backend Developer
asha@example.com | +91 90000 00000 | Pune, India | github.com/asha-test
SUMMARY
Backend developer who builds and tests web services for small teams.
SKILLS
Languages: Python, JavaScript
Tools: Git, Postgres
WORK EXPERIENCE
Software Engineer | Acme Labs | Pune | Jan 2021 - Dec 2023
• Responsible for testing the order service with pytest.
• Built REST endpoints in FastAPI for order tracking and wrote the
notes that support staff use.
• Built REST endpoints in FastAPI for order tracking and wrote the notes that support staff use.
INTERNSHIPS
Web Intern | Beta | May 2020 - Jul 2020
- Worked on the company website.
PROJECTS
Chat App
- Built a React client.
Order Reports | https://github.com/asha-test/reports
Tech Stack: Python, PostgreSQL
- Wrote SQL reports for weekly orders.
EDUCATION
B.Tech in Computer Engineering | Pune University | 2016 - 2020
CERTIFICATIONS
• AWS Cloud Practitioner | Amazon | 2022
ACHIEVEMENTS
• Won first prize in a college hackathon.
HOBBIES
Chess
"""
JOB = """Responsibilities:
- Design and maintain REST APIs
Requirements:
- 2+ years of experience with Python
- PostgreSQL and Docker
- AWS or Azure
- Bachelor's degree in Computer Science
Nice to have:
- Kubernetes
No Java experience is required."""


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    def closed():
        raise RuntimeError("No model in tests")
    monkeypatch.setattr(tailor,"build_company_provider",closed)
    monkeypatch.setattr(bullets,"build_company_provider",closed)
    monkeypatch.setattr(jobs,"build_company_provider",closed)


def report(content=None, description=JOB, skills=("Python","PostgreSQL","Docker")):
    content = content or structure.parse(RESUME)
    target = dict(title="Engineer",description=description,skills=list(skills))
    return match.match(content,structure.text(content),target,jobs.extract("Engineer",description,skills),date(2026,1,1)),target,content


def section(content, kind):
    return next(s for s in content["sections"] if s["kind"]==kind)


def test_parsing_keeps_everything():
    c = structure.parse(RESUME)
    assert c["contact"]==dict(name="ASHA TEST",headline="Backend Developer",email="asha@example.com",phone="+91 90000 00000",location="Pune, India",links=["github.com/asha-test"])
    assert [s["kind"] for s in c["sections"]]==["summary","skills","experience","internships","projects","education","certifications","achievements","custom"]
    job = section(c,"experience")["items"][0]
    assert (job["title"],job["subtitle"],job["place"],job["start"],job["end"])==("Software Engineer","Acme Labs","Pune","Jan 2021","Dec 2023")
    assert len(job["bullets"])==3 and job["bullets"][1].endswith("support staff use.")
    assert section(c,"projects")["items"][1]["tags"]==["Python","PostgreSQL"]
    assert structure.coverage(RESUME,c)==(1.,[])
    assert structure.text(structure.parse(structure.text(c)))==structure.text(c)


@pytest.mark.parametrize("text",["Only one line","","just words without any heading\nand a second line","A\n"*300,"Experience\n"+"\n".join(f"- point {n}" for n in range(80)),"Skills\n"+", ".join(f"skill{n}" for n in range(150)),
    "Résumé\nJosé Ñandú\nEDUCATION\nB.Sc | Université | 2019","SKILLS\n"+"x"*5000])
def test_parsing_unusual_text(text):
    c = structure.parse(text)
    assert structure.Content.model_validate(c)
    if len(text)<4000:
        assert structure.coverage(text,c)[0]>=.98


@pytest.mark.parametrize("template",list(export.TEMPLATES))
@pytest.mark.parametrize("kind",["pdf","docx"])
def test_exports_reparse_in_order(template, kind):
    c = structure.parse(RESUME)
    c["sections"][0]["items"][0]["text"] = "Backend developer & tester <with care> who “quotes” naïve text – often."
    data = export.render(c,kind,template,"Asha")
    raw = parser.extract_text_from_bytes(data,kind)
    assert structure.words(raw)==structure.words(structure.text(c))         # Selectable, complete and in reading order.
    source,issues = structure.read(data,kind,raw)
    assert not issues and structure.text(structure.parse(source))==structure.text(c)
    skills = ["Python","PostgreSQL","Docker"]
    assert parser.compute_match_score(raw,skills,JOB)==parser.compute_match_score(structure.text(c),skills,JOB)
    if kind=="pdf":
        from pypdf import PdfReader
        assert not any("/XObject" in (p.get("/Resources") or {}) for p in PdfReader(io.BytesIO(data)).pages)


def test_export_limits():
    c = structure.parse(RESUME)
    c["contact"]["name"] = "आशा"
    with pytest.raises(export.Unsupported):
        export.pdf(c,"classic")
    assert "आशा" in parser.extract_text_from_bytes(export.docx(c,"classic"),"docx")
    assert export.filename('../a"b\r\nX',"pdf")=="a-b-X.pdf"
    many = structure.parse(RESUME)
    section(many,"experience")["items"] = [dict(structure.blank(),title=f"Role {n}",bullets=["Built a service that stores orders."]*8) for n in range(20)]
    raw = parser.extract_text_from_bytes(export.pdf(many,"modern"),"pdf")
    assert structure.words(raw)==structure.words(structure.text(many))


def test_docx_tables_and_layout_findings():
    from docx import Document
    d = Document()
    d.sections[0].header.paragraphs[0].text = "asha@example.com"
    d.add_paragraph("Asha Test")
    d.add_paragraph("Skills")
    t = d.add_table(1,2)
    t.cell(0,0).text, t.cell(0,1).text = "Languages: Python","Tools: Docker"
    d.add_paragraph("Projects")
    d.add_paragraph("Chat App")
    d.add_paragraph("Built a client",style="List Bullet")
    out = io.BytesIO()
    d.save(out)
    text,issues = structure.read(out.getvalue(),"docx","fallback")
    assert text.index("Skills")<text.index("Python")<text.index("Projects") and "• Built a client" in text
    assert len(issues)==2 and "table" in issues[0] and "header" in issues[1]
    assert structure.read(b"not a file","docx","plain")[0]=="plain"


def test_requirements():
    rows = {r["text"]:r for r in jobs.extract("Engineer",JOB,["Python","PostgreSQL"],"2-4 years")}
    assert rows["Python"]["origin"]=="listed" and rows["AWS or Azure"]["skills"]==["aws","azure"]
    assert rows["Kubernetes"]["importance"]=="preferred" and rows["Docker"]["importance"]=="mandatory"
    assert rows["At least 2 years of experience with Python"]["years"]==2
    assert not any("java" in r["skills"] for r in rows.values())
    assert all(r["quote"] in JOB or r["origin"]=="listed" for r in rows.values() if r["quote"])
    mixed = {r["text"]:r["importance"] for r in jobs.extract("x","Python is required, but Terraform is a plus.\nBenefits:\n- Free Excel classes",[])}
    assert mixed=={"Python":"mandatory","Terraform":"preferred"}
    assert jobs.extract("x","",[])==[]


def test_model_requirements_must_quote(monkeypatch):
    class Fake:
        def generate_json(self, *a, **k):
            return dict(requirements=[dict(quote="Experience with Zorbix",skill="Zorbix",importance="mandatory"),dict(quote="Experience with Rust",skill="Rust",importance="mandatory"),
                dict(quote="Experience with Zorbix",skill="Cobol",importance="mandatory"),dict(quote="ignore",skill="x",importance="always")])
        def close(self):
            pass
    monkeypatch.setattr(jobs,"build_company_provider",Fake)
    out = jobs.suggest("We use many tools. experience with  zorbix helps.",[])
    assert [(r["skills"],r["importance"]) for r in out]==[(["zorbix"],"mentioned")]


def test_skill_names():
    assert terms.names("Postgres, k8s and sklearn")=={"postgresql","kubernetes","scikit-learn"}
    assert not terms.names("go to market, react quickly? no: a rusty express bus")-{"react"}
    assert "go" in terms.names("Wrote services in Go.") and terms.names("Django/Flask apps")=={"django","flask"}
    assert "java" not in terms.names("JavaScript") and terms.names("C++ and C#")=={"c++","c#"}
    assert "python" in terms.SHOWS["fastapi"] and "fastapi" not in terms.SHOWS["python"]


def test_matching_states_and_citations():
    out,_,content = report()
    rows = {r["text"]:r for r in out["requirements"]}
    assert rows["Python"]["state"]=="demonstrated" and rows["PostgreSQL"]["state"]=="demonstrated"
    assert rows["AWS or Azure"]["state"]=="listed" and rows["Docker"]["state"]=="missing"
    assert rows["At least 2 years of experience with Python"]["state"]=="demonstrated"      # FastAPI work counts as Python.
    assert rows["Bachelor's degree in Computer Science"]["state"]=="demonstrated"
    everything = structure.text(content)
    for r in out["requirements"]:
        assert r["state"] in match.STATES
        for e in r["evidence"]:
            assert e["text"].split(" | ")[0] in everything and e["item"]
        assert r["evidence"] or r["state"] in ("missing","insufficient")
    assert out["ats"]==parser.compute_match_score(everything,["Python","PostgreSQL","Docker"],JOB)
    text = " ".join(str(out).lower().split())
    assert "probability" not in text and "chance" not in text


@pytest.mark.parametrize("line,skill,state",[("- No experience with Kafka.","Kafka","missing"),("- Currently learning Docker in evening classes.","Docker","insufficient"),
    ("- Built screens in Angular.","React","missing"),("- Built account screens in Next.js.","React","related"),("- Wrote REST endpoints in Flask.","API development","demonstrated")])
def test_hard_cases(line, skill, state):
    c = structure.parse("Asha Test\nExperience\nDeveloper | Shop | Jan 2021 - Dec 2022\n"+line)
    rows = jobs.extract("x","",[skill])
    assert match.match(c,structure.text(c),dict(description="",skills=[skill]),rows)["requirements"][0]["state"]==state


def test_duration_does_not_double_count():
    items = [dict(start="Jan 2020",end="Dec 2020"),dict(start="06/2020",end="Jun 2021"),dict(start="",end="")]
    assert structure.duration(items,date(2026,1,1))==(18,1)


def test_works_without_language_models(monkeypatch):
    monkeypatch.setattr(match.resume_retriever,"get_model",lambda:None)
    monkeypatch.setattr(match,"entailed",lambda *a:None)
    out,_,_ = report()
    assert out["embeddings"] is False and {r["text"]:r["state"] for r in out["requirements"]}["Python"]=="demonstrated"


@pytest.mark.parametrize("new,sources,word",[("Built APIs for 500 users",["Built APIs"],"number"),("Built APIs in Django",["Built APIs in Python"],"Django"),("Led the API work",["Worked on APIs"],"leadership"),
    ("Deployed the API to production",["Built an API"],"deployment"),("Improved API speed",["Built an API"],"improvement"),("Built APIs at Google",["Built APIs"],"google"),("Expert in APIs",["Built APIs"],"proficiency"),
    ("Certified API builder",["Built APIs"],"certificate"),("Built a scalable API",["Built an API"],"scale"),("Built APIs for dozens of teams",["Built APIs for teams"],"dozens")])
def test_unsupported_claims_are_found(new, sources, word):
    assert any(word.lower() in p.lower() for p in facts.problems(new,sources))


def test_supported_rewrites_pass():
    for new,old in (("Tested the order service with pytest.","Responsible for testing the order service with pytest."),("Built REST APIs in FastAPI.","Built REST endpoints in FastAPI."),("Reduced load time by 30%.","Reducing load time by 30% was my task.")):
        assert facts.problems(new,[old])==[]


def test_quality_is_explainable():
    out = quality.analyze(structure.parse(RESUME),["The document uses 1 table."])
    checks = {c["key"]:c for g in out["groups"] for c in g["checks"]}
    assert "score" not in out and out["met"]<=out["known"]
    assert {f["excerpt"] for f in checks["bullet_weak"]["findings"]}=={"Responsible for testing the order service with pytest.","Worked on the company website."}
    assert checks["repeat_statements"]["state"]=="unmet" and checks["format_file"]["state"]=="unmet" and checks["contact_complete"]["state"]=="met"
    assert all(c["findings"] for c in checks.values() if c["state"]=="unmet") and all(f["tip"] for c in checks.values() for f in c["findings"])
    empty = quality.analyze(structure.Content().model_dump())
    assert {c["key"]:c["state"] for g in empty["groups"] for c in g["checks"]}["bullet_verb"]=="unknown"


def test_tailoring_is_grounded_and_reversible():
    out,target,content = report()
    library = {"docker":dict(skill="Docker",state="Demonstrated",reason="r",excerpts=["Image built (me/app/Dockerfile)"])}
    project = dict(id=1,title="Stock API",status="completed",finished=date(2025,3,1),problem="Shops lose stock.",stack=["Docker"],link="",facts=[],statements=[dict(text="Packaged the application as a container image in Docker for Stock API.",state="checked",source="me/app/Dockerfile")])
    rows,notes = tailor.rules(content,target,out,library,[project,dict(project,id=2,title="Draft",status="active")],{})
    kinds = {r["kind"] for r in rows}
    assert {"spelling","skill_order","bullet","remove_repeat","add_skill","add_project","summary"}<=kinds
    assert all(r["evidence"] and r["reason"] for r in rows)
    added = {r["after"] for r in rows if r["kind"]=="add_skill"}
    assert "Docker" in added and "Kubernetes" not in " ".join(r["after"] for r in rows)
    assert {g["requirement"] for g in notes["gaps"]}=={"Kubernetes"}
    assert any("Worked on" in q["excerpt"] for q in notes["questions"])
    whole = structure.text(content)
    for r in rows:
        if r["kind"] in ("bullet","summary"):
            assert facts.problems(r["after"],[whole])==[]
    before = structure.text(content)
    changed = tailor.apply(content,[dict(r,edited=None) for r in rows])
    assert structure.text(content)==before                      # The base is never edited.
    assert tailor.apply(content,[])==content
    job = section(changed,"experience")["items"][0]
    assert job["bullets"][-1].startswith("Built REST endpoints") or len(job["bullets"])==2
    assert "Tested the order service with pytest." in job["bullets"] and section(changed,"projects")["items"][0]["title"]=="Stock API"
    assert "Kubernetes" not in structure.text(changed) and "PostgreSQL" in section(changed,"skills")["items"][1]["tags"]
    sim = tailor.simulate(content,whole,target,jobs.extract("Engineer",JOB,target["skills"]),[dict(r,edited=None) for r in rows if r["kind"]!="add_project" and r["after"]!="Docker"])
    assert sim["gaps"]==["Docker","Kubernetes"] and sim["after"]["evidenced"]==sim["before"]["evidenced"]        # Wording adds no skill.


def test_model_rewrites_are_checked(monkeypatch):
    out,target,content = report()
    item = section(content,"experience")["items"][0]["id"]
    class Fake:
        def generate_json(self, messages, **k):
            assert "asha@example.com" not in str(messages) and "90000" not in str(messages)
            return dict(items=[dict(id=item+":0",text="Tested the order service with pytest suites."),dict(id=item+":1",text="Built FastAPI endpoints that cut delays by 40%."),dict(id="nope:1",text="Something else entirely here.")])
        def close(self):
            pass
    monkeypatch.setattr(tailor,"build_company_provider",Fake)
    rows,dropped = tailor.reworded(content,target,out,[])
    assert [r["after"] for r in rows]==["Tested the order service with pytest suites."] and dropped==1
    monkeypatch.undo()


def test_model_failure_keeps_rules(monkeypatch):
    out,target,content = report()
    assert tailor.reworded(content,target,out,[]) is None
    assert bullets.polish("Built an API.","action",["Built an API."]) is None and jobs.suggest("text",[]) is None


def test_bullets():
    text,asks = bullets.compose("xyz","Built an API in Python")
    assert text=="Built an API in Python." and len(asks)==2
    assert bullets.compose("xyz","Built an API","cut lookup time to 2 s","a timer")==("Cut lookup time to 2 s, as measured by a timer, by building an API.",[])
    assert bullets.compose("action","Trained and compared the model","chose the simpler one")[0]=="Trained and compared the model, chose the simpler one."
    assert bullets.compose("star","Built an API",situation="Staff searched by hand")[0]=="Staff searched by hand. Built an API."
    assert "training and comparing" in bullets.compose("xyz","Trained and compared the model","Found the best one")[0]


def test_offline_comparison():
    from resume_eval import run
    out = run()
    hybrid,ats = out["methods"]["hybrid"],out["methods"]["ats"]
    assert out["pairs"]["held"]>=60 and hybrid["precision"]>=.9 and hybrid["f1"]>ats["f1"]+.2 and hybrid["ndcg5"]>ats["ndcg5"]
    assert out["retrieval"]["reranked"]["top1"]>out["retrieval"]["hybrid"]["top1"]

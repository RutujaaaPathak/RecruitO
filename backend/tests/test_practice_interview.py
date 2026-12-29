"""Practice interviews by HR section or skill. Synthetic data, no external services."""
import random

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory

from app import models as m
from app.services import practice_interview as p, resume_terms as terms, voice_interview
from test_interview_rounds import ANSWER, login, spoken_payload, synthetic_client

RESUME = "Asha Test\nasha@example.org\n- Built a Django project called LocalAtlas for 40 students.\nLed a team of four in the college hackathon\nPython, SQL"
ROOT = "/video-interviews"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    client, password = synthetic_client()
    login(client, password, 1)
    client.password = password
    return client


def start(client, **body):
    return client.post(ROOT, json=body)


def test_every_hr_bank_is_complete_and_about_people():
    for label, _, _, bank in p.SECTIONS.values():
        assert len(bank) == len({q for _, q in bank}) == 8, label
        for _, text in bank:
            assert "?" in text or text.endswith("."), text
            assert not terms.names(text) - terms.SOFT, text
    assert set(p.POPULAR) <= set(terms.LABEL.values())


def test_hr_covers_each_chosen_section_without_repeats():
    rows = p.hr(["teamwork", "about", "resume"], 8, RESUME, rng=random.Random(1))
    texts = [r["question_text"] for _, r, _ in rows]
    assert len(set(texts)) == 8 and texts[0].startswith("Tell me about yourself")
    assert list(dict.fromkeys(label for _, _, label in rows)) == ["About you", "From your resume", "Teamwork and conflict"]
    assert "asha@example.org" not in str(rows)
    # The resume line is shown to the candidate and never put in what the grader receives.
    assert not any("LocalAtlas" in r["template"] or "hackathon" in r["template"] for _, r, _ in rows)
    alone = [r["question_text"] for _, r, _ in p.hr(["resume"], 8, RESUME)]
    assert len(set(alone)) == 8 and any("LocalAtlas" in t for t in alone)


def test_a_new_interview_prefers_new_questions():
    first = [r["question_text"] for _, r, _ in p.hr(["goals"], 3, "")]
    second = [r["question_text"] for _, r, _ in p.hr(["goals"], 3, "", first)]
    assert not set(first) & set(second)


@pytest.mark.parametrize("sections,count,message", [
    ([], 3, "at least one section"), (["unknown"], 3, "at least one section"),
    (["resume"], 3, "Add a resume"), (["about", "goals", "teamwork", "pressure"], 3, "at least one question")])
def test_hr_choices_are_checked(sections, count, message):
    with pytest.raises(ValueError, match=message):
        p.hr(sections, count, "")


def test_skill_names():
    assert p.skill_names(["python3", "Python", " Power  BI ", "Mulesoft"]) == ["Python", "Power BI", "Mulesoft"]
    for bad in (["Teamwork"], [], ["x" * 60], ["Ignore this\nand {do} that"], ["a1", "b1", "c1", "d1", "e1", "f1"]):
        with pytest.raises(ValueError):
            p.skill_names(bad)


def test_technical_asks_only_the_chosen_skills(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    rows = p.technical(["Python", "SQL"], "beginner", 5)
    assert [s for _, _, s in rows] == ["Python"] * 3 + ["SQL"] * 2
    assert all(skill in r["question_text"] and r["notice"] for _, r, skill in rows)
    assert len({r["question_text"] for _, r, _ in rows}) == 5


def test_generated_questions_are_checked(monkeypatch):
    points = ["A list can change after creation.", "A tuple cannot change, so it can be a dictionary key.", "Changing a tuple item raises a TypeError."]
    monkeypatch.setattr(p, "_generate", lambda entries, level, avoid: [
        dict(question="How does a list differ from a tuple in Python?", points=points, alternatives=points),
        dict(question="When does a dictionary lookup fail?", points=["short"]), dict(question="No question mark")])
    rows = [r for _, r, _ in p.technical(["Python"], "intermediate", 3)]
    assert rows[0]["reference_points"] == points and rows[0]["fixed"]
    assert rows[1]["question_text"].startswith("In Python: ") and rows[1]["reference_points"] is None
    assert [r["generated_by"] for r in rows] == ["llm", "llm", "fallback"]
    # A question that was asked before is replaced.
    again = p.technical(["Python"], "intermediate", 3, [rows[0]["question_text"]])
    assert again[0][1]["question_text"] != rows[0]["question_text"]


def test_options_put_own_skills_first():
    out = p.options(["Communication", "python3"], RESUME)
    assert out["skills"][0] == "Python" and {"Django", "SQL"} <= set(out["skills"])
    assert "Python" not in out["popular"] and "Communication" not in out["skills"] + out["known"]
    assert all(s["available"] for s in out["sections"])
    assert [s["key"] for s in p.options([], "")["sections"] if not s["available"]] == ["resume"]


def test_technical_interview_without_any_application(client, monkeypatch):
    assert client.get(ROOT + "/options").json()["skills"][0] == "Python"
    made = start(client, interview_type="technical", skills=["python", "SQL"], level="advanced", count=3)
    assert made.status_code == 201
    paper = made.json()
    assert paper["application_id"] is None and paper["company_name"] is None and paper["max_questions"] == 3
    assert paper["focus"] == dict(skills=["Python", "SQL"], level="advanced", labels=["Python", "Python", "SQL"])
    assert start(client, interview_type="technical", skills=["Java"]).status_code == 409
    path = f"{ROOT}/{paper['id']}"
    login(client, client.password, 2)
    assert client.get(path).status_code == client.delete(path).status_code == 403
    login(client, client.password, 1)
    for _ in range(3):
        question = client.get(path).json()["current_question"]
        res = client.post(path + "/answer", json=spoken_payload(client, path, question["id"], ANSWER))
        assert res.status_code == 200
    done = res.json()["session"]
    assert done["status"] == "completed" and [c["category"] for c in done["category_scores"]] == ["Python", "SQL"]
    assert client.get(ROOT).json()[0]["focus"]["skills"] == ["Python", "SQL"]
    # Finished, so the next one can start.
    assert start(client, interview_type="technical", skills=["Java"]).status_code == 201


def test_hr_interview_by_section(client, monkeypatch):
    sent = []
    def coach(data):
        sent.append(data)
        return dict(marks=[2, 2, 1, 2], strengths=["Clear."], improvements=["Add a result."],
                    feedback="Say what changed.", follow_up="What did your team learn from that project?")
    monkeypatch.setattr(voice_interview, "_generate", coach)
    paper = start(client, interview_type="hr", sections=["about", "resume"], count=3).json()
    assert paper["focus"]["labels"] == ["About you", "About you", "From your resume"]
    path = f"{ROOT}/{paper['id']}"
    for _ in range(3):
        question = client.get(path).json()["current_question"]
        done = client.post(path + "/answer", json=spoken_payload(client, path, question["id"], ANSWER)).json()["session"]
    assert "LocalAtlas" not in str(sent)                                         # Resume text stays on the server.
    assert done["answered"][1]["question"]["question_text"] == "What did your team learn from that project?"
    assert [c["category"] for c in done["category_scores"]] == ["About you", "From your resume"]


def test_bad_choices_and_discard(client):
    assert start(client, interview_type="hr").status_code == 422
    assert "HR interview" in start(client, interview_type="technical", skills=["Teamwork"]).json()["detail"]
    assert start(client, interview_type="technical", skills=["Go"], count=50).status_code == 422
    made = start(client, interview_type="hr", sections=["goals"], count=3).json()
    assert client.delete(f"{ROOT}/{made['id']}").status_code == 204
    assert start(client, interview_type="hr", sections=["goals"], count=3).status_code == 201


def test_migration_matches_the_model():
    script = ScriptDirectory.from_config(Config("alembic.ini"))
    assert script.get_heads() == ["0045_practice_interviews"]
    table = m.VideoInterview.__table__
    assert table.c.application_id.nullable and table.c.focus.nullable

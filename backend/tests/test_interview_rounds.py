"""Synthetic authenticated text interviews with no external services."""
import json
import secrets
import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import models as m
from app.deps import get_db
from app.routes import auth_routes, applications, mock_interviews, video_interviews
from app.services import mock_interview as service, video_interview, voice_interview
from app.services.ai import provider
from app.utils import hash_password


def synthetic_client():
    engine = create_engine("sqlite://", poolclass=StaticPool,
                           connect_args={"check_same_thread": False})
    for table in (m.User, m.Company, m.Job, m.Application, m.Resume, m.ResumeChunk,
                  m.MockInterview, m.VideoInterview, m.MockInterviewQuestion):
        table.__table__.create(engine)
    db = Session(engine)
    password = secrets.token_hex(16)
    for i in (1, 2):
        db.add(m.User(id=i, name=f"LocalStudent{i}", email=f"demo{i}@example.org",
                      password=hash_password(password), skills=["Python"] if i == 1 else ["Java"]))
    db.add_all([m.Company(id=1, user_id=2, name="ExampleWorks"),
                m.Job(id=1, company_id=1, title="Backend Developer", skills=["Python", "Django"],
                      description="Develop services with Python and Django"),
                m.Resume(user_id=1, original_filename="synthetic", stored_path="unused",
                         parsed_text="Built a Django project called LocalAtlas for students."),
                m.Application(id=1, user_id=1, job_id=1)])
    db.commit()
    app = FastAPI()
    for router in (auth_routes.router, applications.router, mock_interviews.router, video_interviews.router):
        app.include_router(router)
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app), password


def login(client, password, i):
    response = client.post("/login", json={"email": f"demo{i}@example.org", "password": password})
    assert response.status_code == 200
    client.headers["Authorization"] = "Bearer " + response.json()["access_token"]


ANSWER = ("During my Python project I implemented tests because users reported delays. "
          "I discussed the issue with my team and reduced response time by 30 percent.")


def spoken_payload(client, path, question_id, words):
    from unittest.mock import patch
    with patch.object(video_interview, "transcribe_audio", return_value=words):
        result = client.post(f"{path}/questions/{question_id}/transcribe",
                             files={"audio": ("test.pcm", bytes(64000))})
    assert result.status_code == 200
    return {"question_id": question_id, "answer_text": result.json()["text"], "proof": result.json()["proof"]}


def exercise(client, password):
    root = "/mock-interviews"
    login(client, password, 1)
    papers = []
    for kind in ("technical", "hr"):
        payload = {"application_id": 1, "interview_type": kind}
        res = client.post(root, json=payload)
        assert res.status_code == 201
        assert client.post(root, json=payload).status_code == 409
        papers.append(res.json())
    for paper in papers:
        path = root + "/" + str(paper["id"])
        login(client, password, 2)
        assert client.get(path).status_code == 403
        assert client.get(root).json() == []
        assert client.post(path + "/answer", json={"answer_text": ANSWER}).status_code == 403
        login(client, password, 1)
        questions = []
        for i in range(8):
            question = client.get(path).json()["current_question"]
            assert question["question_index"] == i
            questions.append(question)
            payload = spoken_payload(client, path, question["id"], ANSWER if i else "No idea")
            result = client.post(path + "/answer", json=payload)
            assert result.status_code == 200
            if not i:
                assert client.post(path + "/answer", json=payload).status_code == 409
            assert result.json()["evaluation"]["feedback"]
        detail = client.get(path).json()
        assert len(detail["answered"]) == len(set(q["question_text"] for q in questions)) == 8
        assert detail["status"] == "completed" and not detail["current_question"]
        assert "LocalAtlas" in str(questions)
        report = client.get(path + "/report").json()
        assert report == result.json()["report"]
        assert 0 < report["overall_score"] < 10
        assert report["strengths"] and report["weaknesses"] and report["recommended_topics"]
        yield paper["interview_type"], sum(q["generated_by"] == "llm" for q in questions)
    assert len(client.get(root).json()) == 2


def test_rounds(monkeypatch):
    monkeypatch.setattr(voice_interview, "_generate", lambda data: None)
    prompts = []

    class Coach:
        def generate_json(self, messages, **kwargs):
            prompts.append(str(messages))
            topics = json.loads(messages[1]["content"].split(" interview ", 1)[1])
            return {"questions": [item[1] for item in topics]}

        def close(self):
            pass

    monkeypatch.setenv("GEMINI_API_KEY", "synthetic")
    monkeypatch.setenv("MOCK_INTERVIEW_MAX_QUESTIONS", "8")
    monkeypatch.setattr(provider, "build_ai_provider", lambda settings: Coach())
    assert list(exercise(*synthetic_client())) == [("technical", 8), ("hr", 8)]
    assert len(prompts) == 2
    assert all(value not in str(prompts) for value in
               ("LocalAtlas", "Python", "Django", "ExampleWorks", "LocalStudent", "example.org", ANSWER))


def test_local_recovery(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    client, password = synthetic_client()
    login(client, password, 1)
    paper = client.post("/mock-interviews", json={"application_id": 1}).json()
    assert paper["used_fallback"] and "Python" in paper["current_question"]["question_text"]
    assert client.post("/mock-interviews/1/answer", json={"answer_text": " "}).status_code == 422
    assert client.post("/mock-interviews/1/end").json()["overall_score"] == 0
    assert client.get("/mock-interviews/1").json()["current_question"] is None


def test_specific_technical_feedback():
    ctx = service.InterviewContext("Example", "", profile_skills=["Python"])
    question = m.MockInterviewQuestion(question_index=2, question_text="How do you debug Python?")
    off_topic = service.evaluate_round(ctx, question, "I used Python in a team project with 3 people.", "technical")
    relevant = service.evaluate_round(ctx, question, "I reproduced a Python service failure and traced logs "
                                     "because tests showed a timeout. I verified the fix with 3 requests.", "technical")
    assert relevant["score"] > off_topic["score"]
    assert "logs" in off_topic["feedback"]


@pytest.mark.parametrize("kind", ["technical", "hr"])
def test_video_interview_flow(monkeypatch, kind):
    monkeypatch.setenv("MOCK_INTERVIEW_MAX_QUESTIONS", "2")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    client, password = synthetic_client()
    login(client, password, 1)
    root = "/video-interviews"
    created = client.post(root, json={"application_id": 1, "interview_type": kind})
    assert created.status_code == 201
    path = root + "/" + str(created.json()["id"])
    question = created.json()["current_question"]
    upload = path + "/questions/" + str(question["id"]) + "/transcribe"
    silence = {"audio": ("sample.pcm", bytes(64000))}
    login(client, password, 2)
    assert client.post(upload, files=silence).status_code == 403
    login(client, password, 1)
    assert client.post(upload, files=silence).status_code == 422
    spoken = ("I am a recent graduate with experience in backend development. During my team project "
              "I improved customer response time by 30 percent. This role fits my background."
              if kind == "hr" else ANSWER)
    monkeypatch.setattr(video_interview, "transcribe_audio", lambda data: spoken)
    assert client.post(upload, files=silence).json()["text"] == spoken
    assert client.get(path).json()["answered_count"] == 0
    payload = spoken_payload(client, path, question["id"], spoken)
    first = client.post(path + "/answer", json=payload)
    assert first.status_code == 200
    assert client.post(path + "/answer", json=payload).status_code == 409
    assert client.post(upload, files=silence).status_code == 409
    payload = spoken_payload(client, path, first.json()["next_question"]["id"], "Unsure")
    report = client.post(path + "/answer", json=payload).json()["session"]
    assert report["status"] == "completed" and report["ended_at"]
    assert report["interview_type"] == kind
    if kind == "hr":
        assert "Local practice score" in report["report_notice"]
    assert report["answered_count"] == 2 and report["current_question"] is None
    assert report["answered"][0]["answer"] == spoken
    assert 0 < report["overall_score"] < 10 and report["recommended_topics"]
    assert client.get(path).json() == report
    assert client.post(path + "/end").json() == report
    login(client, password, 2)
    assert client.get(path).status_code == 403


def test_hr_rejects_generated_tool_questions(monkeypatch):
    monkeypatch.setattr(service, "_round_templates", lambda *args: ([
        "Why are you interested in the [ROLE]?", "Which [SKILL] do you possess for this [ROLE]?",
        "How does garbage collection work in Java?"], "synthetic"))
    ctx = service.InterviewContext("Example", "", job_title="Backend Developer", profile_skills=["FastAPI"])
    rows = [q for _, q in service.round_questions(ctx, "hr", 3)]
    assert rows[0]["question_text"] == "Why are you interested in the Backend Developer position?"
    assert [q["generated_by"] for q in rows] == ["llm", "fallback", "fallback"]
    assert not any(name in str(rows) for name in ("FastAPI", "Java"))


def test_hr_spoken_prompts_keep_local_context(monkeypatch):
    ctx = service.InterviewContext("Example", "", job_title="Designer", profile_skills=["Figma"])
    monkeypatch.setattr(service, "_round_templates", lambda *args: ([
        "Tell me about yourself and your background.",
        "Which strength helped you deliver a difficult project?",
        "Invalid [UNKNOWN] placeholder?",
    ], "synthetic"))
    questions = service.round_questions(ctx, "hr", 3)
    assert "Designer" in questions[0][1]["question_text"]
    # HR asks about the person. Tools belong to the technical interview.
    assert not any("Figma" in item["question_text"] for _, item in questions)
    assert [item["generated_by"] for _, item in questions] == ["llm", "llm", "fallback"]


@pytest.mark.parametrize("root", ["/mock-interviews", "/video-interviews"])
def test_private_reference_both_modes(monkeypatch, root):
    monkeypatch.setattr(voice_interview, "_generate", lambda data: None)
    from app.services import technical_grading as grading

    points = ["A stack removes the newest item first.",
              "A queue removes the oldest item first.",
              "Pushing A then B onto a stack returns B on the first pop."]
    source = [{"question": "How do stack and queue operations differ in [SKILL]?",
               "points": points}]
    monkeypatch.setenv("MOCK_INTERVIEW_MAX_QUESTIONS", "1")
    monkeypatch.setattr(service, "_round_templates", lambda *args: (source, "synthetic"))
    monkeypatch.setattr(grading, "_predict", lambda pairs: [
        {"entailment": 0, "contradiction": 0, "neutral": 1} for _ in pairs])
    client, password = synthetic_client()
    login(client, password, 1)
    start = client.post(root, json={"application_id": 1, "interview_type": "technical"})
    assert start.status_code == 201
    path = root + "/" + str(start.json()["id"])
    assert "reference_points" not in start.text
    assert points[1] not in client.get(path).text
    res = client.post(path + "/answer", json=spoken_payload(client, path, start.json()["current_question"]["id"], points[0]))
    assert res.status_code == 200
    evaluation = res.json()["evaluation"]
    assert evaluation["score"] == 4
    assert evaluation["expected_answer"] == " ".join(points)
    assert points[1] in evaluation["feedback"]
    saved = client.get(path).json()
    assert saved["answered"][0]["evaluation"] == evaluation
    assert (saved.get("report") or saved)["overall_score"] == 4
    login(client, password, 2)
    assert client.get(path).status_code == 403


def test_technical_reference_validation():
    from app.services.technical_grading import valid_points
    assert valid_points(["A reference point."] * 3) is None
    assert valid_points(["Missing points."]) is None
    assert valid_points(None) is None


@pytest.mark.parametrize("root", ["/mock-interviews", "/video-interviews"])
@pytest.mark.parametrize("kind", ["technical", "hr"])
def test_voice_submission_guard_and_followup(monkeypatch, root, kind):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("MOCK_INTERVIEW_MAX_QUESTIONS", "2")
    calls = []
    def review(data):
        calls.append(data)
        return dict(marks=[4, 2, 1] if kind == "technical" else [2, 2, 1, 2],
                    strengths=["Concrete example."], improvements=["Measure the outcome."],
                    feedback="Describe the benchmark.", follow_up="How did you verify the cache improvement?")
    monkeypatch.setattr(voice_interview, "_generate", review)
    client, password = synthetic_client()
    login(client, password, 1)
    paper = client.post(root, json=dict(application_id=1, interview_type=kind)).json()
    path = root + "/" + str(paper["id"])
    qid = paper["current_question"]["id"]
    spoken = "LocalStudent1 at ExampleWorks improved cache latency. Contact demo1@example.org."
    payload = spoken_payload(client, path, qid, spoken)
    assert client.post(path+"/answer", json=dict(payload, proof="")).status_code == 422
    assert client.post(path+"/answer", json=dict(payload, answer_text="Typed replacement")).status_code == 422
    assert not calls
    result = client.post(path+"/answer", json=payload).json()
    assert result["evaluation"]["score"] == 7
    assert "cache" in result["next_question"]["question_text"]
    assert all(value not in str(calls) for value in ["LocalStudent1", "LocalAtlas", "ExampleWorks", "example.org"])
    assert "cache" in calls[0]["transcript"]
    assert client.get(path).json()["answered"][0]["answer"] == spoken


def test_each_interview_asks_its_own_kind(monkeypatch):
    monkeypatch.setattr(service, "_round_templates", lambda *args: ([], "local"))
    ctx = service.InterviewContext("Example", "", job_title="Backend Developer",
                                   profile_skills=["Communication", "Python"], job_skills=["Django"])
    hr = [q["question_text"] for _, q in service.round_questions(ctx, "hr", 8)]
    technical = [q["question_text"] for _, q in service.round_questions(ctx, "technical", 8)]
    assert not any(name in text for text in hr for name in ("Python", "Django"))
    assert all("Python" in text or "Django" in text for text in technical)
    assert not any("Communication" in text for text in technical)


@pytest.mark.parametrize("kind,kept", [("technical", True), ("hr", False)])
def test_hr_follow_up_stays_hr(monkeypatch, kind, kept):
    monkeypatch.setattr(voice_interview, "_generate", lambda data: dict(
        marks=[4, 2, 1] if kind == "technical" else [2, 2, 1, 2], strengths=["Example."],
        improvements=["Measure it."], feedback="Add a result.", follow_up="How does garbage collection work in Python?"))
    ctx = service.InterviewContext("Example", "", profile_skills=["Python"])
    now, following = (m.MockInterviewQuestion(question_index=i, question_text="Tell me about your work?", evaluation={}) for i in (0, 1))
    voice_interview.evaluate(ctx, now, ANSWER, ANSWER, kind, following)
    assert ("garbage" in following.question_text) is kept


def test_feedback_never_shows_placeholders(monkeypatch):
    monkeypatch.setattr(voice_interview, "_generate", lambda data: dict(
        marks=[2, 2, 1, 2], strengths=["Fits the [ROLE] position."], improvements=["Link [SKILL] to the [ROLE] position."],
        feedback="Mention the [ROLE] position.", follow_up=""))
    ctx = service.InterviewContext("Example", "", job_title="Backend Developer", profile_skills=["Python"])
    question = m.MockInterviewQuestion(question_index=0, question_text="Tell me about yourself?", evaluation={})
    result = voice_interview.evaluate(ctx, question, ANSWER, ANSWER, "hr", None)
    assert result["weaknesses"] == ["Link Python to the Backend Developer position."]
    assert "[ROLE]" not in str(result) and "[SKILL]" not in str(result)


def test_report_names_best_and_weakest_answer():
    pair = lambda q, s: dict(category="behavioral", question=q, answer="x", method=None, score=s,
                             strengths=["Clear"], weaknesses=["Add a result"], missing_points=[])
    ctx = service.InterviewContext("Example", "")
    text = service.round_report(ctx, [pair("Teamwork?", 8), pair("Conflict?", 3)], "hr")["summary"]
    assert '"Teamwork?" (8/10)' in text and '"Conflict?" (3/10)' in text
    assert "nothing to assess" in service.round_report(ctx, [], "hr")["summary"]

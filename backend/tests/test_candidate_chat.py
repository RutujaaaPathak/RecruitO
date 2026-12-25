"""Dashboard chat regression tests with local synthetic users only."""
import secrets
from datetime import datetime
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import models as m
from app.deps import get_db
from app.routes import auth_routes, chat
from app.services import rag_chat
from app.utils import hash_password


def synthetic_client():
    engine = create_engine("sqlite://", poolclass=StaticPool,
                           connect_args={"check_same_thread": False})
    for table in (m.User, m.Company, m.Job, m.Application, m.Resume, m.ResumeChunk,
                  m.ChatSession, m.ChatMessage, m.AptitudeTest, m.McqAssessment,
                  m.CodingTest, m.MockInterview, m.VideoInterview, m.Assessment,
                  m.AssessmentAssignment):
        table.__table__.create(engine)
    db = Session(engine)
    password = secrets.token_hex(16)
    hashed = hash_password(password)
    for i in (1, 2):
        db.add(m.User(id=i, name=f"LocalOnly{i}", email=f"demo{i}@example.org",
                      password=hashed, skills=["Python"] if i == 1 else ["OtherOnly"]))
    db.add_all([
        m.Company(id=1, user_id=2, name="ExampleWorks"),
        m.Job(id=1, company_id=1, title="Developer", skills=["Python", "Kubernetes"],
              description="Build Python services on Kubernetes"),
        m.Application(id=1, job_id=1, user_id=1),
        m.AptitudeTest(user_id=1, percentage=83, completed_at=datetime.utcnow(), status="completed"),
        m.Resume(user_id=1, parsed_text="Built a LocalOnly service for data processing.",
                 original_filename="fake.pdf", stored_path="fake"),
    ])
    db.commit()
    app = FastAPI()
    app.include_router(auth_routes.router)
    app.include_router(chat.router)
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app), password


def login(client, password, i):
    res = client.post("/login", json={"email": f"demo{i}@example.org", "password": password})
    assert res.status_code == 200
    client.headers["Authorization"] = "Bearer " + res.json()["access_token"]


def test_local_personalization_and_history(monkeypatch):
    prompts = []

    class Coach:
        def generate_text(self, messages, **kwargs):
            prompts.extend(messages)
            return "Rehearse your project walkthrough."

        def close(self):
            pass

    monkeypatch.setenv("GEMINI_API_KEY", "synthetic")
    monkeypatch.setattr(rag_chat, "build_ai_provider", lambda settings: Coach())
    client, password = synthetic_client()
    assert client.get("/chat/sessions").status_code == 401
    login(client, password, 1)
    result = client.post("/chat", json={"message": "I applied to ExampleWorks. How should I prepare? CanaryX"})
    assert result.status_code == 200
    data = result.json()
    answer = data["message"]["content"]
    assert all(x in answer for x in ("ExampleWorks", "Python", "Kubernetes", "83", "LocalOnly", "Rehearse"))
    assert "OtherOnly" not in answer
    assert data["application_id"] == 1
    sid = data["session_id"]
    path = f"/chat/sessions/{sid}/messages"
    assert len(client.get(path).json()) == 2
    assert client.post("/chat", json={"session_id": sid, "message": "More tips?"}).status_code == 200
    assert len(client.get(path).json()) == 4
    assert all(x not in str(prompts) for x in ("ExampleWorks", "Python", "LocalOnly", "83",
                                              "Kubernetes", "CanaryX", "example.org", "More tips"))
    login(client, password, 2)
    assert client.get("/chat/sessions").json() == []
    assert client.get(path).status_code == 403
    assert client.post("/chat", json={"message": "Hi", "application_id": 1}).status_code == 403
    monkeypatch.delenv("GEMINI_API_KEY")
    assert client.post("/chat", json={"message": "Resume help"}).status_code == 503
    assert client.get("/chat/sessions").json() == []

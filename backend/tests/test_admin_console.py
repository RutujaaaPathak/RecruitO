"""Isolated admin API exercises. No live credentials or account data."""
import secrets

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import models as m
from app.deps import get_db
from app.routes import admin, auth_routes, jobs, notifications
from app.utils import hash_password


def synthetic_client(engine=None):
    engine = engine or create_engine("sqlite://", poolclass=StaticPool,
                                     connect_args={"check_same_thread": False})
    for model in (m.User, m.Company, m.Job, m.Application, m.Interview, m.InterviewCalendar, m.InterviewEvent, m.Resume,
                  m.McqAssessment, m.CodingTest, m.MockInterview, m.VideoInterview,
                  m.AptitudeTest, m.Assessment, m.AssessmentAssignment, m.Notification,
                  m.AdminAudit, m.AdminSettings):
        model.__table__.create(engine, checkfirst=True)
    db = Session(engine)
    password = secrets.token_hex(16)
    hashed = hash_password(password)
    for i, role in enumerate(("admin", "company", "user"), 1):
        db.add(m.User(id=i, name=f"Tester {i}", email=f"demo{i}@example.org",
                      role=role, password=hashed))
    db.add_all([m.Company(id=1, name="Orchard", user_id=2, approved=False),
                m.Job(id=1, title="Developer", company_id=1),
                m.Application(id=1, user_id=3, job_id=1, status="accepted"),
                m.CodingTest(user_id=3, application_id=1, total_problems=5,
                             pass_percentage=60, score=80),
                m.MockInterview(user_id=3, application_id=1, skill_gap={"interview_type": "hr"}),
                m.VideoInterview(user_id=3, application_id=1, interview_type="technical"),
                m.AptitudeTest(user_id=3, application_id=1, practice_type="technical"),
                m.AptitudeTest(user_id=3, application_id=1)])
    db.commit()
    app = FastAPI()
    for module in (admin, auth_routes, jobs, notifications):
        app.include_router(module.router)
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app), password, db


def test_console():
    client, password, db = synthetic_client()

    def login(i):
        res = client.post("/login", json={"email": f"demo{i}@example.org", "password": password})
        if res.is_success:
            client.headers["Authorization"] = "Bearer " + res.json()["access_token"]
        return res.status_code

    root = "/admin/records/"
    assert client.get(root+"users").status_code == 401
    for role in (2, 3):
        assert login(role) == 200
        for path in ("users", "alerts", "assessments", "audit", "applications"):
            assert client.get(root+path).status_code == 403
        assert client.put("/admin/jobs/1/moderation?remove=true").status_code == 403
        assert client.post("/admin/reports?days=7").status_code == 403
    assert login(1) == 200
    for section in ("users", "companies", "jobs", "applications", "interviews",
                    "assessments", "audit", "alerts"):
        res = client.get(root+section)
        assert res.is_success and "example.org" not in res.text
    assert client.get(root+"users?size=1&page=2").json()["total"] == 3
    assert client.get(root+"users?search=Tester&kind=user").json()["total"] == 1
    assert client.get(root+"assessments").json()["total"] == 5
    assert client.get(root+"alerts").json()["total"] == 1
    assert client.get("/admin/review/companies/1").json()["name"] == "Orchard"
    assert client.get("/admin/review/jobs/1").json()["title"] == "Developer"
    stats = client.get("/admin/analytics").json()
    assert stats["attempts"] == 5 and stats["daily"][-1]["accepted"] == 1
    assert client.put("/admin/users/3", json={"is_active": False}).is_success
    assert login(3) == 403
    assert client.put("/admin/users/3", json={"is_active": True}).is_success
    assert client.put("/admin/companies/1/approval?approved=true").is_success
    assert client.put("/admin/jobs/1/moderation?remove=true").is_success
    assert db.query(m.Application).count() == 1
    assert login(2) == 200
    assert client.put("/jobs/1", json={"status": "Open"}).status_code == 403
    assert login(1) == 200
    assert client.put("/admin/jobs/1/moderation?remove=false").is_success
    settings = dict(report_days=7, posting_limit=1, application_limit=1)
    assert client.put("/admin/settings", json=settings).is_success
    assert client.get("/admin/settings").json()["preferences"] == settings
    assert client.get(root+"alerts").json()["total"] == 2
    assert client.put("/admin/profile", json=dict(name="New", password="bad")).status_code == 403
    assert client.put("/admin/profile", json=dict(name="New", password=password)).is_success
    assert len(client.post("/admin/reports?days=7").json()["daily"]) == 7
    assert client.get(root+"audit").json()["total"] == 8
    db.close()


def populate_monitoring(db):
    from datetime import datetime
    now = datetime.utcnow()
    hashed = db.get(m.User, 3).password
    for i in range(4, 22):
        db.add(m.User(id=i, name=f"Member {i}", email=f"member{i}@example.org",
                      role="user", password=hashed))
    db.add(m.Assessment(id=1, company_id=1, title="Screening"))
    db.flush()
    db.add_all([
        m.AssessmentAssignment(assessment_id=1, candidate_id=3, status="submitted",
                               started_at=now, submitted_at=now),
        m.Interview(application_id=1, user_id=3, job_id=1, scheduled_at=now,
                    notes="private interview content"),
        m.McqAssessment(user_id=3, application_id=1, status="completed", percentage=85),
        m.MockInterview(user_id=3, application_id=1, status="completed", overall_score=8),
        m.VideoInterview(user_id=3, application_id=1, interview_type="hr",
                         status="completed", overall_score=7),
        m.Notification(user_id=1, type="system", title="Review reminder", message="Test inbox"),
    ])
    db.get(m.Application, 1).match_score = 91
    db.commit()


def test_admin_cross_role_workflows():
    client, password, db = synthetic_client()
    populate_monitoring(db)

    def sign_in(i):
        res = client.post("/login", json={"email": f"demo{i}@example.org", "password": password})
        assert res.is_success
        return {"Authorization": "Bearer " + res.json()["access_token"]}

    admin_headers, company, candidate = map(sign_in, (1, 2, 3))
    for headers in (candidate, company):
        for path in ("users", "companies", "jobs", "applications", "stats", "settings",
                     "analytics", "review/jobs/1", "review/companies/1", "records/interviews"):
            assert client.get("/admin/" + path, headers=headers).status_code == 403
        assert client.put("/admin/users/1", headers=headers, json={"is_active": False}).status_code == 403
        assert client.put("/admin/companies/1/approval?approved=true", headers=headers).status_code == 403
        assert client.get("/notifications", headers=headers).json() == []

    client.headers.update(admin_headers)
    for i, headers in ((2, company), (3, candidate)):
        assert client.put(f"/admin/users/{i}", json={"is_active": False}).is_success
        assert client.get("/jobs", headers=headers).status_code == 403
        assert client.put(f"/admin/users/{i}", json={"is_active": True}).is_success
        assert client.get("/jobs", headers=headers).is_success

    def records(section, **params):
        response = client.get("/admin/records/" + section, params=params)
        assert response.is_success
        assert "private interview content" not in response.text
        return response.json()

    first = records("users", kind="user", size=15)
    second = records("users", kind="user", size=15, page=2)
    assert first["total"] == 19 and len(second["items"]) == 4
    assert len({x["id"] for x in first["items"] + second["items"]}) == 19
    assert records("users", search="%")["total"] == 0
    for section, subject in (("applications", 3), ("companies", 1), ("jobs", 1)):
        assert records(section, alert_subject=subject)["total"] == 1
        assert records(section, alert_subject=999)["total"] == 0
    assert records("interviews", state="scheduled")["total"] == 1
    assert records("applications", state="accepted")["items"][0]["metric"] in ("91", "91.0")
    scores = {r["kind"]: r["metric"] for r in records("assessments")["items"]}
    assert len(scores) == 9
    assert scores["Company test"] is None and scores["Job MCQ"] == "85%"
    assert scores["hr video"] == "7/10" and scores["technical mock"] == "8/10"
    assert client.get("/admin/analytics?days=7").json()["attempts"] == 9
    for days in (7, 30, 90):
        report = client.post(f"/admin/reports?days={days}")
        assert len(report.json()["daily"]) == days and "example.org" not in report.text
    assert client.post("/admin/reports?days=0").status_code == 422
    assert client.put("/admin/settings", json={"report_days": 7, "posting_limit": 0,
                                              "application_limit": 1}).status_code == 422
    assert client.post("/jobs", headers=company, json={"title": "Blocked"}).status_code == 403
    assert client.put("/admin/companies/1/approval?approved=false").is_success
    assert records("companies", state="rejected")["total"] == 1
    assert records("alerts", state="pending")["total"] == 0
    assert client.put("/admin/companies/1/approval?approved=true").is_success
    assert len(client.get("/notifications", headers=company).json()) == 2
    assert client.get("/notifications", headers=candidate).json() == []
    assert client.put("/admin/jobs/1/moderation?remove=true").is_success
    assert client.get("/jobs", headers=candidate).json() == []
    assert client.get("/jobs/1", headers=candidate).status_code == 403
    assert records("jobs", state="removed")["total"] == 1
    assert client.put("/admin/jobs/1/moderation?remove=false").is_success
    assert len(client.get("/jobs", headers=candidate).json()) == 1
    assert records("jobs", state="open")["total"] == 1
    assert records("audit", kind="job")["total"] == 2
    assert db.query(m.Application).count() == 1
    db.close()

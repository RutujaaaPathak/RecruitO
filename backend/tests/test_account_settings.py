"""Exercise settings on isolated synthetic members only."""
import base64
from datetime import datetime, timedelta

import pytest
from app import models as m
from app.routes import account_security as security, account_settings, applications, interviews
from app.rate_limit import reset_rate_limit
from test_admin_console import synthetic_client


def account_client():
    reset_rate_limit()
    client, password, db = synthetic_client()
    for module in (security, account_settings, applications, interviews):
        client.app.include_router(module.router)
    return client, password, db


def login(client, password, i, code=None):
    return client.post("/login", json=dict(email=f"demo{i}@example.org", password=password, code=code))


def bearer(response):
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["access_token"]}


@pytest.mark.parametrize("i", [2, 3])
def test_authenticator(i):
    client, password, db = account_client()
    original = bearer(login(client, password, i))
    url = "/settings/2fa/"
    assert client.post(url+"setup", headers=original, json={"password": "wrong"}).status_code == 403
    setup = client.post(url+"setup", headers=original, json={"password": password})
    assert setup.headers["cache-control"] == "no-store"
    key = setup.json()["setup_key"]
    step = int(security.time.time()) // 30
    raw = base64.b32decode(key)
    code = security.time_code(raw, step)
    assert not client.get("/settings", headers=original).json()["two_factor"]
    assert client.post(url+"confirm", headers=original, json=dict(password=password, code="bad")).status_code == 400
    confirmed = client.post(url+"confirm", headers=original, json=dict(password=password, code=code))
    current = bearer(confirmed)
    recovery = confirmed.json()["recovery_codes"]
    assert len(set(recovery)) == 8
    assert key not in str(db.get(m.User, i).authenticator)
    assert recovery[0] not in str(db.get(m.User, i).authenticator)
    assert client.get("/settings", headers=original).status_code == 401
    assert client.get("/settings", headers=current).json()["recovery_remaining"] == 8
    assert client.get("/settings", headers=current).json()["two_factor"]
    assert login(client, password, i).json() == {"requires_2fa": True}
    assert login(client, password, i, code).status_code == 400
    assert login(client, password, i, "wrong").status_code == 400
    fresh = bearer(login(client, password, i, security.time_code(raw, step+1)))
    assert client.get("/settings", headers=fresh).is_success
    recovered = bearer(login(client, password, i, recovery[0]))
    assert login(client, password, i, recovery[0]).status_code == 400
    assert client.get("/settings", headers=recovered).json()["recovery_remaining"] == 7
    disabled = client.post(url+"disable", headers=recovered, json=dict(password=password, code=recovery[1]))
    assert client.get("/settings", headers=current).status_code == 401
    assert not client.get("/settings", headers=bearer(disabled)).json()["two_factor"]
    assert "access_token" in login(client, password, i).json()
    db.close()
    reset_rate_limit()


def test_preferences_and_effects(monkeypatch):
    client, password, db = account_client()
    candidate = bearer(login(client, password, 3))
    company = bearer(login(client, password, 2))
    admin = bearer(login(client, password, 1))
    sent = []
    monkeypatch.setattr(account_settings, "deliver", lambda *args: sent.append(args[1]))
    assert client.get("/settings").status_code == 401
    assert client.get("/settings", headers=admin).status_code == 403
    assert client.put("/settings", headers=candidate, json={"duration": 30}).status_code == 422
    assert client.put("/settings", headers=company, json={"stages": ["A", "a"]}).status_code == 422
    assert client.put("/settings", headers=company, json={"max_warnings": 0}).status_code == 422
    prefs = dict(email_notifications=True, share_profile=False, job_alerts=True, dark_mode=False)
    assert client.put("/settings", headers=candidate, json=prefs).is_success
    assert client.get("/settings", headers=bearer(login(client,password,3))).json()["preferences"] == prefs
    rules = dict(duration=45, mode="Technical Focused", max_warnings=1, auto_terminate=True,
                 stages=["Review"], email_flagged=True, email_new_applicants=True)
    assert client.put("/settings", headers=company, json=rules).is_success
    db.get(m.User, 3).skills = ["Python"]
    db.get(m.Company, 1).approved = True
    db.commit()
    post = client.post("/jobs", headers=company, json=dict(title="Engineer", skills=["python"]))
    assert post.is_success and "RecruitO job match" in sent
    res = client.post("/applications", headers=candidate, json={"job_id": post.json()["id"]})
    assert res.is_success and "New RecruitO application" in sent
    aid = res.json()["id"]
    path = f"/settings/applications/{aid}/stage"
    assert client.put(path, headers=candidate, json={"stage": "Review"}).status_code == 403
    assert client.put(path, headers=company, json={"stage": "Review"}).is_success
    detail = client.get(f"/applications/{aid}", headers=company).json()
    assert detail["hiring_stage"] == "Review" and not detail["applicant_email"] and not detail["applicant_skills"]
    assert not client.get(f"/applications/{aid}", headers=candidate).json()["hiring_stage"]
    interview = client.post("/interviews", headers=company, json={
        "application_id": aid, "scheduled_at": (datetime.utcnow()+timedelta(days=1)).isoformat()})
    assert interview.is_success
    assert interview.json()["interview_preferences"]["duration"] == 45
    iid = interview.json()["id"]
    assert client.put("/settings", headers=company, json={"mode": "Balanced"}).is_success
    scored = client.put(f"/interviews/{iid}", headers=company, json={
        "technical_rating": 10, "communication_rating": 0})
    assert scored.json()["score"] == 7
    result = client.post(f"/settings/interviews/{iid}/warning", headers=company)
    assert result.json()["cancelled"] and "RecruitO interview flagged" in sent
    assert client.get(f"/interviews/{iid}", headers=candidate).json()["interview_preferences"] == {"duration":45}
    db.close()
    reset_rate_limit()

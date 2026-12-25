"""Only isolated fixtures may exercise destructive self-service actions."""
import base64
from datetime import datetime, timedelta

import pytest

from app import models as m
from app.rate_limit import reset_rate_limit
from app.routes import account_security as security
from test_account_settings import account_client, bearer, login

PATH = "/settings/delete-account"


@pytest.mark.parametrize("owner", [2, 3])
def test_delete_account(owner):
    client, password, db = account_client()
    for table in (m.EmailOTP, m.PasswordResetToken):
        table.__table__.create(db.get_bind(), checkfirst=True)
    original_email = f"demo{owner}@example.org"
    other = 5 - owner
    db.add_all([
        m.EmailOTP(email=original_email, otp="123456"),
        m.PasswordResetToken(email=original_email, token_hash="old", expires_at=datetime.utcnow()+timedelta(hours=1)),
        m.Assessment(company_id=1, title="First", status=m.CompanyAssessmentStatusEnum.published),
    ])
    db.get(m.Company, 1).approved = True
    db.commit()
    original = bearer(login(client, password, owner))
    admin = bearer(login(client, password, 1))
    unrelated = bearer(login(client, password, other))
    body = dict(password=password, code="wrong", confirmation="DELETE")
    assert client.post(PATH, json=body).status_code == 401
    assert client.post(PATH, headers=admin, json=body).status_code == 403
    assert client.post(PATH, headers=original, json=body).status_code == 403
    setup = client.post("/settings/2fa/setup", headers=original, json={"password":password}).json()
    raw = base64.b32decode(setup["setup_key"])
    step = int(security.time.time()) // 30
    code = security.time_code(raw, step)
    res = client.post("/settings/2fa/confirm", headers=original, json=dict(password=password,code=code))
    active = bearer(res)
    codes = res.json()["recovery_codes"]
    second = bearer(login(client,password,owner,codes[0]))
    for patch, expected in [
        (dict(user_id=other),422), (dict(confirmation="delete"),422),
        (dict(password="wrong",code=codes[1]),403), (dict(code=code),400),
        (dict(code=codes[0]),400), (dict(code="bad"),400)
    ]:
        assert client.post(PATH, headers=active, json={**body, **patch}).status_code == expected
        assert db.get(m.User,owner).deleted_at is None
        assert db.get(m.User,owner).email == original_email
    body["code"] = codes[1] if owner==3 else security.time_code(raw,step+1)
    assert client.post(PATH, headers=active, json=body).json()=={"deleted":True}
    for headers in (active,second,original):
        assert client.get("/settings", headers=headers).status_code == 401
    assert client.post(PATH, headers=active,json=body).status_code == 401
    assert login(client,password,owner).status_code == 400
    assert client.put(f"/admin/users/{owner}",headers=admin,json={"is_active":True}).status_code == 404
    user=db.get(m.User,owner)
    assert user.deleted_at and not user.is_active and user.email!=original_email
    assert not user.phone and not user.skills and not user.account_preferences
    assert set(user.authenticator)=={"version"}
    assert not db.query(m.EmailOTP).filter_by(email=original_email).count()
    assert not db.query(m.PasswordResetToken).filter_by(email=original_email).count()
    assert client.get("/settings", headers=unrelated).is_success
    assert db.get(m.User,other).email==f"demo{other}@example.org"
    assert db.query(m.Application).one().status==m.ApplicationStatusEnum.accepted
    assert db.query(m.CodingTest).one().score==80
    if owner==2:
        assert not db.get(m.Company,1).approved
        assert db.query(m.Job).one().status==m.JobStatusEnum.closed
        assert db.query(m.Assessment).one().status==m.CompanyAssessmentStatusEnum.closed
        assert not client.get("/jobs",headers=unrelated).json()
        assert client.put("/admin/companies/1/approval?approved=true",headers=admin).status_code==404
        assert client.get("/admin/records/companies",headers=admin).json()["total"]==0
    else:
        assert db.query(m.Job).one().status==m.JobStatusEnum.open
        assert not client.get("/applications/1",headers=unrelated).json()["applicant_email"]
    # A token from before 2FA enrollment must not grant access to a new account.
    db.add(m.User(email=original_email, name="Replacement", password=user.password))
    db.commit()
    assert client.get("/settings", headers=original).status_code == 401
    db.close()
    reset_rate_limit()

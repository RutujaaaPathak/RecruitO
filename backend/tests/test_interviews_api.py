from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.models import (
    Company,
    Interview,
    InterviewStatusEnum,
    Job,
    JobStatusEnum,
    User,
    Application,
    ApplicationStatusEnum,
    RoleEnum,
)
from app.routes import interviews


def _make_db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _record):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    from app import models as m

    tables = [
        m.User.__table__,
        m.Company.__table__,
        m.Job.__table__,
        m.Application.__table__,
        m.Interview.__table__,
    ]
    m.Base.metadata.create_all(engine, tables=tables)
    s = Session(engine)
    return s


def test_list_returns_empty_list_when_no_interviews():
    db = _make_db()
    try:
        u = User(name="c", email="c@x.com", password="p", role=RoleEnum.company)
        db.add(u)
        db.flush()
        comp = Company(user_id=u.id, name="Acme")
        db.add(comp)
        db.commit()

        res = interviews.list_interviews(current_user=u, db=db)
        assert res == []
    finally:
        db.close()


def test_company_can_only_access_own_interviews_via_list():
    db = _make_db()
    try:
        u1 = User(name="c1", email="c1@x.com", password="p", role=RoleEnum.company)
        db.add(u1)
        db.flush()
        comp1 = Company(user_id=u1.id, name="Acme")
        db.add(comp1)
        db.flush()
        job1 = Job(company_id=comp1.id, title="SE", status=JobStatusEnum.open)
        db.add(job1)
        db.flush()
        cand1 = User(name="a1", email="a1@x.com", password="p", role=RoleEnum.user)
        db.add(cand1)
        db.flush()
        app1 = Application(job_id=job1.id, user_id=cand1.id, status=ApplicationStatusEnum.applied)
        db.add(app1)
        db.flush()
        iv1 = Interview(application_id=app1.id, job_id=job1.id, user_id=cand1.id, status=InterviewStatusEnum.scheduled)
        db.add(iv1)
        db.flush()

        u2 = User(name="c2", email="c2@x.com", password="p", role=RoleEnum.company)
        db.add(u2)
        db.flush()
        comp2 = Company(user_id=u2.id, name="Beta")
        db.add(comp2)
        db.flush()
        job2 = Job(company_id=comp2.id, title="BE", status=JobStatusEnum.open)
        db.add(job2)
        db.flush()
        cand2 = User(name="a2", email="a2@x.com", password="p", role=RoleEnum.user)
        db.add(cand2)
        db.flush()
        app2 = Application(job_id=job2.id, user_id=cand2.id, status=ApplicationStatusEnum.applied)
        db.add(app2)
        db.flush()
        iv2 = Interview(application_id=app2.id, job_id=job2.id, user_id=cand2.id, status=InterviewStatusEnum.scheduled)
        db.add(iv2)
        db.commit()

        res = interviews.list_interviews(current_user=u1, db=db)
        assert len(res) == 1
        assert res[0].id == iv1.id
    finally:
        db.close()

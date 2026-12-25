"""ML monitoring lifecycle. The SQL integration test requires a disposable PostgreSQL fixture."""
from unittest.mock import Mock
import os

import pytest
from sqlalchemy import text

from app.services import ml_worker as worker


def test_skip_synthetic_and_disabled(monkeypatch):
    db = Mock()
    monkeypatch.setenv("RECRUITO_ML_EMAIL","off")
    worker.enqueue(db,1,{"source":"live"},"opened",worker.now())
    assert not worker.send_one()
    monkeypatch.setenv("RECRUITO_ML_EMAIL","on")
    worker.enqueue(db,2,{"source":"synthetic"},"opened",worker.now())
    db.execute.assert_not_called()


def test_identity_separates_cohorts_not_measurements():
    base=dict(source="reviewed",type="performance",model="logistic",panel="one")
    assert worker.key(base)==worker.key(dict(base,value=.2,metric="mrr"))
    assert worker.key(base)!=worker.key(dict(base,panel="two"))
    assert worker.key(base)!=worker.key(dict(base,source="synthetic"))


@pytest.mark.skipif(os.getenv("ML_TEMP_PG")!="isolated",reason="requires temporary PostgreSQL")
def test_incidents(monkeypatch):
    from app.database import engine,SessionLocal
    from app import models
    from app.routes import auth_routes
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from importlib.util import module_from_spec, spec_from_file_location
    from pathlib import Path

    assert engine.url.database=="postgres" and engine.url.username=="testonly"
    assert engine.url.host=="127.0.0.1"
    models.User.__table__.create(engine,checkfirst=True)
    models.AdminSettings.__table__.create(engine,checkfirst=True)
    with engine.begin() as conn:
        spec=spec_from_file_location("migration",Path(__file__).resolve().parents[1]/"alembic/versions/0027_ml_incidents.py")
        migration=module_from_spec(spec)
        spec.loader.exec_module(migration)
        migration.op=Operations(MigrationContext.configure(conn))
        migration.upgrade()
    monkeypatch.setenv("RECRUITO_ML_EMAIL","on")
    sender=Mock()
    monkeypatch.setattr(auth_routes,"send_email",sender)
    alert=dict(type="performance",source="reviewed",metric="mrr",model="logistic",panel="x")
    key=worker.key(alert)
    with SessionLocal.begin() as db:
        for role in ("user","company","admin"):
            db.add(models.User(name="Test",email=role+"@example.invalid",role=role,password="disabled"))
        db.flush()
        for value in (.2,.1):
            worker.reconcile(db,{"alerts":[dict(alert,value=value)]},{key},worker.now())
        worker.reconcile(db,{"alerts":[]},set(),worker.now())
        snapshot=worker.history(db,1,10)
        assert snapshot["total"]==1
        assert snapshot["items"][0]["resolved"] is None
        assert snapshot["items"][0]["initial"]["value"]==.2
        assert snapshot["items"][0]["latest"]["value"]==.1
    assert worker.send_one() and not worker.send_one()
    sender.assert_called_once()
    assert sender.call_args.args[0]=="admin@example.invalid"
    with SessionLocal.begin() as db:
        worker.reconcile(db,{"alerts":[]},{key},worker.now())
    assert worker.send_one()
    assert sender.call_count==2
    with SessionLocal.begin() as db:
        worker.reconcile(db,{"alerts":[alert]},{key},worker.now())
        assert worker.history(db,1,1)["total"]==2
        db.execute(text("UPDATE users SET is_active=false WHERE role='admin'"))
    assert worker.send_one()
    assert sender.call_count==2
    with SessionLocal() as db:
        assert worker.history(db,1,1)["items"][0]["deliveries"]=={"cancelled":1}

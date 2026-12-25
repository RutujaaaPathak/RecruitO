"""Regression checks for concurrent admin reads and PostgreSQL drift aggregation."""
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timedelta
import os
from threading import Event
from unittest.mock import Mock

import pytest
from sqlalchemy import text

from app.services import ml_monitoring as ml, ranking_drift as drift


@pytest.mark.parametrize("fail", [False, True])
def test_concurrent_snapshot_released_after_completion(monkeypatch, fail):
    joined = Event()

    class JoinedFuture(Future):
        def result(self, timeout=None):
            joined.set()
            return super().result(timeout=5)

    def compute(db, policy):
        assert joined.wait(5)
        if fail:
            raise RuntimeError("synthetic error")
        return {"signals": {}}

    db = Mock()
    monitor = Mock(side_effect=compute)
    monkeypatch.setattr(ml, "Future", JoinedFuture)
    monkeypatch.setattr(ml, "monitor", monitor)
    monkeypatch.setattr(ml.ml_preferences, "read", lambda db: drift.DEFAULTS)
    with ThreadPoolExecutor(2) as pool:
        reads = [pool.submit(ml.dashboard_snapshot, db) for _ in range(2)]
        for read in reads:
            if fail:
                with pytest.raises(RuntimeError, match="synthetic error"):
                    read.result()
            else:
                assert read.result() == {"signals": {}}
    assert monitor.call_count == 1
    monitor.side_effect = None
    monitor.return_value = {"fresh": True}
    assert ml.dashboard_snapshot(db) == {"fresh": True}


@pytest.mark.skipif(os.getenv("ML_TEMP_PG") != "isolated", reason="temporary PostgreSQL only")
def test_postgres_matches_window_reference():
    from app.database import SessionLocal, engine
    assert engine.url.database == "postgres" and engine.url.username == "testonly"
    assert engine.url.host == "127.0.0.1"
    now = datetime(2026, 6, 1)
    model = dict(model="ATS", version="v")
    params = dict(**model, start=now-timedelta(days=28), middle=now-timedelta(days=14), end=now)
    with SessionLocal() as db:
        db.execute(text("""CREATE TEMP TABLE ranking_history (
            id serial, job_id int, application_id int, score float, model text,
            version text, created_at timestamp) ON COMMIT DROP"""))
        for job, at, score, version in [
            (1, params["start"], 80, "v"), (1, params["middle"], 80, "v"),
            (1, params["middle"], 20, "v"), (1, now, 80, "v"),
            (1, now-timedelta(days=1), 80, "other"),
            (2, params["middle"], 40, "v"), (3, params["start"], 40, "v")
        ]:
            db.execute(text("""INSERT INTO ranking_history
                (job_id, application_id, score, model, version, created_at)
                SELECT :job, n, :score, 'ATS', :version, :at FROM generate_series(1,40) n"""),
                dict(job=job, score=score, version=version, at=at))
        actual = drift.live(db, model, now)
        expected = drift._summarize(drift._portable_groups(db, params), drift.DEFAULTS)
        assert actual == expected
        assert actual["shifted"] == 1 and actual["insufficient"] == 2

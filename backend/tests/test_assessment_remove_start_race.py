"""Task 26: remove-assignment vs. start-attempt race.

A company may remove a candidate's assignment only while it is still merely
``assigned`` (``DELETE /assessments/{id}/assignments/{assignment_id}``). A
candidate starts an assignment with an atomic ``assigned -> in_progress``
update on the same row. ``remove_assignment`` read the status and then deleted
without holding a lock, so on PostgreSQL the two could interleave:

  * remove reads ``assigned`` (passes the pre-start check);
  * start commits ``assigned -> in_progress``;
  * remove's DELETE then blocks on the row start just wrote, proceeds once
    start commits, and cascade-deletes the now-active attempt (and any
    answers already saved to it).

The candidate's started attempt is silently destroyed: their next request is a
404. The fix takes a ``FOR UPDATE`` row lock on the assignment and re-reads its
status before deleting, so a concurrent start waits; whichever commits first
wins (start first -> 409, remove first -> the start's conditional update
matches no row and returns 404).

The concurrency test requires a real PostgreSQL server (``DATABASE_URL``) and
is skipped on SQLite, where ``SELECT ... FOR UPDATE`` is a no-op. The
deterministic tests at the bottom always run on SQLite and pin the
(non-concurrent) policy invariants.
"""
import os
import threading
import time
import uuid
from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import models, schemas
from app.routes.company_assessments import remove_assignment


# ---------------------------------------------------------------------------
# PostgreSQL capability detection
# ---------------------------------------------------------------------------

def _postgres_url():
    raw = os.getenv("DATABASE_URL", "")
    if not raw.startswith("postgres"):
        return None
    try:
        url = make_url(raw)
        admin = create_engine(
            url.set(database="postgres"), isolation_level="AUTOCOMMIT"
        )
        with admin.connect():
            pass
        admin.dispose()
        return url
    except Exception:
        return None


PG_URL = _postgres_url()
requires_pg = pytest.mark.skipif(
    PG_URL is None, reason="PostgreSQL not available for concurrency verification"
)


def _tables():
    return [
        models.User.__table__,
        models.Company.__table__,
        models.Assessment.__table__,
        models.AssessmentSection.__table__,
        models.AssessmentAssignment.__table__,
        models.AssessmentQuestion.__table__,
        models.AssessmentAnswer.__table__,
        models.Notification.__table__,
    ]


@pytest.fixture(scope="module")
def pg_engine():
    if PG_URL is None:
        yield None
        return
    dbname = f"recruito_t26_{uuid.uuid4().hex[:8]}"
    admin = create_engine(PG_URL.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{dbname}"'))
    admin.dispose()
    engine = create_engine(PG_URL.set(database=dbname))
    models.Base.metadata.create_all(engine, tables=_tables())
    try:
        yield engine
    finally:
        engine.dispose()
        admin = create_engine(
            PG_URL.set(database="postgres"), isolation_level="AUTOCOMMIT"
        )
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)'))
        admin.dispose()


def _seed_pg(engine):
    """Owner + company + candidate + published assessment + one assignment."""
    with Session(engine) as s:
        owner = models.User(
            name="Owner", email=f"o{uuid.uuid4().hex[:8]}@t26.test", password="x",
            role=models.RoleEnum.company,
        )
        cand = models.User(
            name="Cand", email=f"c{uuid.uuid4().hex[:8]}@t26.test", password="x",
            role=models.RoleEnum.user,
        )
        s.add_all([owner, cand])
        s.flush()
        company = models.Company(user_id=owner.id, name="T26 Co", approved=True)
        s.add(company)
        s.flush()
        a = models.Assessment(
            company_id=company.id, title="Race", duration_minutes=60,
            status=models.CompanyAssessmentStatusEnum.published,
            starts_at=datetime(2020, 1, 1), ends_at=datetime(2030, 1, 1),
        )
        s.add(a)
        s.flush()
        assignment = models.AssessmentAssignment(
            assessment_id=a.id, candidate_id=cand.id
        )
        s.add(assignment)
        s.commit()
        return owner.id, cand.id, a.id, assignment.id


# ---------------------------------------------------------------------------
# Real PostgreSQL concurrency verification
# ---------------------------------------------------------------------------

@requires_pg
def test_start_wins_remove_is_rejected(pg_engine):
    """When a start commits first, the concurrent remove must be rejected with
    a 409 and the active attempt must survive."""
    owner_id, _cand_id, aid, assignment_id = _seed_pg(pg_engine)
    locked = threading.Event()
    release = threading.Event()
    out = {}

    def starter():
        s = Session(pg_engine)
        try:
            # Mirror the route's atomic assigned -> in_progress update, holding
            # the row lock (uncommitted) so the remover is forced to contend.
            res = s.execute(
                text(
                    "UPDATE assessment_assignments SET status = 'in_progress', "
                    "started_at = now() WHERE id = :i AND status = 'assigned'"
                ),
                {"i": assignment_id},
            )
            assert res.rowcount == 1
            locked.set()
            release.wait(timeout=5)
            s.commit()
        except Exception as exc:  # pragma: no cover - surfaced via assertion
            out["starter_error"] = repr(exc)
        finally:
            s.close()

    def remover():
        s = Session(pg_engine)
        try:
            owner = s.get(models.User, owner_id)
            remove_assignment(aid, assignment_id, owner, s)
            out["remove"] = 204
        except HTTPException as exc:
            out["remove"] = exc.status_code
        finally:
            s.close()

    ts = threading.Thread(target=starter)
    ts.start()
    assert locked.wait(5), "starter never acquired the row lock"
    tr = threading.Thread(target=remover)
    tr.start()
    time.sleep(1.0)
    # The remover must block on the assignment row lock, not race past it.
    assert tr.is_alive(), "remove did not block on the assignment row lock"
    release.set()
    ts.join(10)
    tr.join(10)

    assert "starter_error" not in out, out.get("starter_error")
    assert out.get("remove") == 409, f"expected 409, got {out.get('remove')!r}"
    with Session(pg_engine) as s:
        row = s.get(models.AssessmentAssignment, assignment_id)
        assert row is not None, "active attempt was destroyed by remove"
        assert row.status == models.AssessmentAssignmentStatusEnum.in_progress


@requires_pg
def test_remove_wins_start_finds_no_row(pg_engine):
    """When the remove commits first, it is a valid serialization: the row is
    gone and a start's conditional update matches no row (404 at the route)."""
    owner_id, _cand_id, aid, assignment_id = _seed_pg(pg_engine)

    with Session(pg_engine) as s:
        owner = s.get(models.User, owner_id)
        remove_assignment(aid, assignment_id, owner, s)

    with Session(pg_engine) as s:
        assert s.get(models.AssessmentAssignment, assignment_id) is None
        res = s.execute(
            text(
                "UPDATE assessment_assignments SET status = 'in_progress' "
                "WHERE id = :i AND status = 'assigned'"
            ),
            {"i": assignment_id},
        )
        assert res.rowcount == 0


# ---------------------------------------------------------------------------
# Deterministic SQLite policy tests (always run)
# ---------------------------------------------------------------------------

@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _record):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    models.Base.metadata.create_all(engine, tables=_tables())
    s = Session(engine)
    yield s
    s.close()
    engine.dispose()


def _seed_sqlite(db):
    owner = models.User(
        name="Owner", email="o@t26.test", password="x", role=models.RoleEnum.company
    )
    cand = models.User(
        name="Cand", email="c@t26.test", password="x", role=models.RoleEnum.user
    )
    db.add_all([owner, cand])
    db.flush()
    company = models.Company(user_id=owner.id, name="T26 Co", approved=True)
    db.add(company)
    db.flush()
    a = models.Assessment(
        company_id=company.id, title="Race", duration_minutes=60,
        status=models.CompanyAssessmentStatusEnum.published,
        starts_at=datetime(2020, 1, 1), ends_at=datetime(2030, 1, 1),
    )
    db.add(a)
    db.flush()
    return owner, cand, a


def test_sqlite_remove_assigned_ok(db):
    owner, cand, a = _seed_sqlite(db)
    assignment = models.AssessmentAssignment(
        assessment_id=a.id, candidate_id=cand.id
    )
    db.add(assignment)
    db.flush()

    assert remove_assignment(a.id, assignment.id, owner, db) is None
    assert db.get(models.AssessmentAssignment, assignment.id) is None


def test_sqlite_remove_in_progress_blocked(db):
    owner, cand, a = _seed_sqlite(db)
    assignment = models.AssessmentAssignment(
        assessment_id=a.id, candidate_id=cand.id,
        status=models.AssessmentAssignmentStatusEnum.in_progress,
        started_at=datetime.utcnow() - timedelta(minutes=5),
    )
    db.add(assignment)
    db.flush()

    with pytest.raises(HTTPException) as exc:
        remove_assignment(a.id, assignment.id, owner, db)
    assert exc.value.status_code == 409
    assert db.get(models.AssessmentAssignment, assignment.id) is not None


def test_sqlite_remove_submitted_blocked(db):
    owner, cand, a = _seed_sqlite(db)
    assignment = models.AssessmentAssignment(
        assessment_id=a.id, candidate_id=cand.id,
        status=models.AssessmentAssignmentStatusEnum.submitted,
        started_at=datetime.utcnow() - timedelta(minutes=10),
        submitted_at=datetime.utcnow() - timedelta(minutes=5),
    )
    db.add(assignment)
    db.flush()

    with pytest.raises(HTTPException) as exc:
        remove_assignment(a.id, assignment.id, owner, db)
    assert exc.value.status_code == 409
    assert db.get(models.AssessmentAssignment, assignment.id) is not None


def test_sqlite_remove_missing_404(db):
    owner, _cand, a = _seed_sqlite(db)
    with pytest.raises(HTTPException) as exc:
        remove_assignment(a.id, 999999, owner, db)
    assert exc.value.status_code == 404

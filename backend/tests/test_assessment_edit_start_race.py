"""Task 26: content-edit vs. start-attempt race.

Task 23 froze an assessment's paper (sections + questions) and window once any
candidate has started or submitted an attempt: the guard read the assignment
statuses and rejected the edit with 409. That read was not atomic with the
candidate start (an atomic ``assigned -> in_progress`` update on the assignment
row), so on PostgreSQL the two could interleave:

  * edit's guard reads the statuses while every attempt is still ``assigned``
    (passes);
  * start commits ``assigned -> in_progress``;
  * edit then commits its section/question change.

The paper an in-flight candidate is being examined on is silently mutated,
exactly what the freeze was meant to prevent. The fix makes the guard read the
assignment rows ``FOR UPDATE`` so a concurrent start waits on the same rows the
guard locks (and a committed start is observed as ``in_progress`` -> 409).
``update_assessment`` locks the assessment row first so the window-edit path
keeps the same lock order (assessment row before assignment rows) as delete and
assign, avoiding a deadlock.

The concurrency test requires a real PostgreSQL server (``DATABASE_URL``) and
is skipped on SQLite, where ``SELECT ... FOR UPDATE`` is a no-op. The
deterministic tests at the bottom always run on SQLite and pin the
(non-concurrent) policy invariants.
"""
import os
import threading
import time
import uuid
from datetime import datetime

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import models, schemas
from app.routes.company_assessments import add_section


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
    dbname = f"recruito_t26e_{uuid.uuid4().hex[:8]}"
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
            name="Owner", email=f"o{uuid.uuid4().hex[:8]}@t26e.test", password="x",
            role=models.RoleEnum.company,
        )
        cand = models.User(
            name="Cand", email=f"c{uuid.uuid4().hex[:8]}@t26e.test", password="x",
            role=models.RoleEnum.user,
        )
        s.add_all([owner, cand])
        s.flush()
        company = models.Company(user_id=owner.id, name="T26e Co", approved=True)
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
def test_start_wins_paper_edit_is_rejected(pg_engine):
    """When a start commits first, a concurrent paper edit must be rejected with
    a 409 and must not mutate the frozen paper."""
    owner_id, _cand_id, aid, assignment_id = _seed_pg(pg_engine)
    locked = threading.Event()
    release = threading.Event()
    out = {}

    def starter():
        s = Session(pg_engine)
        try:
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

    def editor():
        s = Session(pg_engine)
        try:
            owner = s.get(models.User, owner_id)
            add_section(
                aid,
                schemas.AssessmentSectionCreate(
                    section_type=models.AssessmentSectionTypeEnum.aptitude,
                    title="Late edit",
                ),
                owner,
                s,
            )
            out["edit"] = 201
        except HTTPException as exc:
            out["edit"] = exc.status_code
        finally:
            s.close()

    ts = threading.Thread(target=starter)
    ts.start()
    assert locked.wait(5), "starter never acquired the row lock"
    te = threading.Thread(target=editor)
    te.start()
    time.sleep(1.0)
    # The editor must block on the assignment row lock, not race past it.
    assert te.is_alive(), "edit did not block on the assignment row lock"
    release.set()
    ts.join(10)
    te.join(10)

    assert "starter_error" not in out, out.get("starter_error")
    assert out.get("edit") == 409, f"expected 409, got {out.get('edit')!r}"
    with Session(pg_engine) as s:
        count = s.execute(
            text("SELECT count(*) FROM assessment_sections WHERE assessment_id = :a"),
            {"a": aid},
        ).scalar()
        assert count == 0, "frozen paper was mutated by the losing edit"


@requires_pg
def test_edit_wins_start_proceeds(pg_engine):
    """When the edit commits first, it is a valid serialization: the section is
    added and the start then transitions the attempt normally."""
    owner_id, _cand_id, aid, assignment_id = _seed_pg(pg_engine)

    with Session(pg_engine) as s:
        owner = s.get(models.User, owner_id)
        add_section(
            aid,
            schemas.AssessmentSectionCreate(
                section_type=models.AssessmentSectionTypeEnum.aptitude,
                title="Early edit",
            ),
            owner,
            s,
        )

    with Session(pg_engine) as s:
        res = s.execute(
            text(
                "UPDATE assessment_assignments SET status = 'in_progress' "
                "WHERE id = :i AND status = 'assigned'"
            ),
            {"i": assignment_id},
        )
        assert res.rowcount == 1
    with Session(pg_engine) as s:
        assert s.execute(
            text("SELECT count(*) FROM assessment_sections WHERE assessment_id = :a"),
            {"a": aid},
        ).scalar() == 1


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
        name="Owner", email="o@t26e.test", password="x", role=models.RoleEnum.company
    )
    cand = models.User(
        name="Cand", email="c@t26e.test", password="x", role=models.RoleEnum.user
    )
    db.add_all([owner, cand])
    db.flush()
    company = models.Company(user_id=owner.id, name="T26e Co", approved=True)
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


def _add_section(db, aid, owner):
    return add_section(
        aid,
        schemas.AssessmentSectionCreate(
            section_type=models.AssessmentSectionTypeEnum.aptitude, title="S"
        ),
        owner,
        db,
    )


def test_sqlite_paper_edit_allowed_before_start(db):
    owner, _cand, a = _seed_sqlite(db)
    assert _add_section(db, a.id, owner) is not None


def test_sqlite_paper_edit_blocked_after_start(db):
    owner, cand, a = _seed_sqlite(db)
    db.add(
        models.AssessmentAssignment(
            assessment_id=a.id, candidate_id=cand.id,
            status=models.AssessmentAssignmentStatusEnum.in_progress,
            started_at=datetime.utcnow(),
        )
    )
    db.flush()
    with pytest.raises(HTTPException) as exc:
        _add_section(db, a.id, owner)
    assert exc.value.status_code == 409


def test_sqlite_paper_edit_blocked_after_submit(db):
    owner, cand, a = _seed_sqlite(db)
    db.add(
        models.AssessmentAssignment(
            assessment_id=a.id, candidate_id=cand.id,
            status=models.AssessmentAssignmentStatusEnum.submitted,
            started_at=datetime.utcnow(),
            submitted_at=datetime.utcnow(),
        )
    )
    db.flush()
    with pytest.raises(HTTPException) as exc:
        _add_section(db, a.id, owner)
    assert exc.value.status_code == 409

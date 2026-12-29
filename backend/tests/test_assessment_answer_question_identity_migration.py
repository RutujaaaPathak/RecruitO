"""Migration tests for 0018_answer_question_identity."""

import importlib.util
import sys
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

MIGRATION_PATH = (
    BACKEND_DIR
    / "alembic"
    / "versions"
    / "0018_assessment_answer_question_identity.py"
)


def _load_migration():
    spec = importlib.util.spec_from_file_location("migration_0018", MIGRATION_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _database():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    conn = engine.connect()
    conn.execute(sa.text("CREATE TABLE assessment_questions (id INTEGER PRIMARY KEY)"))
    conn.execute(
        sa.text(
            """
            CREATE TABLE assessment_answers (
                id INTEGER PRIMARY KEY,
                assignment_id INTEGER NOT NULL,
                question_id INTEGER NOT NULL
                    REFERENCES assessment_questions(id),
                selected_option INTEGER,
                UNIQUE (assignment_id, question_id)
            )
            """
        )
    )
    conn.execute(sa.text("INSERT INTO assessment_questions (id) VALUES (1)"))
    conn.execute(
        sa.text(
            "INSERT INTO assessment_answers "
            "(id, assignment_id, question_id, selected_option) "
            "VALUES (1, 1, 1, 0)"
        )
    )
    conn.commit()
    return engine, conn


def _question_fks(conn):
    return [
        fk
        for fk in sa.inspect(conn).get_foreign_keys("assessment_answers")
        if fk.get("constrained_columns") == ["question_id"]
    ]


def test_upgrade_drops_question_fk_and_preserves_answers():
    migration = _load_migration()
    engine, conn = _database()
    context = MigrationContext.configure(conn)

    with Operations.context(context):
        migration.upgrade()
    conn.commit()

    assert _question_fks(conn) == []
    assert conn.execute(
        sa.text("SELECT question_id FROM assessment_answers WHERE id = 1")
    ).scalar_one() == 1

    with Operations.context(context):
        migration.downgrade()
    conn.commit()

    assert len(_question_fks(conn)) == 1
    assert conn.execute(
        sa.text("SELECT question_id FROM assessment_answers WHERE id = 1")
    ).scalar_one() == 1

    conn.close()
    engine.dispose()


def test_upgrade_tolerates_missing_table():
    migration = _load_migration()
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    conn = engine.connect()
    context = MigrationContext.configure(conn)

    with Operations.context(context):
        migration.upgrade()
        migration.downgrade()

    conn.close()
    engine.dispose()

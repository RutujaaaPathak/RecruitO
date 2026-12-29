"""Migration tests for 0017_ai_assessment_generation.

Runs the migration's upgrade/downgrade against a minimal pre-0017 SQLite
schema. The migration is dialect-aware: PostgreSQL gets real enum types while
SQLite uses string columns, so the same code is exercised hermetically.
"""

import importlib.util
import sys
from pathlib import Path

import sqlalchemy as sa
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

MIGRATION_PATH = (
    BACKEND_DIR / "alembic" / "versions" / "0017_ai_assessment_generation.py"
)


def _load_migration():
    spec = importlib.util.spec_from_file_location("migration_0017", MIGRATION_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _execute(conn, *statements):
    for statement in statements:
        conn.execute(sa.text(statement))


def _pre_0017_schema(conn):
    _execute(
        conn,
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY,
            name VARCHAR(255) NOT NULL,
            email VARCHAR(255) NOT NULL,
            password VARCHAR(255) NOT NULL,
            role VARCHAR(16),
            created_at DATETIME
        )
        """,
        """
        CREATE TABLE companies (
            id INTEGER PRIMARY KEY,
            user_id INTEGER,
            name VARCHAR(255)
        )
        """,
        """
        CREATE TABLE assessments (
            id INTEGER PRIMARY KEY,
            company_id INTEGER,
            title VARCHAR(255),
            status VARCHAR(20)
        )
        """,
        """
        CREATE TABLE assessment_sections (
            id INTEGER PRIMARY KEY,
            assessment_id INTEGER,
            section_type VARCHAR(32),
            title VARCHAR(255),
            section_order INTEGER
        )
        """,
        """
        CREATE TABLE assessment_questions (
            id INTEGER PRIMARY KEY,
            section_id INTEGER,
            question_type VARCHAR(16),
            question_text TEXT,
            question_order INTEGER,
            created_at DATETIME,
            updated_at DATETIME
        )
        """,
        """
        CREATE TABLE assessment_assignments (
            id INTEGER PRIMARY KEY,
            assessment_id INTEGER,
            candidate_id INTEGER,
            status VARCHAR(16),
            assigned_at DATETIME,
            created_at DATETIME,
            updated_at DATETIME
        )
        """,
        "INSERT INTO users (id, name, email, password) "
        "VALUES (1, 'User', 'user@example.com', 'hashed')",
        "INSERT INTO companies (id, user_id, name) VALUES (1, 1, 'Acme')",
        "INSERT INTO assessments (id, company_id, title, status) "
        "VALUES (1, 1, 'Screening', 'published')",
        "INSERT INTO assessment_sections "
        "(id, assessment_id, section_type, title, section_order) "
        "VALUES (1, 1, 'technical', 'Technical', 1)",
        "INSERT INTO assessment_questions "
        "(id, section_id, question_type, question_text, question_order) "
        "VALUES (1, 1, 'mcq', 'Existing question', 1)",
        "INSERT INTO assessment_assignments "
        "(id, assessment_id, candidate_id, status) "
        "VALUES (1, 1, 1, 'assigned')",
    )


def _database():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    conn = engine.connect()
    _pre_0017_schema(conn)
    conn.commit()
    return engine, conn


def test_migration_revision_chain_is_head():
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option(
        "script_location", str(BACKEND_DIR / "alembic")
    )
    script = ScriptDirectory.from_config(cfg)
    # One base, one head and no branches. A new migration must extend this list.
    recent = [
        "0045_practice_interviews",
        "0044_execution_jobs",
        "0043_offers_joining",
        "0042_recruitment_workflows",
        "0041_talent_discovery",
        "0040_hiring_teams",
        "0039_job_deadlines",
        "0038_job_discovery",
        "0037_resume_intelligence",
        "0036_project_mentor",
        "0035_resource_details",
        "0034_adaptive_learning",
        "0033_knowledge_attempts",
        "0032_learning_resources",
        "0031_career_roadmap",
        "0030_code_review",
        "0029_interview_schedule",
        "0028_ml_preferences",
    ]
    assert script.get_heads() == [recent[0]]
    assert len(script.get_bases()) == 1
    chain = list(script.walk_revisions())
    assert [r.revision for r in chain[: len(recent)]] == recent
    assert [r.down_revision for r in chain[:-1]] == [r.revision for r in chain[1:]]
    assert len(chain) == len(list((BACKEND_DIR / "alembic" / "versions").glob("[0-9]*.py")))
    assert script.get_revision("0028_ml_preferences").down_revision == "0027_ml_incidents"
    assert script.get_revision("0027_ml_incidents").down_revision == "0026_relevance_reviews"
    assert script.get_revision("0026_relevance_reviews").down_revision == "0025_ranking_history"
    assert script.get_revision("0025_ranking_history").down_revision == "0024_account_deletion"
    assert script.get_revision("0024_account_deletion").down_revision == "0023_account_preferences"
    assert script.get_revision("0023_account_preferences").down_revision == "0022_admin_controls"
    revision = script.get_revision("0017_ai_assessment_generation")
    assert revision.down_revision == "0016_aptitude_common"
    previous_head = script.get_revision("0018_answer_question_identity")
    assert previous_head.down_revision == "0017_ai_assessment_generation"
    migration = script.get_revision("0019_assessment_types")
    assert migration.down_revision == "0018_answer_question_identity"
    progress = script.get_revision("0020_simple_job_progress")
    assert progress.down_revision == "0019_assessment_types"
    guides = script.get_revision("0021_coding_guide_usage")
    assert guides.down_revision == progress.revision
    head = script.get_revision("0022_admin_controls")
    assert head.down_revision == guides.revision


def test_migration_revision_ids_fit_alembic_version_column():
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    script = ScriptDirectory.from_config(cfg)
    for revision in script.walk_revisions():
        assert len(revision.revision) <= 32, (
            f"{revision.revision} exceeds the alembic_version varchar(32) column"
        )


def test_upgrade_backfills_and_adds_schema():
    migration = _load_migration()
    engine, conn = _database()
    context = MigrationContext.configure(conn)

    with Operations.context(context):
        migration.upgrade()
    conn.commit()

    inspector = sa.inspect(conn)
    tables = set(inspector.get_table_names())
    assert "assessment_generation_jobs" in tables
    assert "candidate_topic_performance" in tables

    question_columns = {
        column["name"]: column
        for column in inspector.get_columns("assessment_questions")
    }
    for name in (
        "source",
        "generation_job_id",
        "content_hash",
        "validation_status",
        "validation_notes",
        "review_status",
        "reviewed_by",
        "reviewed_at",
        "model_used",
        "prompt_version",
        "generated_at",
    ):
        assert name in question_columns
    assert question_columns["source"]["nullable"] is False
    assert question_columns["validation_status"]["nullable"] is False
    assert question_columns["review_status"]["nullable"] is False

    assignment_columns = {
        column["name"]: column
        for column in inspector.get_columns("assessment_assignments")
    }
    assert "paper_snapshot" in assignment_columns
    assert "paper_version" in assignment_columns
    assert assignment_columns["paper_version"]["nullable"] is False

    job_columns = {
        column["name"]
        for column in inspector.get_columns("assessment_generation_jobs")
    }
    assert {
        "company_id",
        "assessment_id",
        "section_id",
        "created_by",
        "status",
        "request",
        "result_summary",
        "attempts",
        "max_attempts",
        "cancel_requested",
        "created_at",
        "updated_at",
    } <= job_columns

    performance_columns = {
        column["name"]
        for column in inspector.get_columns("candidate_topic_performance")
    }
    assert {
        "user_id",
        "topic",
        "section_type",
        "attempts",
        "correct",
        "incorrect",
        "total_score",
        "maximum_score",
        "last_attempt_at",
        "updated_at",
    } <= performance_columns

    question_row = conn.execute(
        sa.text(
            "SELECT source, validation_status, review_status "
            "FROM assessment_questions WHERE id = 1"
        )
    ).one()
    assert tuple(question_row) == ("manual", "valid", "approved")

    paper_version = conn.execute(
        sa.text(
            "SELECT paper_version FROM assessment_assignments WHERE id = 1"
        )
    ).scalar_one()
    assert paper_version == 1

    question_indexes = {
        index["name"]
        for index in inspector.get_indexes("assessment_questions")
    }
    assert {
        "ix_assessment_questions_generation_job_id",
        "ix_assessment_questions_content_hash",
        "ix_assessment_questions_reviewed_by",
    } <= question_indexes

    performance_unique = {
        constraint["name"]
        for constraint in inspector.get_unique_constraints(
            "candidate_topic_performance"
        )
    }
    assert (
        "uq_candidate_topic_performance_user_topic_section"
        in performance_unique
    )

    with Operations.context(context):
        migration.upgrade()
    conn.commit()

    conn.close()
    engine.dispose()


def test_downgrade_restores_previous_schema_and_is_reversible():
    migration = _load_migration()
    engine, conn = _database()
    context = MigrationContext.configure(conn)

    with Operations.context(context):
        migration.upgrade()
    conn.commit()

    with Operations.context(context):
        migration.downgrade()
    conn.commit()

    inspector = sa.inspect(conn)
    tables = set(inspector.get_table_names())
    assert "assessment_generation_jobs" not in tables
    assert "candidate_topic_performance" not in tables

    question_columns = {
        column["name"]
        for column in inspector.get_columns("assessment_questions")
    }
    assert "source" not in question_columns
    assert "generation_job_id" not in question_columns
    assert "content_hash" not in question_columns
    assert "validation_status" not in question_columns
    assert "review_status" not in question_columns
    assert "reviewed_by" not in question_columns
    assert "generated_at" not in question_columns

    assignment_columns = {
        column["name"]
        for column in inspector.get_columns("assessment_assignments")
    }
    assert "paper_snapshot" not in assignment_columns
    assert "paper_version" not in assignment_columns

    assert conn.execute(
        sa.text("SELECT question_text FROM assessment_questions WHERE id = 1")
    ).scalar_one() == "Existing question"

    with Operations.context(context):
        migration.upgrade()
    conn.commit()

    inspector = sa.inspect(conn)
    assert "assessment_generation_jobs" in set(inspector.get_table_names())
    assert "paper_version" in {
        column["name"]
        for column in inspector.get_columns("assessment_assignments")
    }

    conn.close()
    engine.dispose()


def test_assessment_and_practice_type_migration_is_additive_and_idempotent():
    path = (
        BACKEND_DIR
        / "alembic"
        / "versions"
        / "0019_assessment_and_practice_types.py"
    )
    spec = importlib.util.spec_from_file_location("migration_0019", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    conn = engine.connect()
    _execute(
        conn,
        "CREATE TABLE assessments (id INTEGER PRIMARY KEY, title VARCHAR(255))",
        """
        CREATE TABLE aptitude_tests (
            id INTEGER PRIMARY KEY,
            section VARCHAR(32) DEFAULT 'mixed'
        )
        """,
        "INSERT INTO assessments (id, title) VALUES (1, 'Screening')",
        "INSERT INTO aptitude_tests (id) VALUES (1)",
    )
    conn.commit()
    context = MigrationContext.configure(conn)

    with Operations.context(context):
        migration.upgrade()
        migration.upgrade()
    conn.commit()

    inspector = sa.inspect(conn)
    assessment_columns = {
        c["name"] for c in inspector.get_columns("assessments")
    }
    practice_columns = {
        c["name"] for c in inspector.get_columns("aptitude_tests")
    }
    assert "assessment_type" in assessment_columns
    assert "practice_type" in practice_columns
    assert "difficulty" in practice_columns
    assert conn.execute(
        sa.text("SELECT assessment_type FROM assessments WHERE id = 1")
    ).scalar_one() == "aptitude"
    assert conn.execute(
        sa.text("SELECT practice_type, difficulty FROM aptitude_tests WHERE id = 1")
    ).one() == ("aptitude", "mixed")

    with Operations.context(context):
        migration.downgrade()
    conn.commit()
    inspector = sa.inspect(conn)
    assert "assessment_type" not in {
        c["name"] for c in inspector.get_columns("assessments")
    }
    assert "practice_type" not in {
        c["name"] for c in inspector.get_columns("aptitude_tests")
    }

    conn.close()
    engine.dispose()

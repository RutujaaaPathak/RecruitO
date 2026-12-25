"""AI assessment generation: jobs, provenance, snapshots, topic performance

Adds the persistence layer for AI-generated company assessments without
duplicating the existing assessment tables:

* ``assessment_generation_jobs`` — durable Ollama/Qwen generation jobs.
* ``assessment_questions`` — source/validation/review provenance columns.
* ``assessment_assignments`` — immutable per-assignment paper snapshot.
* ``candidate_topic_performance`` — weak-topic aggregates for adaptive practice.

Existing manual questions are backfilled as ``manual`` / ``valid`` /
``approved`` so current behaviour is unchanged. Downgrade removes every
addition and is safe to re-run.

Revision ID: 0017_ai_assessment_generation
Revises: 0016_aptitude_common
Create Date: 2026-11-02
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "0017_ai_assessment_generation"
down_revision = "0016_aptitude_common"
branch_labels = None
depends_on = None

_JOB_STATUS_VALUES = (
    "queued",
    "running",
    "succeeded",
    "partial",
    "failed",
    "cancelled",
)
_QUESTION_SOURCE_VALUES = ("manual", "ai")
_VALIDATION_STATUS_VALUES = ("pending", "valid", "invalid", "needs_review")
_REVIEW_STATUS_VALUES = ("draft", "approved", "rejected")
_SECTION_TYPE_VALUES = (
    "aptitude",
    "technical",
    "coding",
    "hr",
    "technical_interview",
)

_JOB_STATUS_ENUM = "assessmentgenerationjobstatusenum"
_QUESTION_SOURCE_ENUM = "assessmentquestionsourceenum"
_VALIDATION_STATUS_ENUM = "assessmentquestionvalidationstatusenum"
_REVIEW_STATUS_ENUM = "assessmentquestionreviewstatusenum"
_SECTION_TYPE_ENUM = "assessmentsectiontypeenum"

_NEW_ENUMS = (
    (_JOB_STATUS_ENUM, _JOB_STATUS_VALUES),
    (_QUESTION_SOURCE_ENUM, _QUESTION_SOURCE_VALUES),
    (_VALIDATION_STATUS_ENUM, _VALIDATION_STATUS_VALUES),
    (_REVIEW_STATUS_ENUM, _REVIEW_STATUS_VALUES),
)

_QUESTION_PROVENANCE_COLUMNS = (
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
)

_QUESTION_PROVENANCE_INDEXES = (
    "ix_assessment_questions_generation_job_id",
    "ix_assessment_questions_content_hash",
    "ix_assessment_questions_reviewed_by",
)


def _is_postgres(bind) -> bool:
    return bind.dialect.name == "postgresql"


def _column(inspector, table: str, name: str):
    return next(
        (c for c in inspector.get_columns(table) if c["name"] == name), None
    )


def _index_missing(inspector, table: str, index: str) -> bool:
    return not any(i["name"] == index for i in inspector.get_indexes(table))


def _ensure_enum(bind, name: str, values) -> None:
    if not _is_postgres(bind):
        return
    inspector = sa.inspect(bind)
    if not any(e["name"] == name for e in inspector.get_enums()):
        postgresql.ENUM(*values, name=name).create(bind)


def _enum_column(name: str, values):
    if _is_postgres(op.get_bind()):
        return postgresql.ENUM(*values, name=name, create_type=False)
    return sa.String()


def _bool_default(bind, value: bool):
    return sa.text("true" if value else "false") if _is_postgres(bind) else sa.text(
        "1" if value else "0"
    )


def _create_index_if_missing(table: str, index: str, columns) -> None:
    inspector = sa.inspect(op.get_bind())
    if _index_missing(inspector, table, index):
        op.create_index(index, table, columns)


def _drop_index_if_exists(table: str, index: str) -> None:
    inspector = sa.inspect(op.get_bind())
    if not _index_missing(inspector, table, index):
        op.drop_index(index, table_name=table)


def _drop_column_if_exists(table: str, column: str) -> None:
    inspector = sa.inspect(op.get_bind())
    if _column(inspector, table, column) is not None:
        op.drop_column(table, column)


def _drop_question_provenance_columns() -> None:
    inspector = sa.inspect(op.get_bind())
    existing = [
        name
        for name in _QUESTION_PROVENANCE_COLUMNS
        if _column(inspector, "assessment_questions", name) is not None
    ]
    if not existing:
        return
    with op.batch_alter_table("assessment_questions") as batch_op:
        for name in existing:
            batch_op.drop_column(name)


def upgrade() -> None:
    bind = op.get_bind()
    for name, values in _NEW_ENUMS:
        _ensure_enum(bind, name, values)

    inspector = sa.inspect(bind)
    if not inspector.has_table("assessment_generation_jobs"):
        op.create_table(
            "assessment_generation_jobs",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "company_id",
                sa.Integer(),
                sa.ForeignKey("companies.id"),
                nullable=False,
            ),
            sa.Column(
                "assessment_id",
                sa.Integer(),
                sa.ForeignKey("assessments.id"),
                nullable=False,
            ),
            sa.Column(
                "section_id",
                sa.Integer(),
                sa.ForeignKey("assessment_sections.id"),
                nullable=True,
            ),
            sa.Column(
                "created_by",
                sa.Integer(),
                sa.ForeignKey("users.id"),
                nullable=True,
            ),
            sa.Column(
                "status",
                _enum_column(_JOB_STATUS_ENUM, _JOB_STATUS_VALUES),
                nullable=False,
                server_default="queued",
            ),
            sa.Column("request", sa.JSON(), nullable=True),
            sa.Column("result_summary", sa.JSON(), nullable=True),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("provider", sa.String(), nullable=True),
            sa.Column("model", sa.String(), nullable=True),
            sa.Column("prompt_version", sa.String(), nullable=True),
            sa.Column(
                "attempts",
                sa.Integer(),
                nullable=False,
                server_default="0",
            ),
            sa.Column(
                "max_attempts",
                sa.Integer(),
                nullable=False,
                server_default="3",
            ),
            sa.Column(
                "cancel_requested",
                sa.Boolean(),
                nullable=False,
                server_default=_bool_default(bind, False),
            ),
            sa.Column("started_at", sa.DateTime(), nullable=True),
            sa.Column("finished_at", sa.DateTime(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(),
                nullable=False,
                server_default=sa.func.now(),
            ),
        )

    for index, columns in (
        ("ix_assessment_generation_jobs_id", ["id"]),
        ("ix_assessment_generation_jobs_company_id", ["company_id"]),
        ("ix_assessment_generation_jobs_assessment_id", ["assessment_id"]),
        ("ix_assessment_generation_jobs_section_id", ["section_id"]),
        ("ix_assessment_generation_jobs_created_by", ["created_by"]),
        (
            "ix_assessment_generation_jobs_assessment_status",
            ["assessment_id", "status"],
        ),
        (
            "ix_assessment_generation_jobs_status_created",
            ["status", "created_at"],
        ),
    ):
        _create_index_if_missing("assessment_generation_jobs", index, columns)

    inspector = sa.inspect(bind)
    if _column(inspector, "assessment_questions", "source") is None:
        op.add_column(
            "assessment_questions",
            sa.Column(
                "source",
                _enum_column(_QUESTION_SOURCE_ENUM, _QUESTION_SOURCE_VALUES),
                nullable=False,
                server_default="manual",
            ),
        )
    if _column(inspector, "assessment_questions", "generation_job_id") is None:
        generation_job_column = sa.Column(
            "generation_job_id",
            sa.Integer(),
            sa.ForeignKey(
                "assessment_generation_jobs.id",
                ondelete="SET NULL",
                name="fk_assessment_questions_generation_job_id",
            ),
            nullable=True,
        )
        if _is_postgres(bind):
            op.add_column("assessment_questions", generation_job_column)
        else:
            with op.batch_alter_table("assessment_questions") as batch_op:
                batch_op.add_column(generation_job_column)
    if _column(inspector, "assessment_questions", "content_hash") is None:
        op.add_column(
            "assessment_questions",
            sa.Column("content_hash", sa.String(length=64), nullable=True),
        )
    if _column(inspector, "assessment_questions", "validation_status") is None:
        op.add_column(
            "assessment_questions",
            sa.Column(
                "validation_status",
                _enum_column(
                    _VALIDATION_STATUS_ENUM, _VALIDATION_STATUS_VALUES
                ),
                nullable=False,
                server_default="valid",
            ),
        )
    if _column(inspector, "assessment_questions", "validation_notes") is None:
        op.add_column(
            "assessment_questions",
            sa.Column("validation_notes", sa.JSON(), nullable=True),
        )
    if _column(inspector, "assessment_questions", "review_status") is None:
        op.add_column(
            "assessment_questions",
            sa.Column(
                "review_status",
                _enum_column(_REVIEW_STATUS_ENUM, _REVIEW_STATUS_VALUES),
                nullable=False,
                server_default="approved",
            ),
        )
    if _column(inspector, "assessment_questions", "reviewed_by") is None:
        reviewed_by_column = sa.Column(
            "reviewed_by",
            sa.Integer(),
            sa.ForeignKey(
                "users.id",
                ondelete="SET NULL",
                name="fk_assessment_questions_reviewed_by",
            ),
            nullable=True,
        )
        if _is_postgres(bind):
            op.add_column("assessment_questions", reviewed_by_column)
        else:
            with op.batch_alter_table("assessment_questions") as batch_op:
                batch_op.add_column(reviewed_by_column)
    if _column(inspector, "assessment_questions", "reviewed_at") is None:
        op.add_column(
            "assessment_questions",
            sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        )
    if _column(inspector, "assessment_questions", "model_used") is None:
        op.add_column(
            "assessment_questions",
            sa.Column("model_used", sa.String(), nullable=True),
        )
    if _column(inspector, "assessment_questions", "prompt_version") is None:
        op.add_column(
            "assessment_questions",
            sa.Column("prompt_version", sa.String(), nullable=True),
        )
    if _column(inspector, "assessment_questions", "generated_at") is None:
        op.add_column(
            "assessment_questions",
            sa.Column("generated_at", sa.DateTime(), nullable=True),
        )

    for index, columns in (
        (
            "ix_assessment_questions_generation_job_id",
            ["generation_job_id"],
        ),
        ("ix_assessment_questions_content_hash", ["content_hash"]),
        ("ix_assessment_questions_reviewed_by", ["reviewed_by"]),
    ):
        _create_index_if_missing("assessment_questions", index, columns)

    inspector = sa.inspect(bind)
    if _column(inspector, "assessment_assignments", "paper_snapshot") is None:
        op.add_column(
            "assessment_assignments",
            sa.Column("paper_snapshot", sa.JSON(), nullable=True),
        )
    if _column(inspector, "assessment_assignments", "paper_version") is None:
        op.add_column(
            "assessment_assignments",
            sa.Column(
                "paper_version",
                sa.Integer(),
                nullable=False,
                server_default="1",
            ),
        )

    inspector = sa.inspect(bind)
    if not inspector.has_table("candidate_topic_performance"):
        op.create_table(
            "candidate_topic_performance",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id"),
                nullable=False,
            ),
            sa.Column("topic", sa.String(), nullable=False),
            sa.Column(
                "section_type",
                _enum_column(_SECTION_TYPE_ENUM, _SECTION_TYPE_VALUES),
                nullable=False,
            ),
            sa.Column(
                "attempts",
                sa.Integer(),
                nullable=False,
                server_default="0",
            ),
            sa.Column(
                "correct",
                sa.Integer(),
                nullable=False,
                server_default="0",
            ),
            sa.Column(
                "incorrect",
                sa.Integer(),
                nullable=False,
                server_default="0",
            ),
            sa.Column(
                "total_score",
                sa.Integer(),
                nullable=False,
                server_default="0",
            ),
            sa.Column(
                "maximum_score",
                sa.Integer(),
                nullable=False,
                server_default="0",
            ),
            sa.Column("last_attempt_at", sa.DateTime(), nullable=True),
            sa.Column(
                "updated_at",
                sa.DateTime(),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.UniqueConstraint(
                "user_id",
                "topic",
                "section_type",
                name="uq_candidate_topic_performance_user_topic_section",
            ),
        )

    for index, columns in (
        ("ix_candidate_topic_performance_id", ["id"]),
        ("ix_candidate_topic_performance_user_id", ["user_id"]),
        (
            "ix_candidate_topic_performance_user_section",
            ["user_id", "section_type"],
        ),
    ):
        _create_index_if_missing("candidate_topic_performance", index, columns)

    op.execute(
        "UPDATE assessment_questions "
        "SET source = 'manual', "
        "validation_status = 'valid', "
        "review_status = 'approved' "
        "WHERE source IS NULL "
        "OR validation_status IS NULL "
        "OR review_status IS NULL"
    )
    op.execute(
        "UPDATE assessment_assignments "
        "SET paper_version = 1 "
        "WHERE paper_version IS NULL"
    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if inspector.has_table("candidate_topic_performance"):
        op.drop_table("candidate_topic_performance")

    _drop_column_if_exists("assessment_assignments", "paper_version")
    _drop_column_if_exists("assessment_assignments", "paper_snapshot")

    for index in _QUESTION_PROVENANCE_INDEXES:
        _drop_index_if_exists("assessment_questions", index)
    _drop_question_provenance_columns()

    inspector = sa.inspect(bind)
    if inspector.has_table("assessment_generation_jobs"):
        op.drop_table("assessment_generation_jobs")

    if _is_postgres(bind):
        for name, _ in _NEW_ENUMS:
            op.execute(sa.text(f'DROP TYPE IF EXISTS "{name}"'))

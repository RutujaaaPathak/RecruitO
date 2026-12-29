"""Enable assessment types and separate MCQ practice categories.

This migration closes the gap between the ORM and the Alembic history:

* ``assessments.assessment_type`` and its PostgreSQL enum were declared in the
  model but never created by a migration, so a migrated database could not
  store Aptitude / Technical MCQ / Coding assessment types.
* ``aptitude_tests.practice_type`` and ``difficulty`` let Technical MCQ
  practice reuse the existing timed MCQ tables and generation engine without
  a duplicate service or table.

Both changes are additive and idempotent.

Revision ID: 0019_assessment_types
Revises: 0018_answer_question_identity
Create Date: 2026-11-23
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0019_assessment_types"
down_revision = "0018_answer_question_identity"
branch_labels = None
depends_on = None

_ENUM_NAME = "assessmenttypeenum"
_ENUM_VALUES = ("aptitude", "technical_mcq", "coding")


def _is_postgres(bind) -> bool:
    return bind.dialect.name == "postgresql"


def _column(inspector, table: str, name: str):
    return next(
        (c for c in inspector.get_columns(table) if c["name"] == name), None
    )


def _ensure_enum(bind) -> None:
    if not _is_postgres(bind):
        return
    inspector = sa.inspect(bind)
    if not any(e["name"] == _ENUM_NAME for e in inspector.get_enums()):
        postgresql.ENUM(*_ENUM_VALUES, name=_ENUM_NAME).create(bind)


def _enum_column(bind):
    if _is_postgres(bind):
        return postgresql.ENUM(*_ENUM_VALUES, name=_ENUM_NAME, create_type=False)
    return sa.String()


def upgrade():
    bind = op.get_bind()
    _ensure_enum(bind)
    inspector = sa.inspect(bind)

    if _column(inspector, "assessments", "assessment_type") is None:
        op.add_column(
            "assessments",
            sa.Column("assessment_type", _enum_column(bind), nullable=True),
        )
    op.execute(
        "UPDATE assessments SET assessment_type = 'aptitude' "
        "WHERE assessment_type IS NULL"
    )

    for name, default in (("practice_type", "aptitude"), ("difficulty", "mixed")):
        if _column(inspector, "aptitude_tests", name) is None:
            op.add_column(
                "aptitude_tests",
                sa.Column(
                    name,
                    sa.String(),
                    nullable=False,
                    server_default=default,
                ),
            )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    for name in ("difficulty", "practice_type"):
        if _column(inspector, "aptitude_tests", name) is not None:
            op.drop_column("aptitude_tests", name)
    if _column(inspector, "assessments", "assessment_type") is not None:
        op.drop_column("assessments", "assessment_type")

    if _is_postgres(bind):
        inspector = sa.inspect(bind)
        if any(e["name"] == _ENUM_NAME for e in inspector.get_enums()):
            postgresql.ENUM(name=_ENUM_NAME).drop(bind)

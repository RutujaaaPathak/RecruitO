"""Decouple assessment answers from live question rows

Snapshot assignments are answered from their frozen paper, but
``assessment_answers.question_id`` referenced ``assessment_questions.id``.
Deleting a live question after assignment (allowed until an attempt starts)
therefore made the candidate's later answer fail the foreign key. The snapshot
already carries the question identity, so answers must not require the live row
to still exist.

Downgrade restores the foreign key; it can fail if answers already reference
questions that were deleted after this migration.

Revision ID: 0018_answer_question_identity
Revises: 0017_ai_assessment_generation
Create Date: 2026-11-04
"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "0018_answer_question_identity"
down_revision = "0017_ai_assessment_generation"
branch_labels = None
depends_on = None

_TABLE = "assessment_answers"
_QUESTION_TABLE = "assessment_questions"
_COLUMN = "question_id"
_SQLITE_FK_NAME = "fk_assessment_answers_question_id_assessment_questions"
_SQLITE_NAMING_CONVENTION = {
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"
}


def _question_foreign_keys(inspector):
    return [
        fk
        for fk in inspector.get_foreign_keys(_TABLE)
        if fk.get("constrained_columns") == [_COLUMN]
    ]


def _inspector(bind):
    try:
        return sa.inspect(bind)
    except sa.exc.NoInspectionAvailable:
        return None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = _inspector(bind)
    if inspector is not None and not inspector.has_table(_TABLE):
        return

    if bind.dialect.name == "sqlite":
        if inspector is None:
            return
        # SQLite cannot drop a constraint in place; batch mode rebuilds the
        # table without it. The naming convention makes the unnamed legacy
        # constraint addressable during the rebuild.
        with op.batch_alter_table(
            _TABLE,
            recreate="always",
            naming_convention=_SQLITE_NAMING_CONVENTION,
        ) as batch_op:
            batch_op.drop_constraint(_SQLITE_FK_NAME, type_="foreignkey")
        return

    if inspector is None:
        op.drop_constraint(
            f"{_TABLE}_{_COLUMN}_fkey", _TABLE, type_="foreignkey"
        )
        return
    for fk in _question_foreign_keys(inspector):
        op.drop_constraint(fk["name"], _TABLE, type_="foreignkey")


def downgrade() -> None:
    bind = op.get_bind()
    inspector = _inspector(bind)
    if inspector is not None and not inspector.has_table(_TABLE):
        return
    if inspector is not None and _question_foreign_keys(inspector):
        return

    if bind.dialect.name == "sqlite":
        if inspector is None:
            return
        with op.batch_alter_table(
            _TABLE,
            recreate="always",
            naming_convention=_SQLITE_NAMING_CONVENTION,
        ) as batch_op:
            batch_op.create_foreign_key(
                _SQLITE_FK_NAME,
                _QUESTION_TABLE,
                [_COLUMN],
                ["id"],
            )
        return

    op.create_foreign_key(
        f"{_TABLE}_{_COLUMN}_fkey",
        _TABLE,
        _QUESTION_TABLE,
        [_COLUMN],
        ["id"],
    )

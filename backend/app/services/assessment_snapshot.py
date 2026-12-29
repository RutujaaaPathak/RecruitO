"""Immutable per-assignment assessment paper snapshots.

The live question bank is editable until a candidate starts an attempt, so an
assignment captures a self-contained copy of the paper at assignment time. All
candidate-facing content and grading for that assignment then read the snapshot
instead of the mutable bank, while legacy assignments with no snapshot keep
using the live bank.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app import models
from app.services import adaptive_irt

SNAPSHOT_VERSION = 1

_QUESTION_TYPE_BY_SECTION = {
    models.AssessmentSectionTypeEnum.coding: models.AssessmentQuestionTypeEnum.coding,
    models.AssessmentSectionTypeEnum.aptitude: models.AssessmentQuestionTypeEnum.mcq,
    models.AssessmentSectionTypeEnum.technical: models.AssessmentQuestionTypeEnum.mcq,
}


class IncompleteAssessmentError(ValueError):
    """Raised when an assessment has sections that cannot form a paper."""


def _value(value: Any) -> Any:
    return value.value if hasattr(value, "value") else value


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _parse_datetime(value: Any) -> datetime | None:
    if value is None or isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value)


def _question_dict(question: models.AssessmentQuestion) -> dict[str, Any]:
    return {
        "id": question.id,
        "question_type": _value(question.question_type),
        "question_text": question.question_text,
        "question_order": question.question_order,
        "options": copy.deepcopy(question.options),
        "correct_index": question.correct_index,
        "marks": question.marks,
        "explanation": question.explanation,
        "title": question.title,
        "category": question.category,
        "difficulty": question.difficulty,
        "input_format": question.input_format,
        "output_format": question.output_format,
        "constraints": question.constraints,
        "sample_cases": copy.deepcopy(question.sample_cases),
        "hidden_cases": copy.deepcopy(question.hidden_cases),
        "time_limit_seconds": question.time_limit_seconds,
        "supported_languages": copy.deepcopy(question.supported_languages),
    }


def interview_items(section):
    """Negative ids reserve a separate namespace from persisted bank ids."""
    if section.section_type not in ("hr", "technical_interview"):
        return []
    items = (section.settings or {}).get("voice_round_v1") or []
    return [
        dict(id=-(section.id * 10 + i), question_type="interview",
             question_order=i, question_text=item["question_text"],
             category=item["category"], marks=10, rubric=item)
        for i, item in enumerate(items, 1)
    ]


def _section_dict(
    section: models.AssessmentSection,
    questions: list[models.AssessmentQuestion],
) -> dict[str, Any]:
    return {
        "id": section.id,
        "section_type": _value(section.section_type),
        "title": section.title,
        "section_order": section.section_order,
        "marks": section.marks,
        "settings": copy.deepcopy(section.settings),
        "questions": interview_items(section) or [_question_dict(q) for q in questions],
    }


def _assessment_dict(assessment: models.Assessment) -> dict[str, Any]:
    return {
        "id": assessment.id,
        "title": assessment.title,
        "description": assessment.description,
        "instructions": assessment.instructions,
        "assessment_type": _value(assessment.assessment_type),
        "status": _value(assessment.status),
        "duration_minutes": assessment.duration_minutes,
        "starts_at": _iso(assessment.starts_at),
        "ends_at": _iso(assessment.ends_at),
    }


def build_paper_snapshot(
    db, assessment: models.Assessment, *, now: datetime | None = None
) -> dict[str, Any]:
    """Build (and validate) the immutable paper for one assessment.

    Every question-bearing section must independently contribute at least one
    approved, valid question. Draft/rejected/invalid questions are omitted
    everywhere, so a partially reviewed assessment can never be assigned with a
    paper that silently skips a section.
    """
    sections = (
        db.query(models.AssessmentSection)
        .filter(models.AssessmentSection.assessment_id == assessment.id)
        .order_by(models.AssessmentSection.section_order)
        .all()
    )
    if not sections:
        raise IncompleteAssessmentError(
            "Cannot assign candidates to an assessment without any sections"
        )

    snapshot_sections: list[dict[str, Any]] = []
    missing: list[str] = []
    for section in sections:
        required_type = _QUESTION_TYPE_BY_SECTION.get(section.section_type)
        questions = (
            db.query(models.AssessmentQuestion)
            .filter(models.AssessmentQuestion.section_id == section.id)
            .order_by(models.AssessmentQuestion.question_order)
            .all()
        )
        eligible = [
            question
            for question in questions
            if question.review_status
            == models.AssessmentQuestionReviewStatusEnum.approved
            and question.validation_status
            == models.AssessmentQuestionValidationStatusEnum.valid
            and (
                required_type is None
                or question.question_type == required_type
            )
        ]
        if required_type is not None and not eligible:
            missing.append(section.title)
        snapshot_sections.append(_section_dict(section, eligible))

    if missing:
        raise IncompleteAssessmentError(
            "Cannot assign candidates: every section must contain at least one "
            "approved, valid question. Incomplete section(s): "
            + ", ".join(missing)
        )

    try:
        delivery = adaptive_irt.initialize(snapshot_sections)
    except ValueError as exc:
        raise IncompleteAssessmentError("Invalid adaptive paper. " + (str(exc) if type(exc) is ValueError else "Check the section constraints.")) from exc
    captured_at = now or models.utc_now_naive()
    return {
        **delivery,
        "version": SNAPSHOT_VERSION,
        "assessment_id": assessment.id,
        "captured_at": captured_at.isoformat(),
        "assessment": _assessment_dict(assessment),
        "sections": snapshot_sections,
    }


@dataclass(frozen=True)
class SnapshotQuestion:
    id: int
    question_type: models.AssessmentQuestionTypeEnum | str
    question_text: str
    question_order: int
    rubric: dict | None = None
    options: list[str] | None = None
    correct_index: int | None = None
    marks: int | None = None
    explanation: str | None = None
    title: str | None = None
    category: str | None = None
    difficulty: str | None = None
    input_format: str | None = None
    output_format: str | None = None
    constraints: str | None = None
    sample_cases: list[dict[str, Any]] | None = None
    hidden_cases: list[dict[str, Any]] | None = None
    time_limit_seconds: int | None = None
    supported_languages: list[str] | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SnapshotQuestion":
        return cls(
            id=int(data["id"]),
            question_type=("interview" if data["question_type"] == "interview"
                           else models.AssessmentQuestionTypeEnum(data["question_type"])),
            rubric=data.get("rubric"),
            question_text=data["question_text"],
            question_order=int(data["question_order"]),
            options=data.get("options"),
            correct_index=data.get("correct_index"),
            marks=data.get("marks"),
            explanation=data.get("explanation"),
            title=data.get("title"),
            category=data.get("category"),
            difficulty=data.get("difficulty"),
            input_format=data.get("input_format"),
            output_format=data.get("output_format"),
            constraints=data.get("constraints"),
            sample_cases=data.get("sample_cases"),
            hidden_cases=data.get("hidden_cases"),
            time_limit_seconds=data.get("time_limit_seconds"),
            supported_languages=data.get("supported_languages"),
        )


@dataclass(frozen=True)
class SnapshotSection:
    id: int
    section_type: models.AssessmentSectionTypeEnum
    title: str
    section_order: int
    marks: int | None = None
    settings: dict[str, Any] | None = None
    questions: tuple[SnapshotQuestion, ...] = field(default_factory=tuple)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SnapshotSection":
        return cls(
            id=int(data["id"]),
            section_type=models.AssessmentSectionTypeEnum(data["section_type"]),
            title=data["title"],
            section_order=int(data["section_order"]),
            marks=data.get("marks"),
            settings=data.get("settings"),
            questions=tuple(
                SnapshotQuestion.from_dict(q)
                for q in data.get("questions", [])
            ),
        )


@dataclass(frozen=True)
class SnapshotAssessment:
    id: int
    title: str
    description: str | None = None
    instructions: str | None = None
    assessment_type: models.AssessmentTypeEnum | None = None
    status: models.CompanyAssessmentStatusEnum | None = None
    duration_minutes: int | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SnapshotAssessment":
        assessment_type = data.get("assessment_type")
        status = data.get("status")
        return cls(
            id=int(data["id"]),
            title=data["title"],
            description=data.get("description"),
            instructions=data.get("instructions"),
            assessment_type=(
                models.AssessmentTypeEnum(assessment_type)
                if assessment_type is not None
                else None
            ),
            status=(
                models.CompanyAssessmentStatusEnum(status)
                if status is not None
                else None
            ),
            duration_minutes=data.get("duration_minutes"),
            starts_at=_parse_datetime(data.get("starts_at")),
            ends_at=_parse_datetime(data.get("ends_at")),
        )


def snapshot_sections(snapshot: dict[str, Any] | None) -> list[SnapshotSection] | None:
    if not snapshot:
        return None
    return [
        SnapshotSection.from_dict(adaptive_irt.delivered(snapshot, section))
        for section in snapshot.get("sections", [])
    ]


def snapshot_assessment(
    snapshot: dict[str, Any] | None,
) -> SnapshotAssessment | None:
    if not snapshot:
        return None
    return SnapshotAssessment.from_dict(snapshot.get("assessment", {}))


def find_snapshot_question(
    snapshot: dict[str, Any] | None, question_id: int
) -> SnapshotQuestion | None:
    for section in snapshot_sections(snapshot) or []:
        for question in section.questions:
            if question.id == question_id:
                return question
    return None

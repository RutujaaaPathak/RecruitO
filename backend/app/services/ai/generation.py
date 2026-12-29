"""AI question generation service for RecruitO assessments.

Generates Aptitude MCQs and Technical MCQs using the configured AI provider
(default Ollama), strictly validates outputs against contracts and mathematical
correctness, dedupes using question fingerprinting, and persists approved candidates
as drafts for company review.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Optional, Sequence

from sqlalchemy.orm import Session

from app import models, schemas
from app.config import AISettings, ai_settings
from .fingerprint import (
    compute_question_fingerprint,
    compute_text_hash,
    load_section_fingerprints,
    load_section_records,
    normalize_question_text,
)
from .provider import (
    AIError,
    AIProvider,
    AIQuotaError,
    AIRequestError,
    AIResponseError,
    AIUnavailableError,
    build_ai_provider,
)
from .validation import GeneratedMCQItem, ValidationResult, validate_generated_mcq

logger = logging.getLogger(__name__)

APTITUDE_SYSTEM_PROMPT = """You are a senior assessment author and psychometrician inside RecruitO.
Your task is to generate high-quality multiple-choice questions (MCQs) testing Aptitude across:
- Quantitative Aptitude (arithmetic, percentages, ratios, profit/loss, speed/time, simple interest, algebra)
- Logical Reasoning (number series, patterns, deductions, analogies, syllogisms)
- Verbal Ability (vocabulary, grammar, sentence completion, reading comprehension)

CRITICAL RULES:
1. Every quantitative question MUST be mathematically exact and solvable. Calculations must be 100% accurate.
2. Provide exactly 4 distinct, plausible options.
3. correct_index MUST be the exact 0-based index of the single correct option.
4. explanation MUST be detailed and clearly demonstrate why the correct option is correct.
5. difficulty MUST be one of: "easy", "medium", "hard".
6. topic MUST be non-empty and specify the subject area (e.g. "percentages", "number series").
7. Output ONLY a valid JSON object matching this schema:
{
  "questions": [
    {
      "question_text": "string (>= 10 chars)",
      "options": ["Option 1", "Option 2", "Option 3", "Option 4"],
      "correct_index": 0,
      "explanation": "string (>= 10 chars)",
      "difficulty": "easy" | "medium" | "hard",
      "topic": "string"
    }
  ]
}
"""

TECHNICAL_SYSTEM_PROMPT = """You are a senior technical interviewer and principal engineer inside RecruitO.
Your task is to generate high-quality technical multiple-choice questions (MCQs) testing Software Engineering
and Computer Science skills, covering:
- Programming languages (Python, JavaScript, Java, C++, Go, SQL, etc.)
- Data structures and algorithms (arrays, trees, graphs, sorting, searching, time complexity)
- Database design, indexing, transactions, and SQL queries
- Operating systems, networking, concurrency, protocols (TCP/IP, HTTP), and cloud architecture
- Clean code, object-oriented design, and design patterns

CRITICAL RULES:
1. Questions must be factually and technically accurate. Snippets and code must be valid.
2. Provide exactly 4 distinct, plausible options with realistic distractors (avoid obvious non-answers).
3. correct_index MUST be the exact 0-based index of the single correct option.
4. explanation MUST be thorough, explaining why the correct choice is right and others are wrong.
5. difficulty MUST be one of: "easy", "medium", "hard".
6. topic MUST be non-empty and specify the technical domain (e.g. "python", "sql", "data structures").
7. Output ONLY a valid JSON object matching this schema:
{
  "questions": [
    {
      "question_text": "string (>= 10 chars)",
      "options": ["Option 1", "Option 2", "Option 3", "Option 4"],
      "correct_index": 0,
      "explanation": "string (>= 10 chars)",
      "difficulty": "easy" | "medium" | "hard",
      "topic": "string"
    }
  ]
}
"""


APTITUDE_DEFAULT_TOPICS = ("quantitative", "logical_reasoning", "verbal")
TECHNICAL_DEFAULT_TOPICS = (
    "python",
    "java",
    "c_cpp",
    "dbms_sql",
    "operating_systems",
    "computer_networks",
    "dsa",
    "oop",
    "web_development",
)


@dataclass
class RejectedQuestion:
    """Record of a generated question that failed schema, contract, math, or duplicate validation."""

    raw_data: Any
    errors: list[str]
    fingerprint: Optional[str] = None


@dataclass
class MCQGenerationResponse:
    """Result of generating a batch of MCQs."""

    questions: list[GeneratedMCQItem]
    rejected: list[RejectedQuestion]
    total_requested: int
    total_valid: int
    total_rejected: int
    attempts: int
    provider: str
    model: str
    prompt_version: str
    failure_reason: Optional[str] = None


def _raw_question_label(raw_data: Any) -> str:
    if isinstance(raw_data, dict):
        text = raw_data.get("question_text") or raw_data.get("question")
        if isinstance(text, str) and text.strip():
            return text.strip()[:160]
    return "<invalid question payload>"


def _shortfall_reason(
    valid: int,
    required: int,
    attempts: int,
    rejected: Sequence[RejectedQuestion],
    ai_error: Optional[AIError] = None,
) -> str:
    reason = (
        f"AI generated {valid} valid question(s); {required} required "
        f"after {attempts} generation attempt(s)."
    )
    if ai_error is not None:
        reason += f" Provider error: {ai_error}."
    rejection_reasons = [
        item.errors[0]
        for item in rejected
        if item.errors and isinstance(item.errors[0], str) and item.errors[0]
    ]
    if rejection_reasons:
        reason += " Rejection reasons: " + " | ".join(rejection_reasons[:3])
    return reason + " No assessment was created."


class AssessmentMCQGenerator:
    """Service for generating, validating, and persisting assessment MCQs."""

    def __init__(
        self,
        provider: Optional[AIProvider] = None,
        settings: Optional[AISettings] = None,
    ) -> None:
        self._settings = settings or ai_settings()
        self._provider = provider or build_ai_provider(self._settings)
        self._prompt_version = self._settings.generation_prompt_version

    @property
    def provider(self) -> AIProvider:
        return self._provider

    @property
    def settings(self) -> AISettings:
        return self._settings

    def _build_messages(
        self,
        section_type: str,
        count: int,
        topics: Sequence[str],
        difficulty_mix: dict[str, float],
        *,
        feedback: Optional[str] = None,
    ) -> list[dict[str, str]]:
        is_aptitude = section_type.lower() in {"aptitude", "quantitative", "reasoning"}
        system_prompt = (
            APTITUDE_SYSTEM_PROMPT if is_aptitude else TECHNICAL_SYSTEM_PROMPT
        )
        default_topics = (
            APTITUDE_DEFAULT_TOPICS if is_aptitude else TECHNICAL_DEFAULT_TOPICS
        )
        resolved_topics = list(topics or default_topics)

        diff_summary = ", ".join(f"{k}: {v:.0%}" for k, v in difficulty_mix.items())
        topics_str = ", ".join(resolved_topics)

        user_content = (
            f"Generate exactly {count} multiple choice questions.\n"
            f"Target Section: {section_type.upper()}\n"
            f"Target Topics (rotate in this order): {topics_str}\n"
            f"Difficulty Distribution: {diff_summary}\n\n"
            "Rotate across the target topics in the order shown and reuse a topic only "
            "after covering the others.\n"
            "Ensure all 4 options for each question are unique, distinct, and unambiguous.\n"
            "For quantitative questions, verify the exact number before writing it.\n"
            "Keep each explanation to one or two short sentences (at least 10 characters).\n"
            "Return only valid JSON containing the 'questions' array with exactly the requested number of items."
        )

        if feedback:
            user_content += f"\n\nIMPORTANT PREVIOUS GENERATION FEEDBACK:\n{feedback}\nDo not repeat the rejected questions or invalid answers."

        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ]

    def generate_mcqs(
        self,
        section_type: str,
        count: int,
        topics: Optional[Sequence[str]] = None,
        difficulty_mix: Optional[dict[str, float]] = None,
        *,
        existing_fingerprints: Optional[set[str]] = None,
        existing_text_hashes: Optional[set[str]] = None,
        existing_normalized_texts: Optional[list[str]] = None,
        existing_question_records: Optional[Sequence[tuple[str, Sequence[str]]]] = None,
        max_retries: Optional[int] = None,
        progress_callback: Optional[Callable[[str], None]] = None,
    ) -> MCQGenerationResponse:
        """Generate, validate, and deduplicate a target count of MCQs.
        
        If some questions in a generation pass fail validation or duplicate checks,
        the generator retries up to the configured retry limit to fulfill the
        requested question count.
        """
        if count <= 0:
            return MCQGenerationResponse(
                questions=[],
                rejected=[],
                total_requested=0,
                total_valid=0,
                total_rejected=0,
                attempts=0,
                provider=self._provider.provider_name,
                model=self._provider.model,
                prompt_version=self._prompt_version,
            )

        resolved_topics = list(topics or [])
        resolved_diff = difficulty_mix or {"easy": 0.3, "medium": 0.5, "hard": 0.2}
        retries = (
            max(0, max_retries)
            if max_retries is not None
            else max(0, self._settings.generation_retry_limit)
        )
        batching = bool(
            self._settings.generation_batching_enabled
            and self._settings.generation_batch_size > 0
        )
        batch_size = max(1, self._settings.generation_batch_size) if batching else count
        batch_count = (count + batch_size - 1) // batch_size
        max_attempts = retries + 1 + (batch_count - 1 if batching else 0)

        preload = getattr(self._provider, "preload", None)
        if callable(preload):
            preload()

        known_fingerprints: set[str] = set(existing_fingerprints or ())
        known_text_hashes: set[str] = set(existing_text_hashes or ())
        known_norm_texts: list[str] = list(existing_normalized_texts or [])
        known_records: list[tuple[str, Sequence[str]]] = list(
            existing_question_records or []
        )

        valid_items: list[GeneratedMCQItem] = []
        rejected_items: list[RejectedQuestion] = []

        attempts = 0
        feedback: Optional[str] = None
        last_ai_error: Optional[AIError] = None

        while len(valid_items) < count and attempts < max_attempts:
            attempts += 1
            needed = count - len(valid_items)
            request_count = min(needed, batch_size)

            logger.info(
                "AI MCQ generation attempt=%d/%d section=%s requested=%d missing=%d batch_size=%d provider=%s model=%s",
                attempts,
                max_attempts,
                section_type,
                request_count,
                needed,
                batch_size,
                self._provider.provider_name,
                self._provider.model,
            )

            messages = self._build_messages(
                section_type=section_type,
                count=request_count,
                topics=resolved_topics,
                difficulty_mix=resolved_diff,
                feedback=feedback,
            )

            if progress_callback is not None:
                progress_callback("generating")

            try:
                data = self._provider.generate_json(
                    messages,
                    temperature=0.2,
                    max_tokens=self._settings.generation_max_tokens,
                )
            except AIError as exc:
                logger.warning(
                    "AI generation request failed attempt=%d/%d section=%s requested=%d error=%s",
                    attempts,
                    max_attempts,
                    section_type,
                    request_count,
                    exc,
                )
                last_ai_error = exc
                if isinstance(exc, AIQuotaError) or attempts >= max_attempts:
                    break
                feedback = (
                    f"Previous generation call failed with: {exc}. "
                    "Return only valid JSON matching the required schema."
                )
                continue

            raw_questions = data.get("questions")
            if not isinstance(raw_questions, list):
                logger.warning(
                    "AI provider response missing 'questions' list attempt=%d/%d section=%s keys=%s",
                    attempts,
                    max_attempts,
                    section_type,
                    list(data.keys()) if isinstance(data, dict) else [],
                )
                feedback = (
                    "Response was missing the 'questions' array. "
                    "Output {\"questions\": [...]} with exactly the requested number of items."
                )
                continue

            if progress_callback is not None:
                progress_callback("validating")

            new_valid_this_pass = 0
            pass_rejections: list[str] = []

            for raw_q in raw_questions:
                if len(valid_items) >= count:
                    break

                val_res: ValidationResult = validate_generated_mcq(
                    raw_q,
                    existing_fingerprints=known_fingerprints,
                    existing_text_hashes=known_text_hashes,
                    existing_normalized_texts=known_norm_texts,
                    existing_question_records=known_records,
                    verify_math=True,
                )

                if val_res.is_valid and val_res.validated_item is not None:
                    valid_items.append(val_res.validated_item)
                    new_valid_this_pass += 1
                    if val_res.fingerprint:
                        known_fingerprints.add(val_res.fingerprint)
                    if val_res.text_hash:
                        known_text_hashes.add(val_res.text_hash)
                    norm_text = normalize_question_text(val_res.validated_item.question_text)
                    if norm_text:
                        known_norm_texts.append(norm_text)
                        known_records.append((norm_text, val_res.validated_item.options))
                else:
                    question_label = _raw_question_label(raw_q)
                    reason_text = " | ".join(val_res.errors) or "validation failed"
                    pass_rejections.append(f"{question_label}: {reason_text}")
                    rejected_items.append(
                        RejectedQuestion(
                            raw_data=raw_q,
                            errors=val_res.errors or [reason_text],
                            fingerprint=val_res.fingerprint,
                        )
                    )
                    logger.warning(
                        "AI MCQ rejection attempt=%d/%d section=%s requested=%d reason=%s question=%r",
                        attempts,
                        max_attempts,
                        section_type,
                        request_count,
                        reason_text,
                        question_label,
                    )

            if len(valid_items) < count:
                still_needed = count - len(valid_items)
                if not pass_rejections and len(raw_questions) >= request_count:
                    feedback = None
                elif pass_rejections:
                    feedback = (
                        f"Previous attempt produced {new_valid_this_pass} usable question(s) "
                        f"from {len(raw_questions)} returned; {still_needed} still needed.\n"
                        "Rejected questions and reasons (do not repeat them):\n"
                        + "\n".join(f"- {line}" for line in pass_rejections[:5])
                        + f"\nGenerate exactly {still_needed} fresh, distinct, valid questions."
                    )
                else:
                    feedback = (
                        f"Previous attempt produced {new_valid_this_pass} usable question(s) "
                        f"from {len(raw_questions)} returned; {still_needed} still needed.\n"
                        f"Generate exactly {still_needed} fresh, distinct, valid questions."
                    )

        failure_reason: Optional[str] = None
        if len(valid_items) < count:
            failure_reason = _shortfall_reason(
                len(valid_items), count, attempts, rejected_items, last_ai_error
            )

        if not valid_items and last_ai_error is not None:
            raise type(last_ai_error)(failure_reason or str(last_ai_error)) from last_ai_error

        return MCQGenerationResponse(
            questions=valid_items,
            rejected=rejected_items,
            total_requested=count,
            total_valid=len(valid_items),
            total_rejected=len(rejected_items),
            attempts=attempts,
            provider=self._provider.provider_name,
            model=self._provider.model,
            prompt_version=self._prompt_version,
            failure_reason=failure_reason,
        )

    def persist_questions_as_drafts(
        self,
        db: Session,
        section_id: int,
        questions: Sequence[GeneratedMCQItem],
        *,
        marks_per_question: int = 1,
        job_id: Optional[int] = None,
        model: Optional[str] = None,
        prompt_version: Optional[str] = None,
    ) -> list[models.AssessmentQuestion]:
        """Store validated questions in the database as DRAFTS pending company approval.
        
        Invariants:
          - source is AI
          - review_status is DRAFT (never approved automatically)
          - validation_status is VALID
          - content_hash is persisted for future duplicate detection
          - question_order is strictly sequential and non-colliding
        """
        if not questions:
            return []

        section = db.get(models.AssessmentSection, section_id)
        if section is None:
            raise ValueError(f"AssessmentSection with id {section_id} not found")

        # Determine next available question_order in this section
        existing_orders = [
            q.question_order
            for q in (
                db.query(models.AssessmentQuestion.question_order)
                .filter(models.AssessmentQuestion.section_id == section_id)
                .all()
            )
        ]
        next_order = (max(existing_orders) + 1) if existing_orders else 1

        persisted: list[models.AssessmentQuestion] = []
        now = datetime.utcnow()
        active_model = model or self._provider.model
        active_pv = prompt_version or self._prompt_version

        for q in questions:
            fingerprint = compute_question_fingerprint(q.question_text, q.options)

            question_row = models.AssessmentQuestion(
                section_id=section_id,
                question_type=models.AssessmentQuestionTypeEnum.mcq,
                question_text=q.question_text,
                question_order=next_order,
                options=q.options,
                correct_index=q.correct_index,
                marks=marks_per_question,
                explanation=q.explanation,
                difficulty=q.difficulty,
                category=q.topic,
                # Provenance & review gating
                source=models.AssessmentQuestionSourceEnum.ai,
                generation_job_id=job_id,
                content_hash=fingerprint,
                validation_status=models.AssessmentQuestionValidationStatusEnum.valid,
                validation_notes={
                    "topic": q.topic,
                    "difficulty": q.difficulty,
                    "generated_at": now.isoformat(),
                },
                review_status=models.AssessmentQuestionReviewStatusEnum.draft,
                reviewed_by=None,
                reviewed_at=None,
                model_used=active_model,
                prompt_version=active_pv,
                generated_at=now,
            )
            db.add(question_row)
            persisted.append(question_row)
            next_order += 1

        db.flush()
        return persisted


def generate_aptitude_mcqs(
    count: int = 5,
    topics: Optional[Sequence[str]] = None,
    difficulty_mix: Optional[dict[str, float]] = None,
    *,
    provider: Optional[AIProvider] = None,
    settings: Optional[AISettings] = None,
    existing_fingerprints: Optional[set[str]] = None,
) -> MCQGenerationResponse:
    """Convenience helper to generate Aptitude MCQs."""
    generator = AssessmentMCQGenerator(provider=provider, settings=settings)
    return generator.generate_mcqs(
        section_type="aptitude",
        count=count,
        topics=topics or ["quantitative", "logical_reasoning", "verbal"],
        difficulty_mix=difficulty_mix,
        existing_fingerprints=existing_fingerprints,
    )


def generate_technical_mcqs(
    count: int = 5,
    topics: Optional[Sequence[str]] = None,
    difficulty_mix: Optional[dict[str, float]] = None,
    *,
    provider: Optional[AIProvider] = None,
    settings: Optional[AISettings] = None,
    existing_fingerprints: Optional[set[str]] = None,
) -> MCQGenerationResponse:
    """Convenience helper to generate Technical MCQs."""
    generator = AssessmentMCQGenerator(provider=provider, settings=settings)
    return generator.generate_mcqs(
        section_type="technical",
        count=count,
        topics=topics or list(TECHNICAL_DEFAULT_TOPICS),
        difficulty_mix=difficulty_mix,
        existing_fingerprints=existing_fingerprints,
    )


def generate_section_mcqs(
    db: Session,
    section: models.AssessmentSection,
    config: schemas.AssessmentGenerationConfig,
    *,
    job_id: Optional[int] = None,
    provider: Optional[AIProvider] = None,
    settings: Optional[AISettings] = None,
) -> MCQGenerationResponse:
    """Generate, validate, deduplicate against existing section questions,
    and persist new draft questions into an assessment section.
    """
    section_type_str = section.section_type.value
    fps, ths, norm_texts = load_section_fingerprints(db, section.id)
    records = load_section_records(db, section.id)

    generator = AssessmentMCQGenerator(provider=provider, settings=settings)
    response = generator.generate_mcqs(
        section_type=section_type_str,
        count=config.question_count,
        topics=config.topics,
        difficulty_mix=config.difficulty_mix,
        existing_fingerprints=fps,
        existing_text_hashes=ths,
        existing_normalized_texts=norm_texts,
        existing_question_records=records,
    )

    if response.questions:
        generator.persist_questions_as_drafts(
            db=db,
            section_id=section.id,
            questions=response.questions,
            marks_per_question=config.marks_per_question,
            job_id=job_id,
        )

    return response

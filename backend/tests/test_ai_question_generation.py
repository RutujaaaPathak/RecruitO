"""Comprehensive hermetic tests for Phase 3 AI question generation, validation,
mathematical verification, and duplicate detection.
"""

import ast
import json
import logging
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import models, schemas
from app.config import AISettings
from app.services.ai import (
    AIHealth,
    AIProvider,
    AIRequestError,
    AIResponseError,
    AIUnavailableError,
    AssessmentMCQGenerator,
    DuplicateCheckResult,
    GeneratedMCQItem,
    MathVerificationResult,
    MCQGenerationResponse,
    ValidationResult,
    check_explanation_consistency,
    compute_question_fingerprint,
    compute_speed_distance_time_candidates,
    compute_text_hash,
    detect_speed_distance_time_unit,
    extract_derived_result_from_explanation,
    extract_numeric_value,
    generate_aptitude_mcqs,
    generate_section_mcqs,
    generate_technical_mcqs,
    is_duplicate_question,
    load_section_fingerprints,
    load_section_records,
    normalize_option_text,
    normalize_question_text,
    safe_eval_ast,
    solve_deterministic_math,
    validate_generated_mcq,
    verify_math_question,
)


# ---------------------------------------------------------------------------
# Test Fixtures & Mocks
# ---------------------------------------------------------------------------

class MockAIProvider(AIProvider):
    """Hermetic in-memory AI provider returning scripted or dynamic JSON responses."""

    def __init__(
        self,
        responses: Sequence[dict[str, Any] | Exception] | None = None,
        model_name: str = "qwen2.5:7b",
    ) -> None:
        self._responses = list(responses or [])
        self._model_name = model_name
        self.call_count = 0
        self.captured_messages: list[Sequence[Mapping[str, str]]] = []

    @property
    def provider_name(self) -> str:
        return "mock_ai"

    @property
    def model(self) -> str:
        return self._model_name

    def generate_json(
        self,
        messages: Sequence[Mapping[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        self.captured_messages.append(messages)
        self.call_count += 1
        if not self._responses:
            raise AIResponseError("No mock responses remaining")
        resp = self._responses.pop(0)
        if isinstance(resp, Exception):
            raise resp
        return resp

    def generate_text(
        self,
        messages: Sequence[Mapping[str, str]],
        *,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> str:
        data = self.generate_json(messages, temperature=temperature, max_tokens=max_tokens)
        return json.dumps(data)

    def health(self) -> AIHealth:
        return AIHealth(
            provider=self.provider_name,
            model=self._model_name,
            available=True,
            model_available=True,
        )

    def close(self) -> None:
        pass


@pytest.fixture
def db():
    """Hermetic SQLite in-memory database with foreign keys enabled."""
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _record):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    tables = [
        models.User.__table__,
        models.Company.__table__,
        models.Assessment.__table__,
        models.AssessmentSection.__table__,
        models.AssessmentGenerationJob.__table__,
        models.AssessmentQuestion.__table__,
    ]
    models.Base.metadata.create_all(engine, tables=tables)
    session = Session(engine)
    yield session
    session.close()
    engine.dispose()


def _seed_assessment(db: Session, section_type=models.AssessmentSectionTypeEnum.technical):
    user = models.User(
        id=1,
        name="Recruiter",
        email="recruiter@example.com",
        password="hashed",
        role=models.RoleEnum.company,
    )
    db.add(user)
    db.flush()
    company = models.Company(id=1, user_id=user.id, name="TechCorp")
    db.add(company)
    db.flush()
    assessment = models.Assessment(id=1, company_id=company.id, title="Backend Engineering")
    db.add(assessment)
    db.flush()
    section = models.AssessmentSection(
        id=1,
        assessment_id=assessment.id,
        section_type=section_type,
        title="Technical Section",
        section_order=1,
    )
    db.add(section)
    db.flush()
    return user, company, assessment, section


# ---------------------------------------------------------------------------
# 1. Mathematical Answer Verification Tests
# ---------------------------------------------------------------------------

def test_safe_eval_ast_valid_and_bounds():
    assert safe_eval_ast(compile("2 + 3 * 4", "<str>", "eval", ast.PyCF_ONLY_AST)) == 14.0
    assert safe_eval_ast(compile("(10 - 2) / 4", "<str>", "eval", ast.PyCF_ONLY_AST)) == 2.0
    assert safe_eval_ast(compile("2 ** 8", "<str>", "eval", ast.PyCF_ONLY_AST)) == 256.0
    assert safe_eval_ast(compile("17 % 5", "<str>", "eval", ast.PyCF_ONLY_AST)) == 2.0

    with pytest.raises(ZeroDivisionError):
        safe_eval_ast(compile("10 / 0", "<str>", "eval", ast.PyCF_ONLY_AST))

    with pytest.raises(ValueError):
        safe_eval_ast(compile("2 ** 100", "<str>", "eval", ast.PyCF_ONLY_AST))


def test_extract_numeric_value_various_formats():
    assert extract_numeric_value("42") == 42.0
    assert extract_numeric_value("$120.50") == 120.50
    assert extract_numeric_value("25%") == 25.0
    assert extract_numeric_value("x = 5") == 5.0
    assert extract_numeric_value("Option B: 36 km/h") == 36.0
    assert extract_numeric_value("-14") == -14.0
    assert extract_numeric_value("3/4") == 0.75
    assert extract_numeric_value("Invalid non-number") is None


def test_verify_math_question_arithmetic_success():
    q = "What is the value of 15 * 4 + 10?"
    options = ["60", "70", "80", "90"]
    # 15 * 4 + 10 = 70 (index 1)
    res = verify_math_question(q, options, correct_index=1)
    assert res.verifiable is True
    assert res.is_correct is True
    assert res.computed_value == 70.0
    assert res.expected_index == 1


def test_verify_math_question_arithmetic_wrong_answer_rejected():
    q = "What is the value of 15 * 4 + 10?"
    options = ["60", "70", "80", "90"]
    # LLM says index 0 ("60"), but the math says 70 (index 1)
    res = verify_math_question(q, options, correct_index=0)
    assert res.verifiable is True
    assert res.is_correct is False
    assert res.computed_value == 70.0
    assert res.expected_index == 1
    assert "LLM indicated options[0]" in res.reason


def test_verify_math_question_percentage():
    q = "What is 15% of 240?"
    options = ["30", "36", "40", "45"]
    # 0.15 * 240 = 36.0 (index 1)
    res = verify_math_question(q, options, correct_index=1)
    assert res.verifiable is True
    assert res.is_correct is True
    assert res.computed_value == 36.0


def test_verify_math_question_profit_loss():
    q = "A shopkeeper bought an article for $200 and sold it for $250. What is the profit percentage?"
    options = ["20%", "25%", "30%", "50%"]
    # ((250 - 200) / 200) * 100 = 25% (index 1)
    res = verify_math_question(q, options, correct_index=1)
    assert res.verifiable is True
    assert res.is_correct is True
    assert res.computed_value == 25.0


def test_verify_math_question_speed_distance_time():
    q = "A train travels at 60 km/h for 2.5 hours. What is the distance covered?"
    options = ["120 km", "140 km", "150 km", "160 km"]
    # 60 * 2.5 = 150 km (index 2)
    res = verify_math_question(q, options, correct_index=2)
    assert res.verifiable is True
    assert res.is_correct is True
    assert res.computed_value == 150.0


def test_verify_math_question_simple_interest():
    q = "Calculate the simple interest on a principal of $5000 at 8% per annum for 3 years."
    options = ["$1000", "$1200", "$1500", "$1600"]
    # (5000 * 8 * 3) / 100 = 1200 (index 1)
    res = verify_math_question(q, options, correct_index=1)
    assert res.verifiable is True
    assert res.is_correct is True
    assert res.computed_value == 1200.0


def test_verify_math_question_linear_equation():
    q = "Solve for x: 3x + 6 = 21"
    options = ["x = 3", "x = 5", "x = 7", "x = 9"]
    # 3x = 15 -> x = 5 (index 1)
    res = verify_math_question(q, options, correct_index=1)
    assert res.verifiable is True
    assert res.is_correct is True
    assert res.computed_value == 5.0


def test_verify_math_question_cs_conversion():
    q = "Convert binary 1010 to decimal."
    options = ["8", "10", "12", "14"]
    res = verify_math_question(q, options, correct_index=1)
    assert res.verifiable is True
    assert res.is_correct is True
    assert res.computed_value == 10.0


def test_verify_math_question_ambiguous_distractors_rejected():
    q = "What is 10 + 10?"
    options = ["20", "20.0", "30", "40"]
    # Both option 0 and 1 evaluate to 20!
    res = verify_math_question(q, options, correct_index=0)
    assert res.verifiable is True
    assert res.is_correct is False
    assert "ambiguous distractors" in res.reason


def test_verify_math_question_non_math_question_passes():
    q = "Which of the following keywords is used to define a function in Python?"
    options = ["func", "def", "function", "lambda"]
    res = verify_math_question(q, options, correct_index=1)
    assert res.verifiable is False
    assert res.is_correct is True  # Non-math questions are not rejected by math verifier


# ---------------------------------------------------------------------------
# 2. Question Fingerprinting & Duplicate Detection Tests
# ---------------------------------------------------------------------------

def test_normalize_question_and_option_text():
    assert normalize_question_text("1. What is Python?") == "what is python"
    assert normalize_question_text("Q2: Which HTTP status code means Not Found???") == "which http status code means not found"
    assert normalize_option_text("A) 404 Not Found") == "404 not found"
    assert normalize_option_text("(B) 200 OK.") == "200 ok"


def test_compute_fingerprint_invariance_to_option_ordering():
    q1 = "What is the capital of France?"
    opts1 = ["Paris", "London", "Berlin", "Madrid"]

    q2 = "1. What is the capital of France?"
    opts2 = ["Madrid", "Berlin", "Paris", "London"]

    fp1 = compute_question_fingerprint(q1, opts1)
    fp2 = compute_question_fingerprint(q2, opts2)

    assert len(fp1) == 64
    assert fp1 == fp2  # Identical fingerprint despite prefix and shuffled options!


def test_duplicate_detection_exact_and_fuzzy():
    q = "Which data structure uses LIFO ordering?"
    opts = ["Queue", "Stack", "Array", "Linked List"]
    fp = compute_question_fingerprint(q, opts)
    th = compute_text_hash(q)
    norm = normalize_question_text(q)

    existing_fps = {fp}
    existing_ths = {th}
    existing_norms = [norm]

    # Exact duplicate
    res_exact = is_duplicate_question(
        q, opts, existing_fingerprints=existing_fps
    )
    assert res_exact.is_duplicate is True
    assert "Exact duplicate" in res_exact.reason

    # Identical question text with different options
    res_text = is_duplicate_question(
        q, ["Option A", "Option B", "Option C", "Option D"],
        existing_fingerprints=set(),
        existing_text_hashes=existing_ths,
    )
    assert res_text.is_duplicate is True
    assert "identical question text" in res_text.reason

    # Near duplicate (> 88% similarity)
    near_q = "Which data structure uses the LIFO ordering?"
    res_fuzzy = is_duplicate_question(
        near_q, ["A", "B", "C", "D"],
        existing_fingerprints=set(),
        existing_text_hashes=set(),
        existing_normalized_texts=existing_norms,
    )
    assert res_fuzzy.is_duplicate is True
    assert "Near duplicate" in res_fuzzy.reason

    # Distinct question
    distinct_q = "What is the time complexity of quicksort in the worst case?"
    res_distinct = is_duplicate_question(
        distinct_q, ["O(n)", "O(n log n)", "O(n^2)", "O(1)"],
        existing_fingerprints=existing_fps,
        existing_text_hashes=existing_ths,
        existing_normalized_texts=existing_norms,
    )
    assert res_distinct.is_duplicate is False


def test_load_section_fingerprints(db: Session):
    _, _, _, section = _seed_assessment(db)
    q1 = models.AssessmentQuestion(
        section_id=section.id,
        question_type=models.AssessmentQuestionTypeEnum.mcq,
        question_text="What is 2 + 2?",
        question_order=1,
        options=["3", "4", "5", "6"],
        correct_index=1,
        content_hash="f" * 64,
    )
    db.add(q1)
    db.flush()

    fps, ths, norms = load_section_fingerprints(db, section.id)
    assert "f" * 64 in fps
    assert compute_text_hash("What is 2 + 2?") in ths
    assert "what is 2 + 2" in norms


# ---------------------------------------------------------------------------
# 3. Strict Schema and Contract Validation Tests
# ---------------------------------------------------------------------------

def test_validate_generated_mcq_valid():
    raw = {
        "question_text": "What is the time complexity of searching in a balanced BST?",
        "options": ["O(1)", "O(log n)", "O(n)", "O(n^2)"],
        "correct_index": 1,
        "explanation": "Searching in a balanced Binary Search Tree takes logarithmic time O(log n).",
        "difficulty": "medium",
        "topic": "data structures",
    }
    res = validate_generated_mcq(raw)
    assert res.is_valid is True
    assert res.fingerprint is not None
    assert len(res.errors) == 0
    assert res.validated_item.topic == "data structures"


def test_validate_generated_mcq_invalid_options_duplicate():
    raw = {
        "question_text": "Which of the following is an immutable sequence in Python?",
        "options": ["list", "tuple", "set", "Tuple"],  # duplicate "tuple" / "Tuple"
        "correct_index": 1,
        "explanation": "Tuples are immutable in Python.",
        "difficulty": "easy",
        "topic": "python",
    }
    res = validate_generated_mcq(raw)
    assert res.is_valid is False
    assert any("duplicate option" in err for err in res.errors)


def test_validate_generated_mcq_out_of_bounds_correct_index():
    raw = {
        "question_text": "Which HTTP method is idempotent?",
        "options": ["GET", "POST"],
        "correct_index": 5,  # Out of range!
        "explanation": "GET is an idempotent HTTP method.",
        "difficulty": "medium",
        "topic": "networking",
    }
    res = validate_generated_mcq(raw)
    assert res.is_valid is False
    assert any("correct_index" in err for err in res.errors)


def test_validate_generated_mcq_fewer_than_two_options():
    raw = {
        "question_text": "What does SQL stand for?",
        "options": ["Structured Query Language"],
        "correct_index": 0,
        "explanation": "SQL stands for Structured Query Language.",
        "difficulty": "easy",
        "topic": "databases",
    }
    res = validate_generated_mcq(raw)
    assert res.is_valid is False


def test_validate_generated_mcq_placeholder_text_rejected():
    raw = {
        "question_text": "Lorem ipsum dolor sit amet, consectetur adipiscing elit.",
        "options": ["A", "B", "C", "D"],
        "correct_index": 0,
        "explanation": "This is a dummy placeholder question.",
        "difficulty": "easy",
        "topic": "placeholder",
    }
    res = validate_generated_mcq(raw)
    assert res.is_valid is False
    assert any("placeholder" in err for err in res.errors)


def test_validate_generated_mcq_invalid_difficulty():
    raw = {
        "question_text": "What is the capital of France?",
        "options": ["Paris", "London", "Berlin", "Rome"],
        "correct_index": 0,
        "explanation": "Paris is the capital of France.",
        "difficulty": "super-hard",  # Invalid!
        "topic": "geography",
    }
    res = validate_generated_mcq(raw)
    assert res.is_valid is False
    assert any("difficulty" in err for err in res.errors)


def test_validate_generated_mcq_math_verification_rejection():
    raw = {
        "question_text": "Calculate the simple interest on a principal of $1000 at 5% for 2 years.",
        "options": ["$50", "$100", "$150", "$200"],
        "correct_index": 0,  # 1000 * 0.05 * 2 = 100, which is index 1! LLM picked index 0 ($50)
        "explanation": "Simple interest is calculated as (P * R * T) / 100.",
        "difficulty": "easy",
        "topic": "simple interest",
    }
    res = validate_generated_mcq(raw)
    assert res.is_valid is False
    assert any("Mathematical verification failed" in err for err in res.errors)


# ---------------------------------------------------------------------------
# 4. AssessmentMCQGenerator Service Tests (Aptitude & Technical)
# ---------------------------------------------------------------------------

def test_generate_technical_mcqs_success():
    mock_payload = {
        "questions": [
            {
                "question_text": "What is the primary function of an index in a relational database?",
                "options": [
                    "To enforce foreign key constraints",
                    "To speed up data retrieval operations",
                    "To encrypt stored sensitive records",
                    "To automatically create table backups",
                ],
                "correct_index": 1,
                "explanation": "Indexes in relational databases provide fast lookup paths, speeding up SELECT queries.",
                "difficulty": "medium",
                "topic": "databases",
            },
            {
                "question_text": "In Python, which built-in function returns the memory address of an object?",
                "options": ["id()", "hash()", "type()", "ref()"],
                "correct_index": 0,
                "explanation": "The id() function returns the unique identity (memory address in CPython) of an object.",
                "difficulty": "easy",
                "topic": "python",
            },
        ]
    }
    provider = MockAIProvider(responses=[mock_payload])
    response = generate_technical_mcqs(
        count=2,
        topics=["databases", "python"],
        provider=provider,
    )

    assert response.total_requested == 2
    assert response.total_valid == 2
    assert response.total_rejected == 0
    assert len(response.questions) == 2
    assert response.questions[0].topic == "databases"
    assert response.questions[1].topic == "python"
    assert provider.call_count == 1


def test_generate_aptitude_mcqs_with_math_verification():
    mock_payload = {
        "questions": [
            {
                "question_text": "What is 20 percent of 350?",
                "options": ["50", "60", "70", "80"],
                "correct_index": 2,  # 0.20 * 350 = 70
                "explanation": "20% of 350 = (20 / 100) * 350 = 70.",
                "difficulty": "easy",
                "topic": "percentages",
            },
            {
                "question_text": "Find the next word analogical pair: Ocean is to Water as Forest is to:",
                "options": ["Trees", "Animals", "Rain", "Sand"],
                "correct_index": 0,
                "explanation": "An ocean is primarily composed of water, as a forest is composed of trees.",
                "difficulty": "easy",
                "topic": "logical_reasoning",
            },
        ]
    }
    provider = MockAIProvider(responses=[mock_payload])
    response = generate_aptitude_mcqs(
        count=2,
        topics=["quantitative", "logical_reasoning"],
        provider=provider,
    )

    assert response.total_valid == 2
    assert len(response.questions) == 2
    assert response.questions[0].correct_index == 2


def test_generator_rejects_malformed_and_retries_to_meet_count():
    # Pass 1: returns 1 valid, 1 with bad math, 1 with duplicate options
    pass1 = {
        "questions": [
            {
                "question_text": "What is 10 * 5 + 2?",
                "options": ["50", "52", "54", "56"],
                "correct_index": 1,  # 52 -> Valid!
                "explanation": "10 * 5 = 50, + 2 = 52.",
                "difficulty": "easy",
                "topic": "arithmetic",
            },
            {
                "question_text": "What is 10 * 5 + 2?",
                "options": ["50", "52", "54", "56"],
                "correct_index": 0,  # Math mismatch (says 50) -> Rejected!
                "explanation": "Math mistake.",
                "difficulty": "easy",
                "topic": "arithmetic",
            },
            {
                "question_text": "Which collection is unordered in Python?",
                "options": ["set", "list", "set", "tuple"],  # duplicate "set" -> Rejected!
                "correct_index": 0,
                "explanation": "Sets are unordered collections in Python.",
                "difficulty": "medium",
                "topic": "python",
            },
        ]
    }

    # Pass 2 (retry): returns 1 fresh valid question to satisfy target count = 2
    pass2 = {
        "questions": [
            {
                "question_text": "Which SQL keyword is used to sort the result-set?",
                "options": ["ORDER BY", "SORT BY", "GROUP BY", "ALIGN BY"],
                "correct_index": 0,
                "explanation": "The ORDER BY keyword sorts records in ascending or descending order.",
                "difficulty": "easy",
                "topic": "sql",
            }
        ]
    }

    provider = MockAIProvider(responses=[pass1, pass2])
    generator = AssessmentMCQGenerator(provider=provider, settings=AISettings(generation_retry_limit=2))
    response = generator.generate_mcqs(section_type="technical", count=2)

    assert response.total_requested == 2
    assert response.total_valid == 2
    assert response.total_rejected == 2
    assert response.attempts == 2
    assert provider.call_count == 2
    assert len(response.questions) == 2
    assert len(response.rejected) == 2
    # Verify rejection errors are captured
    assert any("Mathematical verification failed" in err for err in response.rejected[0].errors)
    assert any("duplicate option" in err for err in response.rejected[1].errors)


def test_generator_in_batch_duplicate_rejected():
    # Model generates the exact same question twice in one batch
    identical_item = {
        "question_text": "What is the time complexity of accessing an element in an array by index?",
        "options": ["O(1)", "O(log n)", "O(n)", "O(n^2)"],
        "correct_index": 0,
        "explanation": "Array indexing is constant time O(1) via pointer arithmetic.",
        "difficulty": "easy",
        "topic": "data structures",
    }
    payload = {"questions": [identical_item, identical_item]}

    provider = MockAIProvider(responses=[payload])
    generator = AssessmentMCQGenerator(provider=provider, settings=AISettings(generation_retry_limit=0))
    response = generator.generate_mcqs(section_type="technical", count=2)

    # First item accepted, second duplicate rejected
    assert response.total_valid == 1
    assert response.total_rejected == 1
    assert "Duplicate question detected" in response.rejected[0].errors[0]


def test_generator_provider_failure_and_retry():
    # First call raises AIUnavailableError, second call succeeds
    valid_payload = {
        "questions": [
            {
                "question_text": "Which protocol operates at the Transport layer of the OSI model?",
                "options": ["TCP", "IP", "HTTP", "Ethernet"],
                "correct_index": 0,
                "explanation": "TCP is a Transport Layer protocol.",
                "difficulty": "medium",
                "topic": "networking",
            }
        ]
    }
    provider = MockAIProvider(responses=[AIUnavailableError("Connection refused"), valid_payload])
    generator = AssessmentMCQGenerator(provider=provider, settings=AISettings(generation_retry_limit=2))
    response = generator.generate_mcqs(section_type="technical", count=1)

    assert response.total_valid == 1
    assert response.attempts == 2
    assert provider.call_count == 2


_VALID_CONCEPTS = (
    "closures",
    "decorators",
    "generators",
    "comprehensions",
    "iterators",
    "inheritance",
    "polymorphism",
    "encapsulation",
    "abstraction",
    "interfaces",
    "indexing",
    "transactions",
    "normalization",
    "concurrency",
    "synchronization",
    "caching",
    "load balancing",
    "message queues",
    "hashing",
    "sorting",
)


def _valid_question(index: int) -> dict[str, Any]:
    concept = _VALID_CONCEPTS[index % len(_VALID_CONCEPTS)]
    return {
        "question_text": f"Which software engineering concept best describes the role of {concept} in application design?",
        "options": [
            f"It defines a standard approach for {concept}",
            f"It permanently disables {concept}",
            f"It removes all need for {concept}",
            f"It randomizes the outcome of {concept}",
        ],
        "correct_index": 0,
        "explanation": f"Option A is correct because it describes the standard purpose of {concept} in application design.",
        "difficulty": ("easy", "medium", "hard")[index % 3],
        "topic": concept,
    }


def _invalid_math_question() -> dict[str, Any]:
    return {
        "question_text": "What is 15 + 7?",
        "options": ["20", "22", "24", "12"],
        "correct_index": 0,
        "explanation": "Option A is correct because 15 + 7 equals 20.",
        "difficulty": "easy",
        "topic": "arithmetic",
    }


@pytest.mark.parametrize("section_type", ["aptitude", "technical"])
@pytest.mark.parametrize("count", [5, 10, 20])
def test_generator_requests_exact_count_for_5_10_20(section_type, count):
    payload = {"questions": [_valid_question(index) for index in range(count)]}
    provider = MockAIProvider(responses=[payload])
    generator = AssessmentMCQGenerator(
        provider=provider, settings=AISettings(generation_retry_limit=0)
    )

    response = generator.generate_mcqs(section_type=section_type, count=count)

    assert response.total_valid == count
    assert response.total_requested == count
    assert response.attempts == 1
    assert len(response.questions) == count
    assert f"Generate exactly {count} multiple choice questions" in provider.captured_messages[0][1]["content"]


def test_generator_batches_large_requests_without_lowering_count():
    provider = MockAIProvider(
        responses=[
            {"questions": [_valid_question(0), _valid_question(1)]},
            {"questions": [_valid_question(2), _valid_question(3)]},
        ]
    )
    generator = AssessmentMCQGenerator(
        provider=provider,
        settings=AISettings(
            generation_batch_size=2,
            generation_batching_enabled=True,
            generation_retry_limit=0,
        ),
    )

    response = generator.generate_mcqs(section_type="technical", count=4)

    assert response.total_requested == 4
    assert response.total_valid == 4
    assert response.attempts == 2
    assert provider.call_count == 2
    assert all(
        "Generate exactly 2 multiple choice questions" in messages[1]["content"]
        for messages in provider.captured_messages
    )


def test_generator_replaces_invalid_questions_with_missing_count():
    provider = MockAIProvider(
        responses=[
            {
                "questions": [
                    _valid_question(0),
                    _valid_question(1),
                    _invalid_math_question(),
                ]
            },
            {"questions": [_valid_question(2)]},
        ]
    )
    generator = AssessmentMCQGenerator(
        provider=provider, settings=AISettings(generation_retry_limit=2)
    )

    response = generator.generate_mcqs(section_type="technical", count=3)

    assert response.total_valid == 3
    assert response.total_rejected == 1
    assert response.attempts == 2
    assert provider.call_count == 2
    assert any("Mathematical verification failed" in err for err in response.rejected[0].errors)
    assert "Generate exactly 1 multiple choice questions" in provider.captured_messages[1][1]["content"]


def test_generator_replaces_duplicate_question_and_logs_rejection(caplog):
    provider = MockAIProvider(
        responses=[
            {"questions": [_valid_question(0), _valid_question(1)]},
            {"questions": [_valid_question(0), _valid_question(2)]},
        ]
    )
    generator = AssessmentMCQGenerator(
        provider=provider, settings=AISettings(generation_retry_limit=2)
    )

    with caplog.at_level(logging.WARNING):
        response = generator.generate_mcqs(section_type="aptitude", count=3)

    assert response.total_valid == 3
    assert response.total_rejected == 1
    assert any("Duplicate question detected" in err for err in response.rejected[0].errors)
    assert any(
        "AI MCQ rejection" in record.message
        and "Duplicate question detected" in record.message
        for record in caplog.records
    )
    assert "Generate exactly 1 multiple choice questions" in provider.captured_messages[1][1]["content"]


def test_generator_reports_shortfall_after_retry_exhaustion():
    invalid_payload = {"questions": [_invalid_math_question() for _ in range(3)]}
    provider = MockAIProvider(responses=[invalid_payload] * 3)
    generator = AssessmentMCQGenerator(
        provider=provider, settings=AISettings(generation_retry_limit=2)
    )

    response = generator.generate_mcqs(section_type="aptitude", count=3)

    assert response.total_valid == 0
    assert response.total_requested == 3
    assert response.attempts == 3
    assert provider.call_count == 3
    assert response.failure_reason is not None
    assert "0 valid question(s); 3 required" in response.failure_reason
    assert "Rejection reasons" in response.failure_reason
    assert "No assessment was created" in response.failure_reason


def test_generate_section_mcqs_retry_exhaustion_persists_nothing(db: Session):
    _, _, _, section = _seed_assessment(
        db, models.AssessmentSectionTypeEnum.aptitude
    )
    invalid_payload = {"questions": [_invalid_math_question() for _ in range(3)]}
    provider = MockAIProvider(responses=[invalid_payload] * 3)

    response = generate_section_mcqs(
        db=db,
        section=section,
        config=schemas.AssessmentGenerationConfig(question_count=3),
        settings=AISettings(generation_retry_limit=2),
        provider=provider,
    )

    assert response.total_valid == 0
    assert response.failure_reason is not None
    assert db.query(models.AssessmentQuestion).count() == 0


# ---------------------------------------------------------------------------
# 5. Database Persistence as Drafts & Answer Secrecy Tests
# ---------------------------------------------------------------------------

def test_persist_questions_as_drafts(db: Session):
    _, _, _, section = _seed_assessment(db)
    items = [
        GeneratedMCQItem(
            question_text="What is a closure in programming?",
            options=["A nested function retaining lexical scope", "A loop termination", "A class definition", "A syntax error"],
            correct_index=0,
            explanation="A closure is a function that remembers variables from its enclosing lexical scope.",
            difficulty="medium",
            topic="programming",
        ),
        GeneratedMCQItem(
            question_text="Which status code indicates success in HTTP?",
            options=["200", "404", "500", "301"],
            correct_index=0,
            explanation="200 OK indicates the request succeeded.",
            difficulty="easy",
            topic="http",
        ),
    ]

    provider = MockAIProvider()
    generator = AssessmentMCQGenerator(provider=provider)
    saved = generator.persist_questions_as_drafts(
        db, section.id, items, marks_per_question=2, job_id=42
    )

    assert len(saved) == 2
    assert saved[0].question_order == 1
    assert saved[1].question_order == 2

    # Invariants:
    for q in saved:
        assert q.source == models.AssessmentQuestionSourceEnum.ai
        assert q.review_status == models.AssessmentQuestionReviewStatusEnum.draft
        assert q.validation_status == models.AssessmentQuestionValidationStatusEnum.valid
        assert q.marks == 2
        assert q.generation_job_id == 42
        assert q.content_hash is not None
        assert len(q.content_hash) == 64
        assert q.generated_at is not None
        assert q.reviewed_by is None
        assert q.reviewed_at is None


def test_generate_section_mcqs_end_to_end(db: Session):
    _, _, _, section = _seed_assessment(db)

    mock_payload = {
        "questions": [
            {
                "question_text": "What is the default isolation level in PostgreSQL?",
                "options": ["Read Committed", "Read Uncommitted", "Repeatable Read", "Serializable"],
                "correct_index": 0,
                "explanation": "PostgreSQL defaults to the Read Committed transaction isolation level.",
                "difficulty": "medium",
                "topic": "databases",
            }
        ]
    }
    provider = MockAIProvider(responses=[mock_payload])
    config = schemas.AssessmentGenerationConfig(
        question_count=1,
        topics=["databases"],
        marks_per_question=3,
    )

    resp = generate_section_mcqs(
        db=db,
        section=section,
        config=config,
        job_id=99,
        provider=provider,
    )

    assert resp.total_valid == 1
    # Check DB row
    stored = (
        db.query(models.AssessmentQuestion)
        .filter(models.AssessmentQuestion.section_id == section.id)
        .first()
    )
    assert stored is not None
    assert stored.question_text == "What is the default isolation level in PostgreSQL?"
    assert stored.marks == 3
    assert stored.source == models.AssessmentQuestionSourceEnum.ai
    assert stored.review_status == models.AssessmentQuestionReviewStatusEnum.draft
    assert stored.validation_status == models.AssessmentQuestionValidationStatusEnum.valid
    assert stored.generation_job_id == 99


def test_answer_secrecy_candidate_out_schema_uncompromised():
    # Verify that CandidateAssessmentQuestionOut does not expose private fields
    candidate_fields = schemas.CandidateAssessmentQuestionOut.model_fields
    assert "correct_index" not in candidate_fields
    assert "content_hash" not in candidate_fields
    assert "validation_notes" not in candidate_fields
    assert "review_status" not in candidate_fields
    assert "source" not in candidate_fields


def test_manual_question_creation_workflow_unaffected(db: Session):
    _, _, _, section = _seed_assessment(db)
    # Manual question creation
    manual_q = models.AssessmentQuestion(
        section_id=section.id,
        question_type=models.AssessmentQuestionTypeEnum.mcq,
        question_text="Manual test question: What is 1 + 1?",
        question_order=1,
        options=["1", "2", "3", "4"],
        correct_index=1,
        marks=1,
    )
    db.add(manual_q)
    db.flush()

    assert manual_q.source == models.AssessmentQuestionSourceEnum.manual
    assert manual_q.review_status == models.AssessmentQuestionReviewStatusEnum.approved
    assert manual_q.validation_status == models.AssessmentQuestionValidationStatusEnum.valid
    assert manual_q.content_hash is None


# ---------------------------------------------------------------------------
# 6. Quality Audit Regression Tests
# ---------------------------------------------------------------------------

def test_fuzzy_dedup_audit_false_positives():
    """Verify that all five false-positive patterns identified in the audit
    are correctly recognized as distinct, novel questions and NOT rejected.
    """
    # Case 1: Arithmetic with different parameters
    q1 = "What is 15% of 240?"
    opts1 = ["30", "36", "40", "45"]
    q2 = "What is 20% of 240?"
    opts2 = ["40", "48", "50", "60"]
    records1 = [(normalize_question_text(q1), [normalize_option_text(o) for o in opts1])]
    res1 = is_duplicate_question(q2, opts2, existing_question_records=records1)
    assert res1.is_duplicate is False, f"Expected non-duplicate, got duplicate: {res1.reason}"

    # Case 2: Speed / distance with different parameters
    q3 = "A train travels at 60 km/h for 2 hours. What is the distance covered?"
    opts3 = ["100 km", "120 km", "140 km", "160 km"]
    q4 = "A train travels at 80 km/h for 2 hours. What is the distance covered?"
    opts4 = ["120 km", "140 km", "160 km", "180 km"]
    records3 = [(normalize_question_text(q3), [normalize_option_text(o) for o in opts3])]
    res2 = is_duplicate_question(q4, opts4, existing_question_records=records3)
    assert res2.is_duplicate is False, f"Expected non-duplicate, got duplicate: {res2.reason}"

    # Case 3: Algebra with different constants
    q5 = "Solve for x: 2x + 4 = 10"
    opts5 = ["2", "3", "4", "5"]
    q6 = "Solve for x: 2x + 4 = 12"
    opts6 = ["3", "4", "5", "6"]
    records5 = [(normalize_question_text(q5), [normalize_option_text(o) for o in opts5])]
    res3 = is_duplicate_question(q6, opts6, existing_question_records=records5)
    assert res3.is_duplicate is False, f"Expected non-duplicate, got duplicate: {res3.reason}"

    # Case 4: Concept difference: binary search vs linear search
    q7 = "What is the time complexity of binary search in the worst case?"
    opts7 = ["O(1)", "O(log n)", "O(n)", "O(n^2)"]
    q8 = "What is the time complexity of linear search in the worst case?"
    opts8 = ["O(1)", "O(log n)", "O(n)", "O(n^2)"]
    records7 = [(normalize_question_text(q7), [normalize_option_text(o) for o in opts7])]
    res4 = is_duplicate_question(q8, opts8, existing_question_records=records7)
    assert res4.is_duplicate is False, f"Expected non-duplicate, got duplicate: {res4.reason}"

    # Case 5: Concept difference: Python class vs function keyword
    q9 = "In Python, which keyword is used to define a class?"
    opts9 = ["class", "def", "struct", "object"]
    q10 = "In Python, which keyword is used to define a function?"
    opts10 = ["function", "def", "fn", "lambda"]
    records9 = [(normalize_question_text(q9), [normalize_option_text(o) for o in opts9])]
    res5 = is_duplicate_question(q10, opts10, existing_question_records=records9)
    assert res5.is_duplicate is False, f"Expected non-duplicate, got duplicate: {res5.reason}"

    # Bonus Concept: FIFO vs LIFO
    q11 = "Which data structure operates on a FIFO basis?"
    opts11 = ["Queue", "Stack", "Tree", "Graph"]
    q12 = "Which data structure operates on a LIFO basis?"
    opts12 = ["Queue", "Stack", "Tree", "Graph"]
    records11 = [(normalize_question_text(q11), [normalize_option_text(o) for o in opts11])]
    res6 = is_duplicate_question(q12, opts12, existing_question_records=records11)
    assert res6.is_duplicate is False, f"Expected non-duplicate, got duplicate: {res6.reason}"


def test_fuzzy_dedup_genuine_duplicates_reordered_and_cosmetic():
    """Verify that genuine duplicates (reordered options, superficial filler words, exact matches)
    continue to be correctly identified and rejected.
    """
    base_q = "Which data structure operates on a LIFO basis?"
    base_opts = ["Queue", "Stack", "Tree", "Graph"]
    fp = compute_question_fingerprint(base_q, base_opts)
    th = compute_text_hash(base_q)
    norm = normalize_question_text(base_q)
    record = (norm, [normalize_option_text(o) for o in base_opts])

    # 1. Exact duplicate with identical options
    res_exact = is_duplicate_question(
        base_q, base_opts, existing_fingerprints={fp}, existing_question_records=[record]
    )
    assert res_exact.is_duplicate is True
    assert "Exact duplicate" in res_exact.reason

    # 2. Duplicate with shuffled/reordered options (detected via fingerprint)
    shuffled_opts = ["Stack", "Graph", "Queue", "Tree"]
    res_shuffled = is_duplicate_question(
        base_q, shuffled_opts, existing_fingerprints={fp}, existing_question_records=[record]
    )
    assert res_shuffled.is_duplicate is True
    assert "Exact duplicate" in res_shuffled.reason or "identical question text" in res_shuffled.reason

    # 3. Near-duplicate with filler words ("Which data structure operates strictly on a LIFO basis?")
    filler_q = "Which data structure operates strictly on a LIFO basis?"
    res_filler = is_duplicate_question(filler_q, base_opts, existing_question_records=[record])
    assert res_filler.is_duplicate is True
    assert "Near duplicate" in res_filler.reason


def test_speed_distance_time_unit_conversion_train_example():
    """Verify train speed calculation with m/s -> km/h conversion (multiplication by 3.6).
    A train 150m long passing a pole in 15s covers 10 m/s = 36 km/h.
    """
    q = "A train 150 meters long passes an electric pole in 15 seconds. What is the speed of the train in km/h?"
    options = ["30 km/h", "36 km/h", "40 km/h", "45 km/h"]

    # When correct_index points to 36 km/h (index 1)
    res_correct = verify_math_question(q, options, correct_index=1)
    assert res_correct.verifiable is True
    assert res_correct.is_correct is True
    assert res_correct.computed_value == 36.0
    assert res_correct.expected_index == 1

    # When LLM mistakenly points to 30 km/h (index 0)
    res_wrong = verify_math_question(q, options, correct_index=0)
    assert res_wrong.verifiable is True
    assert res_wrong.is_correct is False
    assert res_wrong.computed_value == 36.0
    assert res_wrong.expected_index == 1


def test_speed_distance_time_unit_conversion_kmh_to_ms():
    """Verify speed calculation with km/h -> m/s conversion (multiplication by 5/18).
    72 km/h = 20 m/s. Over 10 seconds, distance is 200 meters.
    """
    q = "A vehicle travels at a speed of 72 km/h for 10 seconds. What is the distance covered in meters?"
    options = ["150 m", "200 m", "250 m", "300 m"]

    res = verify_math_question(q, options, correct_index=1)
    assert res.verifiable is True
    assert res.is_correct is True
    assert res.computed_value == 200.0
    assert res.expected_index == 1


def test_speed_distance_time_ambiguous_units_fallback():
    """Verify that questions with unsupported or ambiguous units (e.g., miles, minutes, knots)
    are treated as unverified drafts rather than falsely invalidated.
    """
    q = "A satellite travels 400 nautical miles in 30 minutes. What is its speed in knots?"
    options = ["600 knots", "800 knots", "900 knots", "1000 knots"]

    res = verify_math_question(q, options, correct_index=1)
    assert res.verifiable is False
    assert res.is_correct is True
    assert "unverified draft" in res.reason.lower()


def test_explanation_option_consistency_contradiction_rejected():
    """Verify that an explanation deriving 32 while correct_index points to 64
    causes validate_generated_mcq to reject the question.
    """
    raw_contradictory = {
        "question_text": "What is the 5th term of the geometric sequence 2, 4, 8, 16, ...?",
        "options": ["16", "32", "64", "128"],
        "correct_index": 2,  # Points to "64"
        "explanation": "The n-th term of a geometric sequence is a * r^(n-1). Here a = 2 and r = 2. For the 5th term, T5 = 2 * 2^4 = 32. Therefore, the answer is 32.",
        "difficulty": "medium",
        "topic": "sequences",
    }

    # Direct consistency check
    is_consistent, reason = check_explanation_consistency(
        raw_contradictory["explanation"],
        raw_contradictory["options"],
        raw_contradictory["correct_index"],
    )
    assert is_consistent is False
    assert "32" in reason and "64" in reason

    # Overall validation rejection
    val_res = validate_generated_mcq(raw_contradictory)
    assert val_res.is_valid is False
    assert any("Explanation-answer mismatch" in err for err in val_res.errors)


def test_explanation_option_consistency_match_accepted():
    """Verify that when the explanation derives 32 and correct_index selects 32,
    the question is accepted as a draft pending review.
    """
    raw_consistent = {
        "question_text": "What is the 5th term of the geometric sequence 2, 4, 8, 16, ...?",
        "options": ["16", "32", "64", "128"],
        "correct_index": 1,  # Points to "32"
        "explanation": "The n-th term of a geometric sequence is a * r^(n-1). Here a = 2 and r = 2. For the 5th term, T5 = 2 * 2^4 = 32. Therefore, the answer is 32.",
        "difficulty": "medium",
        "topic": "sequences",
    }

    is_consistent, _ = check_explanation_consistency(
        raw_consistent["explanation"],
        raw_consistent["options"],
        raw_consistent["correct_index"],
    )
    assert is_consistent is True

    val_res = validate_generated_mcq(raw_consistent)
    assert val_res.is_valid is True


def test_explanation_option_consistency_ambiguous_fallback():
    """Verify that when an explanation does not extract a definitive single answer,
    it does not claim false mathematical verification and keeps the question as draft.
    """
    raw_ambiguous = {
        "question_text": "Explain why quicksort has an average time complexity of O(n log n).",
        "options": [
            "Partitioning divides the list roughly in half",
            "It uses extra memory",
            "It sorts in place without recursion",
            "It compares every pair",
        ],
        "correct_index": 0,
        "explanation": "On average, the pivot partitions the array into two roughly equal halves, producing a recursion tree of depth log n where each level requires O(n) partitioning work.",
        "difficulty": "medium",
        "topic": "algorithms",
    }

    is_consistent, reason = check_explanation_consistency(
        raw_ambiguous["explanation"],
        raw_ambiguous["options"],
        raw_ambiguous["correct_index"],
    )
    assert is_consistent is True
    assert "requires human review" in reason

    val_res = validate_generated_mcq(raw_ambiguous)
    assert val_res.is_valid is True


def test_load_section_records_includes_options_and_legacy_questions(db: Session):
    """Verify load_section_records returns rich metadata including options and normalized texts,
    even for legacy or manual questions where content_hash may be None.
    """
    _, _, _, section = _seed_assessment(db)

    # 1. AI question with content_hash
    q1 = models.AssessmentQuestion(
        section_id=section.id,
        question_type=models.AssessmentQuestionTypeEnum.mcq,
        question_text="What is the result of 10 * 5?",
        question_order=1,
        options=["40", "50", "60", "70"],
        correct_index=1,
        content_hash="a" * 64,
        source=models.AssessmentQuestionSourceEnum.ai,
    )
    # 2. Manual question without content_hash
    q2 = models.AssessmentQuestion(
        section_id=section.id,
        question_type=models.AssessmentQuestionTypeEnum.mcq,
        question_text="What is the capital of Japan?",
        question_order=2,
        options=["Kyoto", "Tokyo", "Osaka", "Nagoya"],
        correct_index=1,
        content_hash=None,
        source=models.AssessmentQuestionSourceEnum.manual,
    )
    db.add_all([q1, q2])
    db.flush()

    records = load_section_records(db, section.id)
    assert len(records) == 2

    # Check q1
    rec1 = next(r for r in records if "10 * 5" in r[0])
    assert "50" in rec1[1]

    # Check q2 (options present even with content_hash=None)
    rec2 = next(r for r in records if "japan" in r[0])
    assert "tokyo" in rec2[1]



"""Question fingerprinting and duplicate detection for assessment question banks.

Generates deterministic SHA-256 content hashes (content_hash) invariant to
option ordering and punctuation variations, and provides exact, hash-based,
and fuzzy duplicate detection across batches and existing database records.
"""

from __future__ import annotations

import difflib
import hashlib
import re
from dataclasses import dataclass
from typing import Optional, Sequence

from sqlalchemy.orm import Session


@dataclass(frozen=True)
class DuplicateCheckResult:
    """Result of a duplicate check against a question bank or batch."""

    is_duplicate: bool
    reason: str
    fingerprint: str
    text_hash: str
    duplicate_with: Optional[str] = None


def normalize_question_text(text: str) -> str:
    """Canonicalize question text by stripping prefixes, punctuation, and extra whitespace."""
    if not text:
        return ""
    # Strip prefixes like "1.", "1)", "Q1:", "Question 1 -", "Q."
    cleaned = re.sub(
        r"^(?:\d+[\.\)]|Q\d*[:\.\s]|Question\s*\d*[:\.\s\-])\s*",
        "",
        text.strip(),
        flags=re.IGNORECASE,
    )
    # Lowercase
    cleaned = cleaned.lower()
    # Remove surrounding quotes or backticks
    cleaned = cleaned.strip("\"'` ")
    # Replace non-alphanumeric chars (except math symbols + - * / % ^ =) with spaces
    cleaned = re.sub(r"[^\w\s\+\-\*\/\%\^\=]", " ", cleaned)
    # Collapse multiple whitespace characters into a single space
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def normalize_option_text(text: str) -> str:
    """Canonicalize option text by stripping option labels and extra whitespace."""
    if not text:
        return ""
    # Strip labels like "(A)", "A)", "A.", "1.", "1)"
    cleaned = re.sub(
        r"^(?:\([a-zA-Z0-9]\)|[a-zA-Z0-9][\.\)])\s*",
        "",
        text.strip(),
    )
    cleaned = cleaned.lower().strip("\"'` ")
    # Strip trailing punctuation (periods, commas, semicolons)
    cleaned = cleaned.rstrip(".,;:? ")
    # Collapse whitespace
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def compute_question_fingerprint(
    question_text: str, options: Optional[Sequence[str]] = None
) -> str:
    """Compute a deterministic 64-character SHA-256 hex digest for an MCQ.
    
    The hash is invariant to:
      - Option ordering (options are sorted after normalization)
      - Option labelling prefixes (e.g. 'A)' vs 'B)')
      - Leading question numbering (e.g. '1.' vs 'Q1:')
      - Extraneous punctuation and whitespace
    """
    norm_q = normalize_question_text(question_text)
    if options:
        norm_opts = sorted(normalize_option_text(opt) for opt in options if opt)
        canonical = f"{norm_q}|options:{'|'.join(norm_opts)}"
    else:
        canonical = norm_q
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def compute_text_hash(question_text: str) -> str:
    """Compute a SHA-256 hash of the normalized question text alone."""
    norm_q = normalize_question_text(question_text)
    return hashlib.sha256(norm_q.encode("utf-8")).hexdigest()


def text_similarity(text_a: str, text_b: str) -> float:
    """Compute fuzzy text similarity ratio between two normalized texts."""
    norm_a = normalize_question_text(text_a)
    norm_b = normalize_question_text(text_b)
    if not norm_a or not norm_b:
        return 0.0
    if norm_a == norm_b:
        return 1.0
    return difflib.SequenceMatcher(None, norm_a, norm_b).ratio()


_STOP_WORDS: frozenset[str] = frozenset({
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "of", "in", "on", "at", "to", "for", "with", "by", "about", "against",
    "between", "into", "through", "during", "before", "after", "above", "below",
    "from", "up", "down", "in", "out", "off", "over", "under", "again",
    "further", "then", "once", "here", "there", "when", "where", "why", "how",
    "all", "any", "both", "each", "few", "more", "most", "other", "some", "such",
    "no", "nor", "not", "only", "own", "same", "so", "than", "too", "very",
    "can", "will", "just", "should", "now", "which", "what", "that", "this",
    "these", "those", "and", "or", "as", "do", "does", "did", "having", "its"
})


def extract_numeric_tokens(text: str) -> list[str]:
    """Extract all numerical tokens from normalized text in order."""
    return re.findall(r"\b\d+(?:\.\d+)?\b", text)


def substantive_diff_words(text_a: str, text_b: str) -> tuple[set[str], set[str]]:
    """Return non-stopword tokens present in text_a but not text_b, and vice-versa."""
    words_a = set(re.findall(r"\b[a-zA-Z]{2,}\b", text_a.lower()))
    words_b = set(re.findall(r"\b[a-zA-Z]{2,}\b", text_b.lower()))
    diff_a = {w for w in (words_a - words_b) if w not in _STOP_WORDS}
    diff_b = {w for w in (words_b - words_a) if w not in _STOP_WORDS}
    return diff_a, diff_b


def option_set_overlap(opts_a: Sequence[str], opts_b: Sequence[str]) -> float:
    """Compute Jaccard similarity between two sets of normalized options."""
    set_a = {normalize_option_text(o) for o in opts_a if o}
    set_b = {normalize_option_text(o) for o in opts_b if o}
    if not set_a or not set_b:
        return 0.0
    return len(set_a & set_b) / len(set_a | set_b)


def is_duplicate_question(
    question_text: str,
    options: Sequence[str],
    *,
    existing_fingerprints: Optional[set[str]] = None,
    existing_text_hashes: Optional[set[str]] = None,
    existing_normalized_texts: Optional[list[str]] = None,
    existing_question_records: Optional[Sequence[tuple[str, Sequence[str]]]] = None,
    similarity_threshold: float = 0.88,
) -> DuplicateCheckResult:
    """Check whether a question is a duplicate against known fingerprints, texts, or records.
    
    Checks:
      1. Exact content fingerprint collision (identical question + sorted options).
      2. Exact question text hash collision (identical question statement).
      3. Intelligent fuzzy text similarity:
         - Ignores questions where numerical parameters differ.
         - Ignores questions with substantive concept/domain word differences.
         - Requires normalized option overlap when options are available.
         - Only flags near-duplicates when phrasing variations are cosmetic/filler.
    """
    fingerprint = compute_question_fingerprint(question_text, options)
    text_hash = compute_text_hash(question_text)
    norm_text = normalize_question_text(question_text)
    q_nums = extract_numeric_tokens(norm_text)
    fps = existing_fingerprints or set()

    # 1. Exact content hash match (always a true duplicate)
    if fingerprint in fps:
        return DuplicateCheckResult(
            is_duplicate=True,
            reason="Exact duplicate: matches existing question content fingerprint",
            fingerprint=fingerprint,
            text_hash=text_hash,
            duplicate_with=fingerprint,
        )

    # 2. Exact text hash match (identical question statement)
    if existing_text_hashes and text_hash in existing_text_hashes:
        return DuplicateCheckResult(
            is_duplicate=True,
            reason="Exact duplicate: identical question text already exists",
            fingerprint=fingerprint,
            text_hash=text_hash,
            duplicate_with=text_hash,
        )

    # 3. Fuzzy similarity evaluation against existing question records or texts
    targets: list[tuple[str, Optional[Sequence[str]]]] = []
    if existing_question_records:
        targets.extend((rec_text, rec_opts) for rec_text, rec_opts in existing_question_records if rec_text)
    elif existing_normalized_texts:
        targets.extend((t, None) for t in existing_normalized_texts if t)

    for existing_text, existing_opts in targets:
        ratio = difflib.SequenceMatcher(None, norm_text, existing_text).ratio()
        if ratio < similarity_threshold:
            continue

        # Check 3a: Numerical parameters difference
        # Parameterized questions with different numbers test different instances!
        ex_nums = extract_numeric_tokens(existing_text)
        if q_nums and ex_nums and q_nums != ex_nums:
            continue

        # Check 3b: Substantive conceptual keywords difference
        # Questions differing by substantive domain terms (e.g. binary vs linear, class vs function, fifo vs lifo)
        # test completely different technical/aptitude concepts!
        diff_q, diff_ex = substantive_diff_words(norm_text, existing_text)
        if diff_q and diff_ex:
            continue

        # Check 3c: Option overlap
        # If existing question options are available, check whether choices overlap
        if existing_opts is not None and options:
            overlap = option_set_overlap(options, existing_opts)
            if overlap < 0.5:
                # Different choices -> different questions
                continue

        return DuplicateCheckResult(
            is_duplicate=True,
            reason=(
                f"Near duplicate: question text is {ratio:.1%} similar "
                f"to existing question '{existing_text[:60]}...'"
            ),
            fingerprint=fingerprint,
            text_hash=text_hash,
            duplicate_with=existing_text[:60],
        )

    return DuplicateCheckResult(
        is_duplicate=False,
        reason="Question is unique",
        fingerprint=fingerprint,
        text_hash=text_hash,
    )


def load_section_fingerprints(
    db: Session, section_id: int
) -> tuple[set[str], set[str], list[str]]:
    """Load existing fingerprints, text hashes, and normalized question texts
    from the database for a specific section.
    """
    from app import models

    questions = (
        db.query(models.AssessmentQuestion)
        .filter(models.AssessmentQuestion.section_id == section_id)
        .all()
    )

    fingerprints: set[str] = set()
    text_hashes: set[str] = set()
    normalized_texts: list[str] = []

    for q in questions:
        if q.content_hash:
            fingerprints.add(q.content_hash)
        else:
            # Backfill on the fly for legacy / manual questions
            fp = compute_question_fingerprint(q.question_text, q.options)
            fingerprints.add(fp)

        th = compute_text_hash(q.question_text)
        text_hashes.add(th)

        norm_text = normalize_question_text(q.question_text)
        if norm_text:
            normalized_texts.append(norm_text)

    return fingerprints, text_hashes, normalized_texts


def load_section_records(
    db: Session, section_id: int
) -> list[tuple[str, list[str]]]:
    """Load normalized (question_text, options) records from the database for a section."""
    from app import models

    questions = (
        db.query(models.AssessmentQuestion)
        .filter(models.AssessmentQuestion.section_id == section_id)
        .all()
    )
    records: list[tuple[str, list[str]]] = []
    for q in questions:
        norm_text = normalize_question_text(q.question_text)
        norm_opts = [normalize_option_text(o) for o in (q.options or []) if o]
        if norm_text:
            records.append((norm_text, norm_opts))
    return records

# pyrefly: ignore [missing-import]
"""Semantic resume-JD matching.

Adds a sentence-embedding similarity signal on top of the existing rule-based
ATS matcher. It reuses the resume parser's normalization helpers (the same
canonical lowercasing / punctuation handling used by `compute_match_score`) so
all modules stay consistent.

The sentence transformer is loaded lazily and cached in-process. If the model
cannot be loaded (offline, model not downloaded, torch unavailable), a
deterministic local fallback is used so the score pipeline never crashes.
Nothing here calls an external LLM or API.
"""
import hashlib
import logging
import os
import re
from collections import OrderedDict
from dataclasses import dataclass
from threading import Lock, Thread
from typing import List, Optional

from app.services.resume_parser import _normalize

DEFAULT_MODEL = "all-MiniLM-L6-v2"

# Number of terms / hash slots for the local fallback embedding. Larger is more
# discriminative; 4096 is a good balance for tokenized HR text.
_FALLBACK_DIM = 4096


@dataclass
class SemanticMatchResult:
    """Result of a semantic comparison between a resume and a job description.

    Attributes:
        score: 0-100 semantic match score derived from cosine similarity.
        cosine_similarity: raw cosine similarity in [0, 1] (clamped).
        embedding_model: model name used (or "fallback" for the local one).
        used_fallback: True when the sentence transformer was unavailable.
        explanation: human-readable description of how the score was computed.
    """

    score: int
    cosine_similarity: float
    embedding_model: str
    used_fallback: bool
    explanation: str


# ---------------------------------------------------------------------------
# Model loading (lazy, cached)
# ---------------------------------------------------------------------------

_model: object = None  # cached SentenceTransformer instance
_model_error: Optional[str] = None  # reason the model is unavailable
_loading = Lock()


def get_embedding_model(model_name: str = DEFAULT_MODEL):
    """Return the process-wide SentenceTransformer, loading it once.

    Requests that arrive together wait for one load instead of each loading a
    copy. Files on disk are used without asking Hugging Face; only a computer
    that never had the model downloads it. If that fails the reason is recorded
    and None is returned, so callers use the local embedding.
    """
    global _model, _model_error
    if _model is not None:
        return _model
    with _loading:
        if _model is not None:
            return _model
        try:
            from sentence_transformers import SentenceTransformer

            # Its progress bars follow the log level and would fill the server log.
            logging.getLogger("sentence_transformers").setLevel(logging.WARNING)
            try:
                _model = SentenceTransformer(model_name, local_files_only=True)
            except Exception:
                _model = SentenceTransformer(model_name)
            _model_error = None
        except Exception as exc:  # pragma: no cover - depends on environment
            _model = None
            _model_error = str(exc)
    return _model


def preload() -> None:
    """Load the model beside a starting server, so that no visitor waits for it."""
    if os.getenv("RECRUITO_PRELOAD_MODEL", "1") != "0":
        Thread(target=get_embedding_model, name="embedding-model", daemon=True).start()


# ---------------------------------------------------------------------------
# Local fallback embedding (no external model)
# ---------------------------------------------------------------------------

def _tokens(text: str) -> List[str]:
    norm = _normalize(text)
    if not norm:
        return []
    return [t for t in norm.split(" ") if len(t) >= 2]


def _hash_index(term: str) -> int:
    return int(hashlib.md5(term.encode("utf-8")).hexdigest(), 16) % _FALLBACK_DIM


def _fallback_embedding(text: str):
    """Build a deterministic hashed term-frequency vector over normalized tokens.

    Each distinct token hashes to an index in a fixed-size vector; the value is
    the token's count in the text. Normalizing the vector is not needed for
    cosine (which normalizes implicitly).
    """
    import math

    vec: List[float] = [0.0] * _FALLBACK_DIM
    for token in _tokens(text):
        vec[_hash_index(token)] += 1.0
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0:
        return vec
    return [v / norm for v in vec]


# ---------------------------------------------------------------------------
# Similarity
# ---------------------------------------------------------------------------

def _cosine(a: List[float], b: List[float]) -> float:
    if len(a) != len(b):
        raise ValueError("Embedding vectors must have the same dimension")
    dot = sum(x * y for x, y in zip(a, b))
    return dot  # both vectors are unit-normalized for the fallback and SBERT


# Cosine of the closest passage for unrelated and for clearly matching text with this model.
# Chosen on the development pairs in tests/resume_eval.py, not on the held-out pairs.
LOW, HIGH = 0.2, 0.6
MOST = 160  # Passages read from one resume.
_CONTACT = re.compile(r"@|https?://|www\.|linkedin\.com|github\.com|\+?\d[\d ()-]{8,}")


def _short(text: str, size: int = 60) -> List[str]:
    """Pieces the model can read whole. It ignores what follows its first 256 word pieces."""
    words = text.split()
    return [" ".join(words[i:i + size]) for i in range(0, len(words), size)]


def job_passages(text: str) -> List[str]:
    """The sentences of a job that describe the work, without company and benefits text."""
    from app.services.job_requirements import sentences

    found = [p for group, s in sentences(text) if group != "skip" for p in _short(s)]
    return list(dict.fromkeys(found))[:40] or _short(text)[:40]


def resume_passages(text: str) -> List[str]:
    """Every line, and each line with the next one, because PDF text breaks inside sentences."""
    from app.services.match_score import WEAK, listing

    lines = [s for line in text.splitlines() if (s := line.strip(" \t•●▪◦*·-")) and not _CONTACT.search(s)]
    # A bare list of skills and "eager to learn" describe no work. The skills match already reads the lists.
    lines = [s for s in lines if not listing(s) and not WEAK.search(s)] or lines
    pairs = [f"{a} {b}" for a, b in zip(lines, lines[1:])]
    found = [p for s in lines + pairs for p in _short(s)]
    return list(dict.fromkeys(found))[:MOST] or _short(text)[:MOST]


_results: "OrderedDict[str, tuple]" = OrderedDict()  # digest of both texts -> mean cosine and score
_results_lock = Lock()


def _digest(resume_text: str, job_text: str) -> str:
    return hashlib.sha256(f"{len(resume_text)}|{resume_text}{job_text}".encode()).hexdigest()


def _measure(resume_vectors, job_vectors) -> tuple:
    """(mean closest cosine, score) over the passages of the job."""
    import numpy as np

    near = np.clip((np.asarray(job_vectors) @ np.asarray(resume_vectors).T).max(axis=1), 0.0, 1.0)
    share = np.clip((near - LOW) / (HIGH - LOW), 0.0, 1.0)
    return float(near.mean()), int(round(float(share.mean()) * 100))


def compute_many(pairs: List[tuple]) -> List[SemanticMatchResult]:
    """Results for (resume text, job text) pairs. All new texts are embedded in one batch.

      1. The job is split into sentences and the resume into lines.
      2. For every job sentence, cosine similarity finds the closest resume line.
      3. LOW and below is unrelated (0), HIGH and above is a clear match (1).
      4. The score is the average over the job sentences, times 100.

    Comparing passages reads the whole resume. Comparing two whole texts did not,
    and its raw cosine rarely passed 60 even for an excellent match.
    """
    out: List[Optional[SemanticMatchResult]] = [None] * len(pairs)
    todo = []
    for i, (resume, job) in enumerate(pairs):
        empty = "resume text" if not (resume or "").strip() else "job description" if not (job or "").strip() else None
        if empty:
            out[i] = SemanticMatchResult(0, 0.0, DEFAULT_MODEL, False, f"Empty {empty}; similarity is 0.")
        else:
            todo.append(i)
    model = get_embedding_model() if todo else None
    name = "fallback" if model is None else DEFAULT_MODEL
    done, missing = {}, []
    for i in todo:
        key = _digest(*pairs[i])
        with _results_lock:
            hit = _results.get(key) if model is not None else None
        if hit:
            done[i] = hit
        else:
            missing.append((i, key, resume_passages(pairs[i][0]), job_passages(pairs[i][1])))
    texts = list(dict.fromkeys(t for _, _, a, b in missing for t in a + b))
    if texts:
        encoded = [_fallback_embedding(t) for t in texts] if model is None else model.encode(texts)
        vectors = dict(zip(texts, encoded))
        for i, key, a, b in missing:
            done[i] = _measure([vectors[t] for t in a], [vectors[t] for t in b])
            if model is not None:
                with _results_lock:
                    _results[key] = done[i]
                    while len(_results) > 4096:
                        _results.popitem(last=False)
    for i, (cosine, score) in done.items():
        out[i] = SemanticMatchResult(
            score, cosine, name, model is None,
            f"Each sentence of the job was compared with the closest line of the resume. "
            f"The average cosine similarity is {cosine:.2f}, which is a score of {score}.",
        )
    return out


def compute_semantic_score(
    resume_text: str,
    job_description: Optional[str],
    model_name: str = DEFAULT_MODEL,
) -> SemanticMatchResult:
    """How closely one resume reads like one job, 0-100. See compute_many."""
    return compute_many([(resume_text, job_description or "")])[0]

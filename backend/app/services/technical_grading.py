"""Local grading of a frozen Gemini answer guide. No inference API calls."""
from functools import lru_cache
import json
import logging
from pathlib import Path
import re
from threading import Lock

import numpy as np

MODEL = "cross-encoder/nli-deberta-v3-xsmall"
REVISION = "a150876415327c80daeff35ca6f68f5ed8cf5c24"
WEIGHTS = (4, 3, 3)
_lock = Lock()
log = logging.getLogger(__name__)

PROMPT = """Write one technical question and its expected answer per supplied topic in order.
Return JSON only: {"questions":[{"question":"...?", "points":["...", "...", "..."], "alternatives":["...", "...", "..."]}]}.
Name the exact concept tested explicitly in the question. Avoid open-ended questions
where multiple different designs could be correct. Each question should specify
a concrete engineering scenario and ask for a mechanism,
a reason and a verification step. Prefer objectively checkable concepts over personal
experience. Use the listed theme but vary the scenario. The question is read aloud, so write
it the way an interviewer speaks: one or two short sentences, under 45 words.
[SKILL] is replaced later by a technology name such as a language, framework or database, and
[ROLE] by a job title. You do not know which, so never claim anything about [SKILL] itself:
no "which feature of [SKILL]" and no "[SKILL] indexing". Use it only to set the scene, exactly
once per question, as in "In a project that uses [SKILL], ...", and then ask about a general
engineering concept that applies to any technology. Use [ROLE] in the first question only,
as in "As a [ROLE] on a project that uses [SKILL], ...".
The three points together form the model answer: core technical fact, reasoning or
trade-off, and an example or verification. Each must be a separate, short, affirmative
declarative sentence under 24 words with an explicit subject, meaningful on its own.
Write concrete, technically accurate claims applicable across tools. No placeholders
in points, instructions to the candidate, generic coaching or invented personal facts.
For each point provide a corresponding technically equivalent alternative sentence in
plain spoken English. Use common synonyms or standard acronyms. Keep the same order."""


def valid_points(raw):
    if not isinstance(raw, list) or len(raw) != 3:
        return None
    if not all(isinstance(p, str) and 12 <= len(p.strip()) <= 240 and
               not re.search(r"\[SKILL\]|\[ROLE\]|\?", p, re.I) for p in raw):
        return None
    points = [" ".join(p.split()) for p in raw]
    if len({p.casefold().rstrip(".") for p in points}) != 3:
        return None
    return points


@lru_cache(maxsize=1)
def _load():
    import onnxruntime as ort
    from huggingface_hub import snapshot_download
    from tokenizers import Tokenizer

    names = ["config.json", "tokenizer.json", "onnx/model_quint8_avx2.onnx"]
    try:
        path = Path(snapshot_download(MODEL, revision=REVISION, allow_patterns=names, local_files_only=True))
        if not all((path / name).is_file() for name in names):
            raise FileNotFoundError
    except (OSError, LookupError):
        path = Path(snapshot_download(MODEL, revision=REVISION, allow_patterns=names))
    tokenizer = Tokenizer.from_file(str(path / names[1]))
    tokenizer.enable_truncation(max_length=512, strategy="only_first")
    tokenizer.enable_padding()
    config = json.loads((path / names[0]).read_text(encoding="utf8"))
    labels = [config["id2label"][str(i)] for i in range(3)]
    options = ort.SessionOptions()
    options.intra_op_num_threads = 3
    session = ort.InferenceSession(str(path / names[2]), sess_options=options,
                                   providers=["CPUExecutionProvider"])
    return tokenizer, session, labels


def _predict(pairs):
    with _lock:
        tokenizer, session, labels = _load()
        results = []
        for offset in range(0, len(pairs), 8):
            batch = tokenizer.encode_batch(pairs[offset:offset + 8])
            logits = session.run(None, {
                "input_ids": np.array([x.ids for x in batch], dtype=np.int64),
                "attention_mask": np.array([x.attention_mask for x in batch], dtype=np.int64),
            })[0]
            probs = np.exp(logits - logits.max(axis=1, keepdims=True))
            for row in probs / probs.sum(axis=1, keepdims=True):
                results.append(dict(zip(labels, row.tolist())))
        return results


def _normalize(text):
    return " ".join(re.findall(r"[\w+#]+|[<>!=]=?", text.casefold()))


def _passages(answer):
    # Include single sentences as well as context for pronouns and spoken answers.
    parts = re.split(r"(?<=[.!?;])\s+|\n+", answer)
    words = answer.split()
    windows = [" ".join(words[i:i+90]) for i in range(0, len(words), 70)]
    return list(dict.fromkeys(windows + [p for p in parts if 3 <= len(p.split()) <= 90]))[:32]


_STOP = set("for the with that and then this are from which can should would when into use using will".split())


def _terms(text):
    return {w.rstrip("s") for w in _normalize(text).split() if len(w) >= 3 and w not in _STOP}


def grade(answer, points, alternatives=None):
    """Only supported claims earn credit. Keep uncertainty separate from contradiction."""
    passages = _passages(answer)
    alternatives = valid_points(alternatives)
    claims = [(i, point) for i, point in enumerate(points)]
    if alternatives:
        claims.extend(enumerate(alternatives))
    pairs = [(passage, point) for _, point in claims for passage in passages]
    try:
        predictions = _predict(pairs)
    except Exception as exc:
        log.warning("Local technical model unavailable (%s)", type(exc).__name__)
        return None
    score = 0
    supported, conflicts, missing = [], [], []
    evidence = [0.0] * 3
    contradictions = [0.0] * 3
    for j, (i, point) in enumerate(claims):
        rows = predictions[j * len(passages):(j + 1) * len(passages)]
        terms = _terms(point)
        subject = next((word.rstrip("s") for word in _normalize(point).split()
                        if word.rstrip("s") in terms), None)
        for passage, row in zip(passages, rows):
            if passage.strip().casefold().rstrip(".") == point.casefold().rstrip("."):
                evidence[i] = 1
                continue
            shared = terms & _terms(passage)
            common = len(shared)
            # A high score on shared predicates alone can swap related subjects.
            if subject not in shared and common < max(1, len(terms) * 0.5):
                continue
            if common and len(passage.split()) >= 3:
                evidence[i] = max(evidence[i], row["entailment"])
            # A sentence about another concept is not evidence of a contradiction.
            if subject in shared and common >= max(2, len(terms) * 0.5) and len(passage.split()) <= 2 * len(point.split()):
                contradictions[i] = max(contradictions[i], row["contradiction"])
    for point, weight, positive, negative in zip(points, WEIGHTS, evidence, contradictions):
        if negative >= 0.9:
            conflicts.append(point)
        elif positive >= 0.70:
            score += weight
            supported.append(point)
        else:
            missing.append(point)
    suggestions = ["Check this possible contradiction: " + p for p in conflicts]
    suggestions += ["Explain this point in your own words: " + p for p in missing]
    return {
        "score": score, "strengths": supported, "weaknesses": suggestions,
        "missing_points": missing, "expected_answer": " ".join(points),
        "correctness": f"{len(supported)}/3 points supported, {len(conflicts)} possible contradictions, "
                       f"{len(missing)} not established.",
        "feedback": suggestions[0] if suggestions else "All three points covered. Try explaining when this approach would fail.",
        "generated_by": "llm", "grading_method": "local_nli", "reference_points": points,
        "notice": "Compared with a model answer. Core concept 4 points, reasoning 3, verification 3. "
                  "Other valid approaches may receive less credit.",
    }

# RecruitO ranking — shared pre-decision features and local inference.
import hashlib
import json
import os
import re
from pathlib import Path
from functools import lru_cache

import numpy as np

from app.services import semantic_matcher as sem
from app.services.resume_parser import compute_match_score, extract_skills_from_text
from app.services.skill_gap import analyze_skill_gap

FEATURES = ["required skills", "semantic similarity", "project evidence",
            "certification evidence", "relevant experience"]
SCHEMA = "evidence-v3/" + sem.DEFAULT_MODEL


# Only explicit fields. Never guess a demographic group from a name or a photo.
_PERSONAL = re.compile(
    r"^(?:(?:full|first|last|candidate|preferred)\s+name|name|age|dob|date of birth|"
    r"gender(?: identity)?|sex|pronouns?|race|ethnicity|religion|nationality|"
    r"marital status|disability(?: status)?|address|phone|mobile|e-?mail|contact)"
    r"\s*[:=]\s*", re.I)
_CONTACT = re.compile(r"(?:https?://|www\.)\S+|\S+@\S+", re.I)
_NEXT_FIELD = re.compile(
    r"\b(?:skills?|technical skills|projects?|certifications?|experience|summary)\s*:", re.I)


def qualification_text(text):
    """Common representation for ranking, review evidence and offline baselines."""
    result = []
    for line in (text or "").splitlines():
        kept = []
        for field in re.split(r"\s*[|;]\s*", line):
            field = field.strip()
            header = _PERSONAL.match(field)
            if header:
                next_field = _NEXT_FIELD.search(field, header.end())
                if not next_field:
                    continue
                field = field[next_field.start():]
            field = " ".join(_CONTACT.sub(" ",field).split())
            if field:
                kept.append(field)
        if kept:
            result.append(" | ".join(kept))
    return "\n".join(result)


def similarities(pairs):
    """Use the same MiniLM and cosine as the existing matcher, batching repeated texts."""
    texts = list(dict.fromkeys(t for pair in pairs for t in pair if t.strip()))
    if not texts:
        return [None] * len(pairs)
    model = sem.get_embedding_model()
    if model is None:
        raise RuntimeError("MiniLM unavailable")
    vectors = dict(zip(texts, model.encode(texts, show_progress_bar=False)))
    return [round(100 * min(1., max(0., float(sem._cosine(vectors[a], vectors[b])))))
            if a in vectors and b in vectors else None for a, b in pairs]


def evidence(row):
    # No applicant identifiers, protected attributes, decisions or post-application tests.
    text, skills = qualification_text(row["resume"]), row["skills"]
    gap = analyze_skill_gap(text, skills, row["description"])
    lines = text.splitlines()
    def section(pattern):
        return " ".join(line for line in lines if re.search(pattern, line, re.I))
    def matches(fragment):
        return analyze_skill_gap(fragment, skills).matched_skills if fragment and skills else []
    projects = matches(section(r"\b(projects?|built|developed|implemented)\b"))
    certs = matches(section(r"\b(certifications?|certified|certificate)\b"))
    years = re.search(r"\b(\d{1,2})\+?\s*(?:years?|yrs?)\b", row.get("experience") or "", re.I)
    experience = []
    if years and int(years[1]):
        for line in lines:
            found = re.search(r"\b(\d{1,2})\+?\s*(?:years?|yrs?)\b", line, re.I)
            if found and matches(line):
                experience.append(min(1., int(found[1]) / int(years[1])))
    n = len(gap.required_skills)
    return dict(matched=gap.matched_skills, missing=[s.skill for s in gap.missing_skills],
                projects=projects, certifications=certs,
                values=[gap.coverage_percent / 100 if n else None, None,
                        len(projects) / n if projects else None,
                        len(certs) / n if certs else None, max(experience, default=None)])


def features(rows):
    result = [evidence(r) for r in rows]
    # Include related canonical skills as well as exact job matches. Never embed contact data.
    pairs = [(" ".join(dict.fromkeys(e["matched"] + extract_skills_from_text(qualification_text(r["resume"])))),
              r["description"] or " ".join(r["skills"])) for e, r in zip(result, rows)]
    for e, score in zip(result, similarities(pairs)):
        e["values"][1] = score / 100 if score is not None else (0. if e["values"][0] == 0 else None)
    return result


def baseline(row):
    return compute_match_score(qualification_text(row["resume"]), row["skills"], row["description"])


def fingerprint(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True, allow_nan=False).encode()).hexdigest()


def load_model(path, version, testing=False):
    payload = json.loads(Path(path).read_text(encoding="utf8"))
    if (fingerprint(payload) != version or payload["schema"] != SCHEMA
            or payload["features"] != FEATURES or payload["kind"] not in ("logistic","lightgbm","lambdamart")
            or (not testing and payload["source"] != "reviewed")):
        raise ValueError("Model not approved or incompatible")
    if not testing:
        from app.services.ranking_provenance import verify_release
        verify_release(payload, path, version)
    if payload["kind"] != "logistic":
        payload["tree"] = _tree(payload["model"])
    return payload


@lru_cache(maxsize=3)
def _tree(model_text):
    import lightgbm as lgb
    return lgb.Booster(model_str=model_text)


def score_key(score):
    # Fixed precision gives transitive ties, unlike pairwise approximate comparisons.
    return round(float(score), 10)


def active_model():
    path = os.getenv("RECRUITO_RANK_MODEL")
    version = os.getenv("RECRUITO_RANK_SHA256")
    return (load_model(path, version), version) if path and version else (None, None)


def predict(model, x):
    x = np.where(np.isfinite(x), x, model["median"])
    if model["kind"] == "logistic":
        contrib = x * np.asarray(model["coef"])
        score = contrib.sum(axis=1) + model["intercept"]
    else:
        # Native LightGBM TreeSHAP in raw model units, final column is the base value.
        parts = model["tree"].predict(x, pred_contrib=True, num_threads=1)
        contrib, score = parts[:, :-1], parts.sum(axis=1)
    if not np.isfinite(score).all():
        raise ValueError("Invalid prediction")
    return score, contrib


def rank(rows, provider=active_model):
    if not rows:
        return [], "ATS", "ats-evidence-v3", None
    warning = None
    try:
        model, version = provider()
        if model is None:
            warning = "No approved reviewed model. Showing ATS scores from filtered evidence."
    except Exception:
        model, warning = None, "Model unavailable. Showing ATS scores from filtered evidence."
    if model:
        try:
            details = features(rows)
            x = np.array([d["values"] for d in details], dtype=float)
            scores, effects = predict(model, x)
        except Exception:
            model, warning = None, "Prediction unavailable. Showing ATS scores from filtered evidence."
    if not model:
        details = [evidence(r) for r in rows]
        version = "ats-evidence-v3"
    output = []
    for i, (r, d) in enumerate(zip(rows, details)):
        values = d.pop("values")
        factors = []
        if model:
            for label, value, effect in zip(FEATURES, values, effects[i]):
                if abs(effect) > 1e-7:
                    factors.append(dict(feature=label, imputed=value is None, impact=round(float(effect), 5)))
        score = score_key(scores[i]) if model else baseline(r)
        output.append(dict(application_id=r["application_id"], name=r["name"], score=score,
                           factors=factors, **d))
    output.sort(key=lambda item: (item["score"] is None, -(item["score"] or 0), item["application_id"]))
    position = None
    for i, item in enumerate(output):
        if not i or output[i-1]["score"] != item["score"]:
            position = i+1
        item["rank"] = position if item["score"] is not None else None
    return output, model["kind"] if model else "ATS", version, warning

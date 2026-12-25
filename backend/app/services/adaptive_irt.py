"""Experimental Rasch CAT for frozen company MCQ papers. No live fitted parameters."""
from collections import Counter, OrderedDict
from threading import Lock
import math
import secrets
import unicodedata
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app import models as m
from app.services.ai.fingerprint import compute_text_hash

LEVELS = {"easy": -.75, "medium": 0., "hard": .75}
Level = Literal["easy", "medium", "hard"]


def normalize(value):
    return " ".join(unicodedata.normalize("NFKC", value or "").casefold().split())


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    length: int = Field(ge=3, le=60)
    topics: list[str] = Field(default_factory=list, max_length=20)
    low: Level = "easy"
    high: Level = "hard"
    target_sd: float | None = Field(default=None, ge=.3, le=.8, allow_inf_nan=False)

    @model_validator(mode="after")
    def check(self):
        self.topics = list(dict.fromkeys(map(normalize, self.topics)))
        if any(not t or len(t)>100 for t in self.topics) or len(self.topics)>self.length:
            raise ValueError("Choose valid topics within the question limit")
        if LEVELS[self.low] > LEVELS[self.high]:
            raise ValueError("Difficulty range is reversed")
        return self


def probability(theta, b):
    return 1 / (1 + math.exp(max(-50., min(50., b - theta))))


def estimate(observations):
    """Grid posterior under a standard normal prior. Missing answers add no likelihood."""
    rows = [(b, y) for b, y in observations if y is not None]
    weights = []
    for i in range(-50, 51):
        theta = i / 10
        w = math.exp(-theta**2 / 2)
        for b, y in rows:
            p = probability(theta, b)
            w *= p if y else 1-p
        weights.append((theta,w))
    total = sum(w for _,w in weights)
    mean = sum(t*w for t,w in weights)/total
    return mean, math.sqrt(sum(w*(t-mean)**2 for t,w in weights)/total)


def fit_difficulty(anchors):
    """Offline only. One response per independent anchored examinee, on a fixed logit scale."""
    rows = [(theta,y) for theta,y in anchors.values() if y is not None]
    if len(rows)<200 or min(sum(y for _,y in rows),sum(not y for _,y in rows))<20:
        return None
    if any(not math.isfinite(t) or y not in (0,1) for t,y in rows):
        raise ValueError("Invalid anchor")
    lo, hi = -6., 6.
    for _ in range(40):
        b = (lo+hi)/2
        if sum(probability(t,b)-y for t,y in rows)>0:
            lo = b
        else:
            hi = b
    return (lo+hi)/2


def fingerprint(q):
    return compute_text_hash(normalize(q["question_text"]))


def topic(q):
    return normalize(q.get("category")) or "general"


def difficulty(q):
    raw = normalize(q.get("difficulty"))
    return {"beginner":"easy", "intermediate":"medium", "advanced":"hard"}.get(raw,raw)


def pool(section, policy):
    unique = {}
    for q in section["questions"]:
        level = difficulty(q)
        if level not in LEVELS and (policy.low, policy.high)!=("easy","hard"):
            continue
        if not LEVELS[policy.low]<=LEVELS.get(level,0.)<=LEVELS[policy.high]:
            continue
        if policy.topics and topic(q) not in policy.topics:
            continue
        if q["question_type"]!="mcq" or not normalize(q["question_text"]) or not isinstance(q.get("correct_index"),int):
            continue
        if not 0<=q["correct_index"]<len(q.get("options") or []) or len(q["options"])<2:
            continue
        unique.setdefault(fingerprint(q),q)
    return unique


def parameters(items, anchors=None):
    """Frozen 1PL difficulties. Only offline simulations provide anchored responses."""
    fitted = {}
    values = {}
    for q in items:
        key = str(q["id"])
        b = fit_difficulty((anchors or {}).get(key, {}))
        if b is not None:
            fitted[key] = b
        values[key] = b if b is not None else LEVELS.get(difficulty(q),0.)
    return dict(model="rasch-eap-v1", b=values, fitted_count=len(fitted))


def selection_groups(items, parameters):
    """Index the approved pool once, grouped by normalized topic and frozen difficulty."""
    by_target = {}
    for digest, q in items.items():
        item_id = q["id"]
        target = (topic(q), parameters["b"][str(item_id)])
        by_target.setdefault(target, []).append([item_id,digest])
    return [[skill,b,entries] for (skill,b),entries in by_target.items()]


def choose(groups, counts, overall, skills, seen, minimum=0):
    best, ties = None, []
    available, covered = 0, set()
    for skill,b,entries in groups:
        theta = skills[skill][0] if counts[skill] else overall[0]
        rank = (counts[skill], abs(theta-b))
        if not minimum and best is not None and rank>best:
            continue
        eligible = [item for item in entries if item[1] not in seen]
        if not eligible:
            continue
        available += len(eligible)
        covered.add(skill)
        if best is None or rank<best:
            best, ties = rank, eligible
        elif rank==best:
            ties.extend(eligible)
    if minimum and (available<minimum or set(skills)-covered):
        raise HTTPException(409,"Not enough unseen questions. Ask the company for a fresh question bank.")
    return secrets.choice(ties) if ties else None


# Random key generated only when freezing a new bank. Shared across assignments
# in that batch. No prompts, answers, candidate identifiers or exposure state.
_indexes = OrderedDict()
_index_lock = Lock()


def bank_groups(section, policy, delivery):
    key = delivery.get("bank_key")
    if key:
        with _index_lock:
            if key in _indexes:
                _indexes.move_to_end(key)
                return _indexes[key]
    groups = selection_groups(pool(section,policy), delivery["parameters"])
    if key and len(section["questions"]) <= 5000:
        with _index_lock:
            _indexes[key] = groups
            if len(_indexes)>16:
                _indexes.popitem(last=False)
    return groups


def initialize(sections):
    enabled = [s for s in sections if "adaptive_v1" in (s.get("settings") or {})]
    if not enabled:
        return {}
    if len(sections)!=1 or enabled[0]["section_type"] not in ("technical","aptitude"):
        raise ValueError("Adaptive mode requires one aptitude or technical section.")
    section = enabled[0]
    policy = Policy.model_validate(section["settings"]["adaptive_v1"])
    items = pool(section,policy)
    topics = sorted({topic(q) for q in items.values()})
    if set(policy.topics)-set(topics) or len(topics)>policy.length or len(topics)>20:
        raise ValueError("Check topic names and allow at least one question per topic (maximum 20 topics).")
    if len(items)<policy.length:
        raise ValueError("Add more unique approved MCQs in the selected topics and difficulty range.")
    params = parameters(items.values())
    return {"delivery_v1":dict(policy=policy.model_dump(), topics=topics, ids=[], stop=None,
                               parameters=params, bank_key=secrets.token_hex(16))}


def state(assignment):
    return (assignment.paper_snapshot or {}).get("delivery_v1")


def delivered(snapshot, section):
    delivery = snapshot.get("delivery_v1")
    if not delivery:
        return section
    indexed = {q["id"]:q for q in section["questions"]}
    return dict(section,questions=[dict(indexed[i],question_order=n)
                                  for n,i in enumerate(delivery["ids"],1)])


def progress(assignment):
    d = state(assignment)
    if d:
        return {"position":len(d["ids"]), "limit":d["policy"]["length"]}


def stats(items, answers, topics, parameters):
    by_topic = {t:[] for t in topics}
    all_rows = []
    for q in items:
        row = (parameters["b"][str(q["id"])], answers.get(q["id"]))
        by_topic[topic(q)].append(row)
        all_rows.append(row)
    return estimate(all_rows), {t:estimate(rows) for t,rows in by_topic.items()}


def advance(db, assignment):
    """Called under the assignment lock. Serialize exposure across this candidate's attempts."""
    paper = assignment.paper_snapshot
    d = dict(state(assignment))
    policy = Policy.model_validate(d["policy"])
    section = paper["sections"][0]
    items = delivered(paper,section)["questions"]
    answers = dict(db.query(m.AssessmentAnswer.question_id,m.AssessmentAnswer.is_correct)
                   .filter_by(assignment_id=assignment.id).all())
    overall, skills = stats(items,answers,d["topics"],d["parameters"])
    counts = Counter(map(topic,items))
    reason = None
    if len(items)>=policy.length:
        reason = "question limit"
    elif (policy.target_sd and len(answers)>=5 and overall[1]<=policy.target_sd and
          all(counts[t]>=3 and sd<=policy.target_sd for t,(_,sd) in skills.items())):
        reason = "experimental precision target"
    else:
        db.query(m.User.id).filter_by(id=assignment.candidate_id).with_for_update().one()
        seen = {fingerprint(q) for q in items}
        for (other,) in db.query(m.AssessmentAssignment.paper_snapshot).filter(
                m.AssessmentAssignment.candidate_id==assignment.candidate_id,
                m.AssessmentAssignment.id!=assignment.id,
                m.AssessmentAssignment.started_at.isnot(None)):
            if other and other.get("delivery_v1"):
                seen.update(other["delivery_v1"].get("exposures") or
                            [fingerprint(q) for q in delivered(other,other["sections"][0])["questions"]])
            elif other:
                # A started fixed snapshot disclosed every MCQ at once.
                seen.update(fingerprint(q) for s in other.get("sections",[]) for q in s.get("questions",[])
                            if q.get("question_type")=="mcq")
        groups = bank_groups(section,policy,d)
        selected = choose(groups,counts,overall,skills,seen,0 if items else policy.length)
        if selected is None:
            reason = "unseen pool exhausted"
        else:
            item_id, digest = selected
            d["ids"] = d["ids"] + [item_id]
            d["exposures"] = [fingerprint(q) for q in items] + [digest]
    d["stop"] = reason
    # Replace the outer envelope only. Never change frozen sections or answer keys.
    assignment.paper_snapshot = dict(paper,delivery_v1=d)
    return reason


def report(assignment, answers):
    d = state(assignment)
    paper = assignment.paper_snapshot
    items = delivered(paper,paper["sections"][0])["questions"]
    values = {i:a.is_correct for i,a in answers.items() if a.is_correct is not None}
    overall, skills = stats(items,values,d["topics"],d["parameters"])
    counts = Counter(topic(q) for q in items if q["id"] in values)

    def summary(t, n, estimate):
        # Do not reveal single-item verdicts or company marks.
        return dict(topic=t, answered=n, ability=round(estimate[0],1) if n>=3 else None,
                    uncertainty=round(estimate[1],2) if n>=3 else None)
    method = "Experimental Rasch 1PL · uncalibrated difficulty labels"
    return dict(method=method, model=d["parameters"]["model"],
                stop=d["stop"] or "time limit", missing=len(items)-len(values),
                progression=[difficulty(q) if difficulty(q) in LEVELS else "unknown (medium prior)" for q in items],
                overall=summary("Overall",len(values),overall),
                skills=[summary(t,counts[t],v) for t,v in skills.items()])

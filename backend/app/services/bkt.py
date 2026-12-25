"""Bayesian Knowledge Tracing (Corbett and Anderson, 1995). Pure arithmetic, no I/O.

The hidden state is binary: the candidate either has or has not learned a
concept. P(L) is our belief in "learned". Guess and slip vary with question
format and difficulty (the KT-IDEM extension, Pardos and Heffernan, 2011).

The default numbers are HEURISTIC starting values. They were chosen by hand and
have not been estimated from candidate answers. See ADAPTIVE_LEARNING.md.
"""
from dataclasses import dataclass, field
import json
import math
import os

FORMATS = ("choice","numeric","coding")
LEVELS = ("Beginner","Intermediate","Advanced")

GUESS = {"choice":(.30,.22,.15), "numeric":(.20,.15,.10), "coding":(.05,.03,.02)}
SLIP = (.05,.10,.20)


def _probability(name, value):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not 0<=value<=1:
        raise ValueError(f"{name} must be a probability")
    return float(value)


@dataclass(frozen=True)
class Parameters:
    prior: float = .25          # P(L0)
    learn: float = .10          # P(T)
    guess: dict = field(default_factory=lambda: GUESS)   # P(G) by format and level
    slip: tuple = SLIP          # P(S) by level
    version: str = "bkt-heuristic-v1"
    source: str = "heuristic"   # or "trained"

    def __post_init__(self):
        _probability("prior",self.prior)
        _probability("learn",self.learn)
        for kind in FORMATS:
            for i in range(3):
                g,s = _probability("guess",self.guess[kind][i]),_probability("slip",self.slip[i])
                if g+s>=1:
                    # Otherwise a correct answer would lower the estimate.
                    raise ValueError("Guess plus slip must stay below 1")
        if self.source not in ("heuristic","trained"):
            raise ValueError("Unknown parameter source")

    def item(self, kind, level):
        i = LEVELS.index(level)
        return self.guess[kind][i], self.slip[i]


def load():
    """Defaults, or a reviewed JSON file named by BKT_PARAMETERS_FILE."""
    path = os.getenv("BKT_PARAMETERS_FILE","").strip()
    if not path:
        return Parameters()
    with open(path,encoding="utf-8") as handle:
        data = json.load(handle)
    return Parameters(**{k:tuple(v) if k=="slip" else v for k,v in data.items()})


def predict(p, guess, slip):
    """P(correct) before the answer is seen."""
    return p*(1-slip) + (1-p)*guess


def posterior(p, correct, guess, slip):
    """Bayes' rule for one observed answer."""
    known = p*((1-slip) if correct else slip)
    unknown = (1-p)*(guess if correct else 1-guess)
    total = known+unknown
    # The observation was impossible under the model. Keep the prior belief.
    return p if total==0 else known/total


def transition(p, learn):
    return p + (1-p)*learn


def update(p, correct, guess, slip, learn):
    for name,value in (("knowledge",p),("guess",guess),("slip",slip),("learn",learn)):
        _probability(name,value)
    after = posterior(p,correct,guess,slip)
    # Rounding can exceed 1 by one ulp.
    return after, min(1.,max(0.,transition(after,learn)))


def entropy(p):
    return 0. if p<=0 or p>=1 else -p*math.log2(p)-(1-p)*math.log2(1-p)


def information(p, guess, slip):
    """Expected bits about mastery from one question (mutual information)."""
    return max(0.,entropy(predict(p,guess,slip)) - p*entropy(slip) - (1-p)*entropy(guess))


def replay(observations, params=None):
    """Deterministic trace. Each item needs correct, kind and level, in time order."""
    params = params or load()
    p, trace = params.prior, []
    for row in observations:
        guess,slip = params.item(row["kind"],row["level"])
        expected = predict(p,guess,slip)
        after,nxt = update(p,row["correct"],guess,slip,params.learn)
        trace.append(dict(before=p,predicted=expected,posterior=after,after=nxt,guess=guess,slip=slip))
        p = nxt
    return p, trace

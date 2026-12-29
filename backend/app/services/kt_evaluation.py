"""Offline, prequential evaluation of next-answer predictions. Standard library only.

Leakage controls: a predictor receives a question without its outcome, its output is
stored, and only then is the outcome revealed. Parameters are fitted on answers
before one global cutoff. Metrics use later answers only.
"""
from collections import defaultdict, deque
from itertools import product
import math
import random
from app.services import bkt

ARCHETYPES = {
    # prior and learn drive the BKT world. ability and growth drive the logistic world.
    "beginner":      dict(prior=.08,learn=.12,ability=-1.4,growth=.16,noise=.3,forget=.01),
    "fast learner":  dict(prior=.25,learn=.35,ability=-.6,growth=.45,noise=.3,forget=.005),
    "slow learner":  dict(prior=.12,learn=.04,ability=-1.0,growth=.05,noise=.3,forget=.01),
    "inconsistent":  dict(prior=.40,learn=.12,ability=.2,growth=.12,noise=1.6,forget=.01,careless=.35),
    "misconception": dict(prior=.30,learn=.15,ability=-.2,growth=.20,noise=.3,forget=.01,stuck=2),
}
QUESTION = ("candidate","concept","kind","level","time")


def simulate(world, seed, per_archetype=40, concepts=5, answers=12):
    """Synthetic candidates. The logistic world deliberately breaks BKT's assumptions."""
    if world not in ("bkt","logistic"):
        raise ValueError("Unknown world")
    rng, rows, params = random.Random(f"{world}:{seed}"), [], bkt.Parameters()
    for name,a in ARCHETYPES.items():
        for i in range(per_archetype):
            order = [c for c in range(concepts) for _ in range(answers)]
            rng.shuffle(order)
            known = [rng.random()<a["prior"] for _ in range(concepts)]
            ability = [rng.gauss(a["ability"],.5) for _ in range(concepts)]
            seen, day, last = [0]*concepts, rng.uniform(0,3), [0.]*concepts
            careless = False
            for step,c in enumerate(order):
                if step%6==0:
                    day += rng.uniform(.5,2.5)
                    careless = rng.random()<a.get("careless",0)
                kind = rng.choice(("choice","choice","numeric"))
                level = bkt.LEVELS[min(2,seen[c]//4)] if rng.random()<.7 else rng.choice(bkt.LEVELS)
                stuck = c<a.get("stuck",0) and seen[c]<answers*.7   # A misconception resists practice.
                guess,slip = params.item(kind,level)
                if world=="bkt":
                    p = (1-slip) if known[c] and not stuck else guess
                    known[c] = known[c] or (not stuck and rng.random()<a["learn"])
                else:
                    ability[c] -= a["forget"]*(day-last[c])
                    x = ability[c]+rng.gauss(0,a["noise"])-(bkt.LEVELS.index(level)-1)*.9-(1.8 if stuck else 0)
                    p = .2+.75/(1+math.exp(-1.4*x))
                    ability[c] += 0 if stuck else a["growth"]
                if careless:
                    p *= .5
                last[c] = day
                seen[c] += 1
                rows.append(dict(candidate=f"{name}-{i}",group=name,concept=c,kind=kind,level=level,
                                 time=day+step*1e-4,correct=rng.random()<p))
    return sorted(rows,key=lambda r:(r["time"],r["candidate"],r["concept"]))


class Historical:
    """Running accuracy on this concept, backed off to the candidate's overall accuracy."""
    name = "Historical accuracy"

    def __init__(self):
        self.concept, self.overall = defaultdict(lambda:[0,0]),defaultdict(lambda:[0,0])

    def predict(self, q):
        right,n = self.overall[q["candidate"]]
        base = (right+1)/(n+2)
        right,n = self.concept[q["candidate"],q["concept"]]
        return (right+2*base)/(n+2)

    def observe(self, q, correct):
        for cell in (self.overall[q["candidate"]],self.concept[q["candidate"],q["concept"]]):
            cell[0] += correct
            cell[1] += 1


class Moving:
    """Mean of the last five answers on the concept, with the same backoff."""
    name = "Moving average (5)"

    def __init__(self):
        self.recent = defaultdict(lambda:deque(maxlen=5))
        self.overall = defaultdict(lambda:deque(maxlen=5))

    def predict(self, q):
        window = self.overall[q["candidate"]]
        base = (sum(window)+1)/(len(window)+2)
        window = self.recent[q["candidate"],q["concept"]]
        return (sum(window)+2*base)/(len(window)+2)

    def observe(self, q, correct):
        self.recent[q["candidate"],q["concept"]].append(correct)
        self.overall[q["candidate"]].append(correct)


class Tracing:
    def __init__(self, params=None, name="BKT (heuristic)", flat=False):
        self.params, self.name, self.flat = params or bkt.Parameters(),name,flat
        self.state = {}

    def item(self, q):
        # The flat variant ignores question features, as the baselines do.
        return (.22,.10) if self.flat else self.params.item(q["kind"],q["level"])

    def predict(self, q):
        return bkt.predict(self.state.get((q["candidate"],q["concept"]),self.params.prior),*self.item(q))

    def observe(self, q, correct):
        key = q["candidate"],q["concept"]
        _,self.state[key] = bkt.update(self.state.get(key,self.params.prior),correct,*self.item(q),self.params.learn)


def prequential(rows, model):
    """Predict, store, then reveal. Rows must be in time order."""
    out, clock = [], -math.inf
    for r in rows:
        if r["time"]<clock:
            raise ValueError("Rows must be in time order")
        clock = r["time"]
        question = {k:r[k] for k in QUESTION}      # The outcome is not passed to predict.
        p = model.predict(question)
        out.append(p)
        model.observe(question,bool(r["correct"]))
    return out


def loss(p, y):
    p = min(1-1e-6,max(1e-6,p))
    return -math.log(p if y else 1-p)


def auc(ps, ys):
    """Rank statistic with ties. Undefined when only one outcome occurs."""
    positive = sum(ys)
    negative = len(ys)-positive
    if not positive or not negative:
        return None
    order, total, i = sorted(range(len(ps)),key=ps.__getitem__),0.,0
    while i<len(order):
        j = i
        while j+1<len(order) and ps[order[j+1]]==ps[order[i]]:
            j += 1
        total += sum(ys[order[k]] for k in range(i,j+1))*((i+j)/2+1)
        i = j+1
    return (total-positive*(positive+1)/2)/(positive*negative)


def calibration(ps, ys, bins=10):
    """Expected calibration error over equal-width bins, plus the bins."""
    cells = defaultdict(list)
    for p,y in zip(ps,ys):
        cells[min(bins-1,int(p*bins))].append((p,y))
    table = [dict(low=k/bins,n=len(v),predicted=sum(p for p,_ in v)/len(v),observed=sum(y for _,y in v)/len(v))
             for k,v in sorted(cells.items())]
    return sum(b["n"]*abs(b["predicted"]-b["observed"]) for b in table)/len(ps),table


def metrics(ps, ys):
    if not ps:
        return None
    ece,_ = calibration(ps,ys)
    return dict(n=len(ps),log_loss=sum(map(loss,ps,ys))/len(ps),brier=sum((p-y)**2 for p,y in zip(ps,ys))/len(ps),
                auc=auc(ps,ys),ece=ece)


def fit(rows):
    """Grid search on the training period only. Returns trained parameters."""
    best = None
    for prior,learn,g,s in product((.1,.25,.4),(.02,.05,.1,.2,.3),(.7,1,1.3),(.5,1,1.5)):
        params = bkt.Parameters(prior=prior,learn=learn,guess={k:tuple(round(x*g,4) for x in v) for k,v in bkt.GUESS.items()},
            slip=tuple(round(x*s,4) for x in bkt.SLIP),version="bkt-grid-fit",source="trained")
        score = sum(loss(p,r["correct"]) for p,r in zip(prequential(rows,Tracing(params)),rows))
        if best is None or score<best[0]:
            best = score,params
    return best[1]


def interval(rows, first, second, seed, rounds=500):
    """95% interval of the log-loss difference, resampling whole candidates."""
    groups = defaultdict(lambda:[0.,0])
    for r,a,b in zip(rows,first,second):
        cell = groups[r["candidate"]]
        cell[0] += loss(a,r["correct"])-loss(b,r["correct"])
        cell[1] += 1
    cells, rng, values = list(groups.values()),random.Random(seed),[]
    for _ in range(rounds):
        sample = rng.choices(cells,k=len(cells))
        values.append(sum(c[0] for c in sample)/sum(c[1] for c in sample))
    values.sort()
    return values[int(.025*rounds)],values[int(.975*rounds)-1]


def evaluate(rows, seed=0, train=.6, fitted=True):
    """Warm every model on all history. Score only answers after the cutoff."""
    rows = sorted(rows,key=lambda r:(r["time"],str(r["candidate"]),str(r["concept"])))
    cutoff = rows[int(len(rows)*train)]["time"]
    early = [r for r in rows if r["time"]<cutoff]
    models = [Historical(),Moving(),Tracing(flat=True,name="BKT without item features"),Tracing()]
    params = None
    if fitted:
        params = fit(early)
        models.append(Tracing(params,"BKT (fitted on the training period)"))
    test = [i for i,r in enumerate(rows) if r["time"]>=cutoff]
    later = [rows[i] for i in test]
    ys = [r["correct"] for r in later]
    results, held = {}, {}
    for model in models:
        ps = prequential(rows,model)
        held[model.name] = [ps[i] for i in test]
        results[model.name] = metrics(held[model.name],ys)
        results[model.name]["groups"] = {g:metrics([p for p,r in zip(held[model.name],later) if r["group"]==g],
            [r["correct"] for r in later if r["group"]==g]) for g in sorted({r["group"] for r in later})}
    base = "Historical accuracy"
    for name in results:
        if name!=base:
            results[name]["difference"] = interval(later,held[name],held[base],seed)
    return dict(candidates=len({r["candidate"] for r in rows}),train=len(early),test=len(later),cutoff=cutoff,
        base_rate=sum(ys)/len(ys),results=results,
        fitted=dict(prior=params.prior,learn=params.learn,guess=params.guess,slip=params.slip) if params else None)

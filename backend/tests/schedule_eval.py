"""Greedy planning against the integer program, on synthetic calendars. No database, no real people.

    ./venv/Scripts/python.exe -m tests.schedule_eval       (from backend, about one minute)

Both planners get the same options and the same costs, so the difference is the search alone.
Conflicts are counted by `optimizer.conflicts`, which shares no code with either planner.
"""
import random
import sys
from collections import defaultdict
from statistics import mean

if __name__=="__main__":
    sys.path[:0] = ["."]

from app.services.hiring import optimizer as opt

# name: candidates, interviewers, panel, rooms, days, free windows of a candidate, share of an interviewer's day that is taken, runs
CASES = {"6 people, open calendars":(6,3,1,0,5,5,.2,6),"15 people, open calendars":(15,4,1,0,5,4,.3,6),"15 people, tight calendars":(15,2,1,0,3,1,.5,6),"20 panels of two, two rooms":(20,4,2,2,5,2,.4,6),"30 people, tight calendars":(30,4,1,0,4,1,.5,6),"60 people, five days":(60,8,1,0,5,3,.4,3)}
OPEN, CLOSE = 36, 72          # 09:00 to 18:00 in quarter hours


def world(case, seed):
    people, staff, panel, rooms, days, windows, taken, _ = case
    rnd = random.Random(f"{case}{seed}")
    free, likes = defaultdict(set), defaultdict(set)
    for c in range(people):
        for _ in range(windows):
            d,a = rnd.randrange(days),rnd.randrange(OPEN,CLOSE-10)
            free["candidate",c] |= {d*96+k for k in range(a,min(CLOSE,a+rnd.randrange(6,16)))}
        likes["candidate",c] = {t for t in free["candidate",c] if t%96<48}
    for i in range(staff):
        for d in range(days):
            busy = set()
            while len(busy)<(CLOSE-OPEN)*taken:
                a = rnd.randrange(OPEN,CLOSE-3)
                busy |= set(range(a,a+4))
            free["interviewer",i] |= {d*96+k for k in range(OPEN,CLOSE) if k not in busy}
        likes["interviewer",i] = {t for t in free["interviewer",i] if t%96>=48}
    for q in range(rooms):
        free["room",q] = {d*96+k for d in range(days) for k in range(OPEN,CLOSE)}
    memo = {}

    def fits(who, minutes, buffer):
        key = who,minutes,buffer
        if key not in memo:
            b,n = opt.ticks(buffer),opt.ticks(minutes)
            memo[key] = {t:float(t in likes[who]) for t in sorted(free[who]) if all(k in free[who] for k in range(t-b,t+n+b))}
        return memo[key]
    from itertools import combinations
    panels = list(combinations(range(staff),panel))
    asked = [dict(id=c,candidate=c,minutes=45,buffer=0,panels=panels,rooms=list(range(rooms)) or [None],after=OPEN) for c in range(people)]
    return asked,fits,days*96,free,memo


def cost(asked, fits, horizon, plan):
    """The value of the objective, computed again from the plan."""
    total, load, days = 0., defaultdict(int), set()
    for r in asked:
        if r["id"] in plan:
            total += opt.GAIN-next(o[3] for o in opt.options(r,fits,horizon) if o[:3]==plan[r["id"]])
            for i in plan[r["id"]][1]:
                load[i] += 1
                days.add((i,plan[r["id"]][0]//96))
    return total-opt.DAYS*len(days)-opt.LOAD*max(load.values(),default=0)


def repair(asked, fits, horizon, free, memo, plan):
    """The busiest interviewer loses a whole day. How many other interviews move?"""
    load = defaultdict(int)
    for t,panel,_ in plan.values():
        for i in panel:
            load[i,t//96] += 1
    who,day = max(load,key=lambda k:(load[k],k))
    free["interviewer",who] = {t for t in free["interviewer",who] if t//96!=day}
    memo.clear()
    out = {}
    hit = {x for x,(t,p,_) in plan.items() if who in p and t//96==day}
    for name in ("constraint","greedy","greedy, no memory"):
        now = [dict(r,current=plan.get(r["id"]) if name!="greedy, no memory" else None) for r in asked]
        new = (opt.solve if name=="constraint" else opt.greedy)(now,fits,horizon)["plan"]
        assert opt.conflicts(now,new)==0
        out[name] = (len(new),sum(new.get(x)!=plan[x] for x in plan if x not in hit))
    return len(hit),out


def main():
    print(f"{'case':32}{'planner':12}{'scheduled':>10}{'wait days':>10}{'imbalance':>10}{'conflicts':>10}{'objective':>10}{'median s':>9}{'worst s':>9}{'optimal':>8}")
    fixes = defaultdict(list)
    for name,case in CASES.items():
        rows = defaultdict(list)
        for seed in range(case[-1]):
            asked,fits,horizon,free,memo = world(case,seed)
            for who,run in (("greedy",opt.greedy),("constraint",opt.solve)):
                found = run(asked,fits,horizon)
                q = opt.quality(asked,found["plan"],horizon)
                rows[who].append(dict(q,seconds=found["seconds"],optimal=found["status"]=="optimal",value=cost(asked,fits,horizon,found["plan"])))
            if "60" not in name:
                hit,out = repair(asked,fits,horizon,free,memo,found["plan"])
                for k,(n,moved) in out.items():
                    fixes[k].append((n,moved,hit,len(asked)))
        for who,r in rows.items():
            m = lambda k: mean(x[k] or 0 for x in r)
            s = sorted(x["seconds"] for x in r)
            print(f"{name:32}{who:12}{m('share'):>10.1%}{m('waiting_days'):>10.2f}{m('imbalance'):>10.2f}{sum(x['conflicts'] for x in r):>10}{m('value')/case[0]:>10.1f}{s[len(s)//2]:>9.3f}{s[-1]:>9.3f}{sum(x['optimal'] for x in r) if who=='constraint' else '-':>8}")
        assert all(a["value"]<=b["value"]+1 for a,b in zip(rows["greedy"],rows["constraint"]) if b["optimal"])
    print("\nAn interviewer loses their busiest day. The affected interviews must move; the figure is how many others moved as well.")
    for k,v in fixes.items():
        print(f"  {k:20} scheduled {mean(n/a for n,_,_,a in v):.1%}   others moved {sum(m for _,m,_,_ in v)} (directly affected: {sum(h for _,_,h,_ in v)}, plans: {len(v)})")


if __name__=="__main__":
    main()

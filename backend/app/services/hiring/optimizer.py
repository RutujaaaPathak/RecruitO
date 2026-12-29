"""Interview scheduling as a mixed integer program, solved exactly by HiGHS through SciPy.

Time is divided into quarter hours. For interview r, start s, panel p and room q:

    x[r,s,p,q] = 1 when the interview is planned so. Only starts inside everybody's own hours get a variable.
    z[i,d]     = 1 when interviewer i has an interview on day d
    L          = the largest number of planned interviews of one interviewer

    maximise   sum over r of 1000 x  -  waiting (0..30)  -  preferences missed (0..20)  -  moved (60)  -  4 z  -  6 L
    so that    sum of x for each r                      <= 1
               sum of x covering a quarter hour         <= 1   for each candidate, interviewer and room
               x[r,s,p,q]                               <= z[i,day of s] for each interviewer i in p
               interviews of i                          <= L

One more scheduled interview is always worth more than any mix of the soft goals of a plan of this size.
OR-Tools would need a downgrade of protobuf here, and HiGHS solves the same model exactly.
"""
from collections import defaultdict
from time import perf_counter

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_array

STEP = 15
DAY = 96
GAIN, WAIT, WISH, MOVED, DAYS, LOAD = 1000., 30., 20., 60., 4., 6.


def ticks(minutes):
    return -(-minutes//STEP)


def options(r, fits, horizon):
    """[(start, panel, room, soft cost)] that respect everybody's hours and existing bookings.

    r has id, candidate, minutes, buffer, panels [tuple], rooms [id or None], after (tick) and current (start, panel, room) or None.
    fits(person, minutes, buffer) gives {start tick: 1 if the time suits them, else 0}."""
    out = []
    own = fits(("candidate",r["candidate"]),r["minutes"],r["buffer"])
    for panel in r["panels"]:
        people = [fits(("interviewer",i),r["minutes"],r["buffer"]) for i in panel]
        for q in r["rooms"]:
            free = fits(("room",q),r["minutes"],r["buffer"]) if q is not None else None
            for t,likes in own.items():
                if t<r["after"] or any(t not in f for f in people) or free is not None and t not in free:
                    continue
                wishes = likes+sum(f[t] for f in people)
                cost = WAIT*(t-r["after"])/max(1,horizon)+WISH*(1-wishes/(1+len(people)))
                if r.get("current") and (t,tuple(panel),q)!=r["current"]:
                    cost += MOVED
                out.append((t,tuple(panel),q,cost))
    return out


def covered(r, t):
    b = ticks(r["buffer"])
    return range(t-b,t+ticks(r["minutes"])+b)


def solve(requests, fits, horizon, seconds=10.):
    """{plan, status, gap, seconds}. `plan` maps a request id to (start, panel, room)."""
    began = perf_counter()
    choice = [(r,o) for r in requests for o in options(r,fits,horizon)]
    if not choice:
        return dict(plan={},status="infeasible" if requests else "optimal",gap=None,seconds=round(perf_counter()-began,3),variables=0)
    people = sorted({i for r in requests for p in r["panels"] for i in p})
    days = sorted({(i,o[0]//DAY) for _,o in choice for i in o[1]})
    place = {d:len(choice)+n for n,d in enumerate(days)}
    top, size = len(choice)+len(days), len(choice)+len(days)+1
    cost = np.zeros(size)
    rows = defaultdict(list)
    for n,(r,o) in enumerate(choice):
        cost[n] = o[3]-GAIN
        rows["once",r["id"]].append((n,1))
        for k in covered(r,o[0]):
            rows["candidate",r["candidate"],k].append((n,1))
            for i in o[1]:
                rows["person",i,k].append((n,1))
            if o[2] is not None:
                rows["room",o[2],k].append((n,1))
        for i in o[1]:
            rows["load",i].append((n,1))
            rows["day",i,o[0]//DAY,r["id"]].append((n,1))
    for d,n in place.items():
        cost[n] = DAYS
    cost[top] = LOAD
    # A quarter hour that only one interview can use needs no constraint, and equal rows are kept once.
    upper, a, b, v, seen = [], [], [], [], set()
    for key,items in rows.items():
        if key[0] in ("candidate","person","room"):
            sign = frozenset(n for n,_ in items)
            if len({choice[n][0]["id"] for n in sign})<2 or sign in seen:
                continue
            seen.add(sign)
        extra = [(top,-1)] if key[0]=="load" else [(place[key[1],key[2]],-1)] if key[0]=="day" else []
        for n,x in items+extra:
            a.append(len(upper)); b.append(n); v.append(x)
        upper.append(0 if extra else 1)
    whole = np.ones(size)
    limit = np.ones(size)
    limit[top] = len(requests)
    found = milp(cost,constraints=LinearConstraint(coo_array((v,(a,b)),shape=(len(upper),size)).tocsr(),-np.inf,np.array(upper,float)),integrality=whole,bounds=Bounds(0,limit),options=dict(time_limit=seconds,mip_rel_gap=1e-4))
    plan = {}
    if found.x is not None:
        plan = {r["id"]:o[:3] for n,(r,o) in enumerate(choice) if found.x[n]>.5}
    return dict(plan=plan,status="optimal" if found.status==0 else "time limit" if found.x is not None else "no plan found",gap=float(found.mip_gap) if found.x is not None and found.mip_gap is not None else None,seconds=round(perf_counter()-began,3),variables=len(choice))


def greedy(requests, fits, horizon):
    """The baseline: one interview after the other, each at its cheapest remaining option."""
    began, used, plan = perf_counter(), set(), {}
    for r in requests:
        for t,panel,q,_ in sorted(options(r,fits,horizon),key=lambda o:(o[3],o[0])):
            need = {(k,x) for x in covered(r,t) for k in [("candidate",r["candidate"]),*(("interviewer",i) for i in panel),*([("room",q)] if q is not None else [])]}
            if not need&used:
                used |= need
                plan[r["id"]] = (t,panel,q)
                break
    return dict(plan=plan,status="heuristic",gap=None,seconds=round(perf_counter()-began,3))


def conflicts(requests, plan):
    """Independent check of a plan. Used by the tests, the benchmark and before anything is shown."""
    by, used, n = {r["id"]:r for r in requests},{},0
    for x,(t,panel,q) in plan.items():
        for k in covered(by[x],t):
            for who in [("candidate",by[x]["candidate"]),*(("interviewer",i) for i in panel),*([("room",q)] if q is not None else [])]:
                n += used.setdefault((who,k),x)!=x
    return n


def quality(requests, plan, horizon):
    by = {r["id"]:r for r in requests}
    load = defaultdict(int)
    for _,panel,_ in plan.values():
        for i in panel:
            load[i] += 1
    people = {i for r in requests for p in r["panels"] for i in p}
    waits = [(t-by[x]["after"])/DAY for x,(t,_,_) in plan.items()]
    return dict(scheduled=len(plan),share=round(len(plan)/len(requests),3) if requests else None,waiting_days=round(sum(waits)/len(waits),2) if waits else None,
        imbalance=max((load[i] for i in people),default=0)-min((load[i] for i in people),default=0),interviewer_days=len({(i,t//DAY) for t,p,_ in plan.values() for i in p}),conflicts=conflicts(requests,plan))

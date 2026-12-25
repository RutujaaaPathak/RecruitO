"""Deterministic skill sequencing and capacity planning. All time is in minutes."""
from datetime import timedelta
from collections import defaultdict, deque
import heapq
import math

URGENCY = {"Improve":4,"Missing":3,"Verify":2,"Demonstrated":0,"Optional advanced":-1}
EFFORT = {"Improve":.8,"Missing":1,"Verify":.55,"Demonstrated":.2,"Optional advanced":1}


def order_topics(topics, settings):
    graph = {k:set(v["prerequisites"]) for k,v in topics.items()}
    # Portfolio and interview milestones follow all scheduled learning.
    portfolio = "Portfolio project"
    if portfolio in graph:
        graph[portfolio].update(set(graph)-{portfolio,"Interview preparation"})
    children = defaultdict(list)
    for n,deps in graph.items():
        if not deps.issubset(graph):
            raise ValueError("Unknown prerequisite")
        for dep in deps:
            children[dep].append(n)
    ready = []
    for n,t in topics.items():
        factor = {"Beginner":1.2,"Intermediate":1,"Experienced":.9}[settings["level"]]
        if t["category"]=="Milestone":
            factor = 1
        minutes = 30*math.ceil(2*t["hours"]*factor*EFFORT[t["gap"]])
        if t["category"]=="Milestone" or n=="Quantitative reasoning":
            minutes=t["hours"]*60
        score = (10*t["importance"] + 5*URGENCY[t["gap"]] + 3*len(children[n])
                 + 10*t["fraction"] - minutes/240)
        t.update(minutes=minutes,priority=round(score,2),prerequisites=sorted(graph[n]))
        if not graph[n]:
            heapq.heappush(ready,(-t["priority"],n))
    ordered = []
    while ready:
        _,n = heapq.heappop(ready)
        ordered.append(topics[n])
        for child in children[n]:
            graph[child].remove(n)
            if not graph[child]:
                heapq.heappush(ready,(-topics[child]["priority"],child))
    if len(ordered)!=len(topics):
        raise ValueError("Circular prerequisites")
    return ordered


def schedule(topics, settings, start, previous, anchor=None, spent=0):
    """Lay out sessions from start. A replan passes the original anchor day, which
    keeps the weekly rhythm, and the minutes already studied on the first day."""
    from datetime import date
    daily,days = int(settings["hours"]*60),settings["days"]
    target = date.fromisoformat(settings["target"])
    shift = (start-(anchor or start)).days%7
    # Study days are the first ones of each seven-day block from the anchor.
    skipped = min(days,shift)
    def study(end):
        span = max(0,end+shift)
        return (span//7)*days+min(days,span%7)-skipped
    offset = min(spent,daily) if shift<days else 0
    capacity = max(0,daily*max(0,study((target-start).days+1))-offset)
    used,total = offset,0
    tasks = []
    finish = start
    for t in topics:
        left = t["minutes"]
        total += left
        credit,active_minutes = previous.get(t["name"],(0,()))
        # Resume each started session before pending work. Respect the new
        # daily budget even when a session must span multiple days.
        active = deque(active_minutes)
        steps = []
        t["carried"]=0
        while left:
            if credit:
                minutes = min(left,credit,60)
                credit -= minutes
                t["carried"]+=1
                status = "completed"
                day = start
            else:
                index,remainder = divmod(used,daily)
                index += skipped
                day = start+timedelta(days=(index//days)*7+index%days-shift)
                finish=day
                minutes=min(left,daily-remainder,60)
                status="in_progress" if active else "pending"
                if active:
                    minutes=min(minutes,active[0])
                    active[0]-=minutes
                    if not active[0]:
                        active.popleft()
                used += minutes
            steps.append(dict(day=day,minutes=minutes,status=status))
            left -= minutes
        tasks.append(steps)
    return dict(start=str(start),finish=str(finish),capacity=capacity,total=total,
                remaining=used-offset,shortfall=max(0,used-offset-capacity)),tasks


def progress(rows):
    total = sum(t.minutes for t in rows)
    done = sum(t.minutes for t in rows if t.status=="completed")
    return dict(completed=done,percent=(100*done//total if total else 0))

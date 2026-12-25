"""Synchronized API clients for the opt-in live coding browser test."""
import os
from collections import Counter, defaultdict
from contextlib import contextmanager, nullcontext
from threading import Event, Thread
from math import ceil
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import perf_counter
from urllib.parse import urlsplit

import httpx
from playwright.sync_api import expect

from app import models as m
from app.auth import create_access_token
from app.database import SessionLocal, engine

STANDARD = {
    "python": """import sys
a=list(map(int,sys.stdin.read().split()))[1:]
s=b=a[0]
for x in a[1:]:
    s=max(x,x+s)
    b=max(b,s)
print(b)
""",
    "java": """import java.util.Scanner;
public class Main {public static void main(String[] args){
Scanner in=new Scanner(System.in);
int n=in.nextInt();
long s=in.nextLong(),b=s;
while(--n>0){long x=in.nextLong();s=Math.max(x,x+s);b=Math.max(b,s);}
System.out.println(b);}}
""",
    "cpp": """#include <iostream>
#include <algorithm>
using namespace std;
int main(){int n;long long s,x;cin>>n>>s;long long b=s;
while(--n>0){cin>>x;s=max(x,x+s);b=max(b,s);}
cout<<b<<endl;}
"""}
WRONG = {"python":'print("incorrect")',
         "java":'public class Main {public static void main(String[] args){System.out.println("incorrect");}}',
         "cpp":'#include <iostream>\nint main(){std::cout<<"incorrect";}'}


def cohort(programs):
    cases = {}
    for uid, language, code in programs:
        cases[uid] = (language,code,100)
        cases[uid+1] = (language,code.replace("best","peak"),100)
    for uid in range(26,120):
        language = tuple(STANDARD)[(uid-26)%3]
        cases[uid] = ((language,STANDARD[language],100) if uid < 110
                      else (language,WRONG[language],0))
    return cases


@contextmanager
def monitor(nodes):
    import psutil
    ports = [urlsplit(url).port for url,_ in nodes]
    listeners = {c.laddr.port:c.pid for c in psutil.net_connections(kind="tcp4")
                 if c.status == psutil.CONN_LISTEN and c.laddr.port in ports}
    servers = [psutil.Process(listeners[p]) for p in ports]
    assert len({p.pid for p in servers})==3
    wsl = [p for p in psutil.process_iter(["name"]) if p.info["name"]=="vmmemWSL"]
    samples = []
    stop = Event()
    def sample():
        metrics = [p.memory_info() for p in servers]
        values = [m.rss for m in metrics]
        values.extend([sum(values),sum(m.private for m in metrics),
                       sum(p.memory_info().rss for p in wsl),psutil.virtual_memory().available])
        samples.append([round(v/1048576,1) for v in values])
    def loop():
        while not stop.wait(5):
            sample()
    sample()
    print("MEM MiB per API RSS, combined RSS, private, WSL, host available",samples[0])
    worker=Thread(target=loop,daemon=True)
    worker.start()
    try:
        yield samples
    finally:
        stop.set()
        worker.join()
        sample()
        print("MEM samples",len(samples),"end",samples[-1],"maxima",list(map(max,zip(*samples))),
              "min host available",min(s[-1] for s in samples))


def load(login, origin, api, fixture, programs, *, nodes):
    endurance = os.getenv("SIM_ENDURANCE")=="1"
    with monitor(nodes) if endurance else nullcontext([]) as samples:
        _exercise(login,origin,api,fixture,programs,nodes,samples)


def _exercise(login,origin,api,fixture,programs,nodes,samples):
    assert engine.url.username=="testonly" and engine.url.database=="postgres"
    assert urlsplit(api).hostname=="127.0.0.1" and urlsplit(api).port!=8000
    assert nodes[0][0]==api
    assert all(urlsplit(addr).hostname=="127.0.0.1" and urlsplit(addr).port!=8000 for addr,_ in nodes)
    routes=[addr for addr,slots in nodes for _ in range(slots)]
    rounds = 10 if samples else (3 if len(nodes)>1 else 1)
    latencies = defaultdict(list)
    java_grades = Counter()
    traffic = Counter()
    rotation = 0
    exam,qid,initial = fixture
    cases = cohort(programs)
    assert len(cases)==100
    with SessionLocal() as db:
        headers = {u.id:{"Authorization":"Bearer "+create_access_token(dict(id=u.id,sub=u.email))}
                   for u in db.query(m.User).all()}
        assignments = {a.candidate_id:a.id for a in db.query(m.AssessmentAssignment).filter_by(assessment_id=exam)}
    assert assignments.keys()==cases.keys()
    print("LOAD languages",dict(Counter(x[0] for x in cases.values())))
    base = f"/me/assessments/{exam}"
    start=perf_counter()
    with httpx.Client(base_url=api,trust_env=False,timeout=600,
                      limits=httpx.Limits(max_connections=100,max_keepalive_connections=0)) as client, \
         ThreadPoolExecutor(max_workers=100) as pool:
        def wave(action, status=200, method="POST", path=None):
            nonlocal rotation
            rotation += 1
            targets = {uid:routes[(index + 3*rotation) % len(routes)] for index,uid in enumerate(cases)}
            traffic.update(targets.values())
            barrier = Barrier(100,timeout=30)
            retries = []
            def send(uid):
                lang,code,score = cases[uid]
                payload = dict(language=lang,code=code,question_id=qid) if action in ("samples","answers") else None
                barrier.wait()
                now=perf_counter()
                try:
                    def request():
                        return client.request(method,targets[uid]+(path or base+"/"+action),headers=headers[uid],json=payload)
                    try:
                        res=request()
                    except (httpx.ReadError,httpx.RemoteProtocolError) as exc:
                        if action!="samples":
                            raise
                        retries.append(type(exc).__name__)
                        res=request()
                    elapsed=perf_counter()-now
                    if res.status_code!=status:
                        return res.status_code,elapsed,False
                    data=res.json()
                    ok=True
                    if action=="start":
                        ok=data["attempt_id"]==assignments[uid] and "hidden_cases" not in res.text
                    elif action=="samples":
                        ok=data["examples"]==["passed" if score else "wrong_answer"]*2
                        if not ok:
                            known = {"passed","wrong_answer","compile_error","runtime_error","timeout"}
                            print("LOAD unexpected sample",uid,lang,[s if s in known else "unknown" for s in data["examples"]])
                    elif action=="answers" and status==200:
                        ok=data["question_id"]==qid and not set(data).intersection(
                            {"score","results","hidden_cases","passed_cases","total_cases"})
                    elif action=="submit":
                        ok=data["answered_count"]==1 and data["status"]=="submitted" and data["attempt_id"]==assignments[uid]
                    elif status==403:
                        ok="pairs" not in res.text and "def maximum" not in res.text
                    return res.status_code,elapsed,ok
                except Exception as exc:
                    return type(exc).__name__,perf_counter()-now,False
            before=perf_counter()
            results=list(pool.map(send,cases))
            times=sorted(t for _,t,_ in results)
            if samples and action in ("answers","samples") and status==200:
                latencies[action].extend(times)
                java = sorted(t for uid,(_,t,_) in zip(cases,results) if cases[uid][0]=="java")
                latencies["java-"+action].extend(java)
                print("JAVA",action,"p50/p95/max",round(java[16],2),round(java[31],2),round(java[-1],2))
            bad=[uid for uid,(_,_,ok) in zip(cases,results) if not ok]
            print("LOAD",action,dict(Counter(r[0] for r in results)),"wall",round(perf_counter()-before,2),
                  "p50/p95/max seconds",*[round(times[i],3) for i in (49,94,99)],"unexpected",len(bad),"sample retries",len(retries))
            if bad:
                print("LOAD failures",[(uid,cases[uid][0],round(r[1],2)) for uid,r in zip(cases,results) if not r[2]][:10])
            assert not bad
        wave("start")
        for turn in range(rounds):
            cases = cohort(programs)
            if turn < rounds-1:
                # Move the 10 intentional failures to exercise answer replacement.
                for uid in range(26,120):
                    lang = cases[uid][0]
                    first = (26 + turn*10) if rounds>3 else (90 + turn*10)
                    wrong = first <= uid < first+10
                    cases[uid]=(lang,WRONG[lang],0) if wrong else (lang,STANDARD[lang],100)
            print("LOAD round",turn+1)
            wave("samples")
            wave("answers")
            with SessionLocal() as db:
                saved = db.query(m.AssessmentAnswer).filter_by(question_id=qid).all()
                print("LOAD verdict counts",dict(Counter((a.language,a.status,a.score) for a in saved)))
                assert len(saved)==100 and {a.assignment_id:(a.language,a.code,a.score) for a in saved}=={
                    assignments[u]:v for u,v in cases.items()}
                assert all(a.total_cases==3 and a.passed_cases==(3 if a.score else 0) for a in saved)
                if samples:
                    java_grades.update(a.status for a in saved if a.language=="java")
                    print("MEM latest",samples[-1])
                print("LOAD verified",len(saved),"current answers with expected scores")
        wave("submit")
        print("LOAD main waves seconds",round(perf_counter()-start,2))
        if samples:
            print("JAVA verified",dict(java_grades))
            for key,values in latencies.items():
                values.sort()
                print("LATENCY",key,len(values),"p50/p95/p99/max",
                      *[round(values[ceil(len(values)*p)-1],3) for p in (.5,.95,.99,1)])
        wave("submit")
        wave("answers",409)
        results=client.get(f"/assessments/{exam}/results",headers=headers[1])
        assert results.status_code==200 and len(results.json())==100
        assert {r["candidate_id"]:r["percentage"] for r in results.json()}=={u:v[2] for u,v in cases.items()}
        with SessionLocal() as db:
            answers=db.query(m.AssessmentAnswer).filter_by(question_id=qid).all()
            assert len(answers)==100
            actual={a.assignment_id:(a.language,a.code,a.score) for a in answers}
            print("LOAD grades",dict(Counter((a.status,a.score,a.passed_cases,a.total_cases) for a in answers)))
            assert actual=={assignments[u]:v for u,v in cases.items()}
            assert all(a.total_cases==3 and a.passed_cases==(3 if a.score else 0) for a in answers)
            assert db.query(m.AssessmentAssignment).filter_by(assessment_id=exam,status="submitted").count()==100
            alerts=db.query(m.Notification).filter_by(user_id=1).count()-initial
            print("LOAD notifications",alerts)
            assert alerts==100
        owner=login(1)
        owner.goto(origin+f"/company/assessments/{exam}")
        owner.get_by_role("button",name="Review submissions").click()
        now=perf_counter()
        owner.get_by_role("button",name="Run comparison").click()
        pairs=owner.get_by_label("Submission pair")
        expect(pairs.locator("option")).to_have_count(3,timeout=20000)
        print("LOAD browser report seconds",round(perf_counter()-now,3))
        for _,lang,_ in programs:
            label=next(x for x in pairs.locator("option").all_text_contents() if lang in x)
            pairs.select_option(label=label)
            owner.get_by_role("button",name="Compare matched regions").click()
            expect(owner.locator("pre").first).to_be_visible()
            blocks=owner.locator("pre").all_inner_texts()
            assert any("best" in s for s in blocks[::2]) and any("peak" in s for s in blocks[1::2])
        owner.reload()
        owner.get_by_role("button",name="Review submissions").click()
        expect(pairs.locator("option")).to_have_count(3)
        owner.context.close()
        with SessionLocal() as db:
            run=db.query(m.CodeReviewRun).filter_by(assessment_id=exam).one()
            report=run.report
            assert report["submissions"]==100 and report["matches"]==3
            assert {(p["language"],frozenset([p["left"],p["right"]])) for p in report["pairs"]}=={
                (lang,frozenset([assignments[u],assignments[u+1]])) for u,lang,_ in programs}
            print("LOAD matches",[(p["language"],p["score"]) for p in report["pairs"]],
                  "common patterns",report["common"],"skipped",report["excluded"])
            detail=f"/assessments/{exam}/similarity/{qid}/{run.id}"
            for addr,_ in nodes:
                result=client.get(addr+detail,headers=headers[1])
                assert result.status_code==200 and result.json()["pairs"]==report["pairs"]
                assert not result.json()["stale"]
            wave("privacy",403,"GET",detail+"?pair=0")
            print("LOAD consistent reports; candidate requests by node",[traffic[u] for u,_ in nodes])

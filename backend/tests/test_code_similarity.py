"""All submissions are synthetic. Run via qa_recruitment_data.py --similarity."""
import json
import os
import time
import tracemalloc

import pytest
from app.services.code_similarity import Submission, analyze

PY = """def solve(values):
    seen = {}
    total = 0
    best = -1
    for pos, value in enumerate(values):
        target = 937 - value
        if target in seen:
            distance = pos - seen[target]
            total += distance * 13
            if total > best:
                best = total
        seen[value] = pos
    return (best, total, len(seen))
"""
C = """int solve(int data[], int n) {
    int best = 0, count = 0;
    for (int i = 0; i < n; i++) {
        int delta = data[i] - 793;
        if (delta > 5) {
            count += delta * 13;
            if (count > best) { best = count; }
        } else { count -= 17; }
    }
    return best + count;
}"""
JAVA = "class Main { static " + C + " }"


def batch(*codes, lang="python", starter=""):
    return analyze([Submission(i, lang, c, "p", starter) for i,c in enumerate(codes)])


@pytest.mark.parametrize("lang,code", [("python",PY),("java",JAVA),("cpp",C)])
def test_clones(lang, code):
    assert batch(code,code,lang=lang)["pairs"][0]["score"] == 100
    other = code.replace("best","peak").replace("total","sum1").replace("count","cnt")
    pair = batch(code, "\n\n"+other.replace(" = ","="),lang=lang)["pairs"][0]
    assert pair["normalized"] == 100 and pair["regions"] and pair["priority"]
    assert pair["regions"][0][2] == pair["regions"][0][0]+2
    assert batch(code,other.replace("13","19"),lang=lang)["pairs"]
    assert not batch(code,other,lang=lang,starter=code)["pairs"]


@pytest.mark.parametrize("lang", ["python","java","cpp"])
def test_published_guides(lang):
    from app.services.coding_guides import GUIDES
    source = GUIDES["Two Sum"][lang]
    assert not batch(source,source.replace("seen","memo"),lang=lang)["pairs"]


def test_safeguards():
    moved = PY.replace("total = 0\n    best = -1", "best = -1\n    total = 0")
    assert batch(PY,moved)["pairs"][0]["priority"]
    group = batch(PY,PY,PY,PY.replace("total","value_sum"))
    assert group["clusters"] == [dict(language="python",assignments=[0,1,2,3])]
    assert len(group["pairs"]) == 1 and group["pairs"][0]["group_size"] == 4
    assert not group["pairs"][0]["priority"]
    assert not batch(PY,PY,PY,starter=PY)["clusters"]
    assert not batch("print(sum(map(int,input().split())))","print(sum(map(int,input().split())))")["pairs"]
    assert not batch(PY,"def invalid(")["pairs"]
    assert not analyze([Submission(1,"cpp",C,"p"),Submission(2,"java",JAVA,"p"),
                        Submission(3,"cpp",C,"other")])["pairs"]
    # Same complement lookup, different control flow and data handling.
    other = """def score(a):
    lookup = dict()
    history = [0]
    for i in range(len(a)):
        previous = lookup.get(937-a[i])
        lookup.update({a[i]: i})
        if previous is None:
            continue
        history.append(history[-1]+13*(i-previous))
    return (max(history) if len(history)>1 else -1, history[-1], len(lookup))
"""
    assert not any(p["priority"] for p in batch(PY,other)["pairs"])
    # Explicit failure modes: identical independent canonical solutions and short copies.
    canonical = """def binary_search(a, x):
    low = 0
    high = len(a) - 1
    while low <= high:
        mid = (low + high) // 2
        if a[mid] == x:
            return mid
        elif a[mid] < x:
            low = mid + 1
        else:
            high = mid - 1
    return -1
"""
    assert not batch(canonical,canonical)["pairs"][0]["priority"]


@pytest.mark.parametrize("lang,code,header", [
    ("python",PY,"import math\n# note\n"),
    ("java",JAVA,"import java.util.*;\n// note\n"),
    ("cpp",C,"#include <vector>\n// note\n")])
def test_invariance(lang,code,header):
    rows = [Submission(10,lang,code,"p"),Submission(2,lang,header+code,"p")]
    result = analyze(rows)
    assert result == analyze(rows[::-1])
    pair = result["pairs"][0]
    assert pair["left"] == 2 and pair["structural"] == pair["score"] == 100
    assert pair["regions"][0][0] == pair["regions"][0][2]+2


@pytest.mark.parametrize("language,source",[("python",PY),("java",JAVA),("cpp",C)])
def test_group_coverage(language,source):
    codes = [source.replace("best",f"peak{i}") for i in range(1000)]
    report = batch(*codes,lang=language)
    assert report["clusters"] == [dict(language=language,assignments=list(range(1000)))]
    assert report["matches"] == report["compared"] == 1
    assert report["pairs"][0]["regions"]
    assert not batch(source,source,source,lang=language,starter=source)["clusters"]


def test_java_export_divider():
    from app.services.code_similarity import parse
    code = JAVA+"\r\n----------------\r\n"+JAVA.replace("793","888")
    result = batch(code,code,lang="java")
    assert result["recovered_java"] == 2
    assert result["pairs"][0]["priority"]
    assert any(r[1] > len(JAVA.splitlines())+1 for r in result["pairs"][0]["regions"])
    assert not parse("java",code+"{")
    assert not parse("java",JAVA+"\n--------\ninvalid")
    inside = parse("java",JAVA.replace("count -= 17;","\n--------\ncount -= 17;"))
    assert inside is None or not inside.recovered


@pytest.mark.parametrize("lang,code",[
    ("python","def apply(data):\n    total = 0\n    for item in data:\n        total += (item ^ 7) & 3\n    return (total + 2) * 3"),
    ("java","class Box { int calc(int x,int y) { while(y>0){ x = x ^ y; y--; } return x; } }"),
    ("cpp","int calc(int x,int y) { while(y>0){ x = x ^ y; y = y - 1; } return x; }")
])
def test_sub40_aliases(lang,code):
    from app.services.code_similarity import parse
    from similarity_external_score import renamed
    other = renamed(lang,code)
    assert 30 <= parse(lang,code).size < 40
    assert batch(code,other,lang=lang)["pairs"][0]["priority"]
    assert batch(code,other,code,lang=lang)["clusters"]
    assert not batch(code,other,lang=lang,starter=code)["pairs"]
    different = code.replace("^","|")
    assert not any(p["priority"] for p in batch(code,different,lang=lang)["pairs"])


def test_java_final_class_only():
    from app.services.code_similarity import parse
    assert parse("java",JAVA[:-1]).recovered
    assert not parse("java",JAVA[:-4])
    assert not parse("java",JAVA.replace("return","return + *")[:-1])


def test_structure_without_token_support():
    other = PY.replace("937","935").replace("13","12").replace("total","sum1").replace("value","item")
    pair = batch(PY,other)["pairs"][0]
    assert pair["limited_support"] and not pair["priority"]
    assert pair["regions"] and pair["structural"] == 100


def test_short_whole_python():
    src = """def best(data, k):
    heap = []
    for v in data:
        heapq.heappush(heap, v)
        if len(heap) > k:
            heapq.heappop(heap)
    return heap[0]"""
    other = src.replace("data","values")
    assert batch(src,other+"\ndef zero():\n    return 0")["pairs"][0]["priority"]
    assert not batch(src,other+"\n"+PY)["pairs"][0]["priority"]
    assert not batch(src,other.replace("return heap","return values"))["pairs"][0]["priority"]
    assert not batch(src,other,starter=src)["pairs"]


def test_concise_python_evidence():
    code = """def best(data, k):
    if not data or k <= 0:
        return None
    heap = []
    for v in data:
        heapq.heappush(heap, v)
        if len(heap) > k:
            heapq.heappop(heap)
    return heap[0]"""
    from app.services.code_similarity import parse
    assert 50 <= parse("python",code).size < 60
    assert batch(code,code.replace("data","values"))["pairs"][0]["priority"]
    assert not batch(code,code,starter=code)["pairs"]


@pytest.mark.parametrize("lang,source",[
    ("java",JAVA.replace("class Main {","class Main { Main next;")),
    ("cpp",C.replace("int delta = data[i]", "int delta = obj.delta + data[i]"))
])
def test_alias_roles(lang,source):
    from similarity_external_score import renamed
    alt = renamed(lang,source)
    assert batch(source,alt,source,alt,lang=lang)["clusters"][0]["assignments"] == [0,1,2,3]
    changed = alt.replace("793","794")
    assert not batch(source,alt,changed,lang=lang)["clusters"]


def test_priority_controls():
    from similarity_benchmark import fixtures
    for task,x,y,kind,label,a,b,h in fixtures():
        if x!=y:
            continue
        result = batch(a,b,lang=x,starter=h)
        if not label or kind=="short":
            assert not any(p["priority"] for p in result["pairs"])
        elif kind!="control":
            assert result["pairs"][0]["priority"]
        if kind=="unknown_template":
            assert result["pairs"][0]["helper_only"]
            assert not batch(a,b,b.replace("span","distance"),lang=x)["clusters"]


def test_dense_batch():
    # 500 deliberate clone pairs, varied constants across pairs. Same control flow throughout.
    codes = []
    for i in range(500):
        source = PY.replace("937",str(10000+i)).replace("13",str(20000+i)).replace(
            "total = 0",f"total = {30000+i}").replace("best = -1",f"best = -{40000+i}")
        codes.extend([source,source.replace("total","cost")])
    start = time.perf_counter()
    result = batch(*codes)
    seconds = time.perf_counter()-start
    tracemalloc.start()
    try:
        assert batch(*codes) == result
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    print("SIM dense",round(seconds,3),"seconds",round(peak/1048576,2),"MiB Python peak",
          result["compared"],result["matches"],len(result["pairs"]))
    assert result["matches"] == 500 and len(result["pairs"]) == 100
    assert all(p["left"]%2 == 0 and p["right"] == p["left"]+1 for p in result["pairs"])


def test_scale():
    for n in (100,500,1000):
        codes = [PY,PY.replace("best","winner")] + [
            PY.replace("937",str(i+10000)).replace("13",str(i+30000)).replace("best = -1",f"best = -{i+1}")
            for i in range(n-2)]
        start = time.perf_counter()
        r = batch(*codes)
        elapsed = time.perf_counter()-start
        tracemalloc.start()
        try:
            assert batch(*codes) == r
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        print("SIM scale",n,round(elapsed,3),"seconds",round(peak/1048576,2),
              "MiB Python peak",r["possible"],r["compared"],r["matches"])
        assert r["pairs"][0]["left"] == 0 and r["pairs"][0]["right"] == 1


@pytest.mark.skipif(os.getenv("SIM_TEMP_PG") != "isolated",reason="isolated launcher only")
def test_api(tmp_path):
    from app import models as m
    from app.database import engine, SessionLocal
    from app.auth import create_access_token
    from sqlalchemy import text
    from alembic import command
    from alembic.config import Config
    from test_skill_load import instance
    from test_company_assessment_results import (_company_user,_company,_user,_assessment,
        _section,_coding,_assignment,_coding_answer,_admin_user)

    assert engine.url.username == "testonly" and engine.url.host == "127.0.0.1"
    assert engine.url.database == "postgres" and not os.environ["EMAIL_PASSWORD"]
    with engine.begin() as conn:
        assert conn.scalar(text("SELECT count(*) FROM pg_tables WHERE schemaname='public'")) == 0
        conn.execute(text("CREATE EXTENSION vector"))
        m.Base.metadata.create_all(conn,tables=[t for t in m.Base.metadata.sorted_tables
                                               if t.name != "code_review_runs"])
    import secrets
    from app.utils import hash_password
    from app.services.assessment_snapshot import _section_dict, _assessment_dict
    browser = os.environ.get("SIM_BROWSER") == "1"
    password = secrets.token_urlsafe(24)
    headers = {}
    with SessionLocal.begin() as db:
        owner = _company_user(db,1)
        co = _company(db,owner)
        foreign = _company_user(db,2)
        _company(db,foreign,"Other")
        job = m.Job(title="Developer",company_id=co.id)
        db.add(job)
        exam = _assessment(db,co)
        section = _section(db,exam,m.AssessmentSectionTypeEnum.coding)
        q = _coding(db,section,1)
        path = f"/assessments/{exam.id}/similarity"
        url = f"{path}/{q.id}"
        people = [owner,foreign,_admin_user(db,3)]
        for i in range(4,10):
            user = _user(db,i)
            people.append(user)
            if i != 6:
                db.add(m.Application(user_id=i,job_id=job.id))
            a = _assignment(db,exam,user,"in_progress" if i==7 else "submitted")
            frozen = _section_dict(section,[q])
            frozen["questions"][0].update(question_text="v2" if i==8 else "v1",
                hidden_cases=[{"input":"hidden-sentinel","expected":"0"}])
            a.paper_snapshot = dict(assessment_id=exam.id,assessment=_assessment_dict(exam),sections=[frozen])
            _coding_answer(db,a,q,code=PY if i!=5 else PY.replace("best","peak"))
            if i == 4:
                aid = a.id
            if i == 9:
                user.deleted_at = m.utc_now_naive()
        hashed = hash_password(password) if browser else None
        for u in people:
            if hashed:
                u.password = hashed
            headers[u.id] = {"Authorization":"Bearer "+create_access_token(dict(id=u.id,sub=u.email))}
    audit = os.getenv("SIM_AUDIT") == "1"
    if audit:
        m.CodeReviewRun.__table__.create(engine)
    else:
        cfg = Config("alembic.ini")
        command.stamp(cfg,"0029_interview_schedule")
        command.upgrade(cfg,"0030_code_review")
    if browser:
        from http.server import ThreadingHTTPServer
        from similarity_browser import Assets
        web = ThreadingHTTPServer(("127.0.0.1",0),Assets)
        os.environ["CORS_ORIGINS"] = f"http://127.0.0.1:{web.server_port}"
    with instance(tmp_path,1) as client:
        h = headers[1]
        assert client.get(path).status_code == 401
        with SessionLocal.begin() as db:
            db.query(m.Company).filter_by(user_id=1).one().approved = False
        assert client.post(url,headers=h).status_code == 403
        with SessionLocal.begin() as db:
            db.query(m.Company).filter_by(user_id=1).one().approved = True
        assert client.get(path,headers=h).json()[0]["submissions"] == 3
        run = client.post(url,headers=h)
        assert run.status_code == 200
        assert client.post(url,headers=h).json() == run.json()
        detail = url+"/"+str(run.json()["id"])
        for i in (2,3,4):
            for endpoint in (path,url,detail,detail+"?pair=0"):
                assert client.get(endpoint,headers=headers[i]).status_code == 403
            assert client.post(url,headers=headers[i]).status_code == 403
        report = client.get(detail,headers=h)
        assert report.json()["matches"] == 1 and report.json()["possible"] == 1
        assert "no-store" in report.headers["cache-control"] and "def solve" not in report.text
        evidence = client.get(detail+"?pair=0",headers=h)
        assert "def solve" in evidence.text and "hidden-sentinel" not in evidence.text
        assert client.get(detail+"?pair=1",headers=h).status_code == 404
        with SessionLocal.begin() as db:
            assert "solve" not in json.dumps(db.query(m.CodeReviewRun).one().report)
            db.query(m.AssessmentAnswer).filter_by(assignment_id=aid).one().code = PY+"# changed"
        assert client.get(detail+"?pair=0",headers=h).status_code == 409
        assert client.post(url,headers=h).json()["id"] != run.json()["id"]
        assert len(client.get(url,headers=h).json()) == 2
        if browser:
            from similarity_browser import check_browser
            # Use a fresh question within the same assessment for the UI's first scan.
            with SessionLocal.begin() as db:
                sec = db.query(m.AssessmentSection).one()
                extra = _coding(db,sec,2)
                for a in db.query(m.AssessmentAssignment).order_by(m.AssessmentAssignment.id).limit(2):
                    a.paper_snapshot = {**a.paper_snapshot, "sections":[_section_dict(sec,[db.get(m.AssessmentQuestion,int(url.rsplit("/",1)[1])),extra])]}
                    _coding_answer(db,a,extra,code=PY if a.id==aid else PY.replace("best","peak"))
                extra.supported_languages = ["python","java","cpp"]
                for uid, lang, source in [(10,"java",JAVA),(11,"java",JAVA),(12,"cpp",C),(13,"cpp",C)]:
                    user = _user(db,uid)
                    db.add(m.Application(user_id=uid,job_id=db.query(m.Job).one().id))
                    assessment = db.query(m.Assessment).one()
                    a = _assignment(db,assessment,user,"submitted")
                    a.paper_snapshot = dict(assessment_id=assessment.id,assessment=_assessment_dict(assessment),
                                            sections=[_section_dict(sec,[extra])])
                    _coding_answer(db,a,extra,language=lang,code=source if uid%2==0 else source.replace("best","peak"))
                second_id = extra.id
            coding = None
            if os.environ.get("SIM_DOCKER") == "1":
                from coding_browser import seed
                coding = seed(hashed)
            def change():
                with SessionLocal.begin() as db:
                    db.query(m.AssessmentAnswer).filter_by(assignment_id=aid,question_id=second_id).one().code += "# change"
            def revoke():
                with SessionLocal.begin() as db:
                    db.query(m.Company).filter_by(user_id=1).one().approved = False
            try:
                from threading import Thread
                web.api = str(client.base_url).rstrip("/")
                Thread(target=web.serve_forever,daemon=True).start()
                try:
                    check_browser(client,password,path,path+"/"+str(second_id),change,revoke,coding)
                finally:
                    web.shutdown()
                    web.server_close()
                    with SessionLocal.begin() as db:
                        db.query(m.Company).filter_by(user_id=1).one().approved = True
            except Exception as exc:
                import traceback
                for f in traceback.extract_tb(exc.__traceback__):
                    if f.filename.endswith(("similarity_browser.py","coding_browser.py")):
                        print("SIM failing step", f.name, f.lineno, type(exc).__name__)
                raise
        with SessionLocal.begin() as db:
            db.get(m.User,4).deleted_at = m.utc_now_naive()
        assert not client.get(detail,headers=h).json()["pairs"]
        assert client.get(detail+"?pair=0",headers=h).status_code == 409
    if audit:
        concurrent_audit(tmp_path,h)
    print("SIM live API eligibility, privacy, versioning and stale evidence passed")


def concurrent_audit(tmp_path, headers):
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import ExitStack
    from test_skill_load import instance
    from app.database import SessionLocal
    from app import models as m
    from test_company_assessment_results import _coding
    from collections import Counter

    with SessionLocal.begin() as db:
        section = db.query(m.AssessmentSection).one()
        exam = section.assessment_id
        job = db.query(m.Job).one().id
        questions = [_coding(db, section, i).id for i in range(2,6)]
        ids = range(10000,11000)
        db.bulk_insert_mappings(m.User, [dict(id=i,name="Synthetic",email=f"{i}@example.invalid",
            password="disabled",role="user",is_active=True) for i in ids])
        db.bulk_insert_mappings(m.Application,[dict(user_id=i,job_id=job) for i in ids])
        db.bulk_insert_mappings(m.AssessmentAssignment,[dict(id=i,assessment_id=exam,
            candidate_id=i,status="submitted",assigned_at=m.utc_now_naive()) for i in ids])
        def source(i):
            n = i//2
            return PY.replace("937",str(n)).replace("13",str(n+10000)).replace(
                "total = 0",f"total = {n+20000}").replace("best = -1",f"best = -{n+30000}").replace(
                "total","cost" if i%2 else "total")
        db.bulk_insert_mappings(m.AssessmentAnswer,[dict(assignment_id=i,question_id=q,
            language="python",code=source(i)) for i in ids for q in questions])
    with ExitStack() as stack, ThreadPoolExecutor(9) as pool:
        clients = [stack.enter_context(instance(tmp_path,i)) for i in range(3)]
        def post(item):
            client,q = item
            url = f"/assessments/{exam}/similarity/{q}"
            start = time.perf_counter()
            r = client.post(url,headers=headers)
            dt = round(time.perf_counter()-start,3)
            if r.status_code==429:
                return 429,None,None,dt
            assert r.status_code==200
            key = r.json()["id"]
            report = client.get(f"{url}/{key}",headers=headers).json()
            assert report["matches"]==500 and len(report["pairs"])==100
            assert all(p["left"]%2==0 and p["right"]==p["left"]+1 for p in report["pairs"])
            return 200,key,report["pairs"],dt
        independent = list(pool.map(post,zip(clients,questions)))
        assert len({r[1] for r in independent})==3
        assert all(r[2]==independent[0][2] for r in independent)
        race = list(pool.map(post,[(c,questions[-1]) for c in clients]*3))
        success = [r for r in race if r[0]==200]
        assert len({r[1] for r in success})==1
        assert all(r[2]==independent[0][2] for r in success)
        assert len(clients[0].get(f"/assessments/{exam}/similarity/{questions[-1]}",headers=headers).json())==1
        if os.getenv("SIM_SOAK")=="1":
            import psutil
            from sqlalchemy import func
            from statistics import median
            from threading import Event
            ports = {c.base_url.port for c in clients}
            processes = [p for p in psutil.Process().children(recursive=True)
                         if any(s.status=="LISTEN" and s.laddr.port in ports
                                for s in p.net_connections(kind="tcp4"))]
            assert len(processes)==3
            stop = Event()
            samples = []
            def sample():
                while not stop.is_set():
                    samples.append([p.memory_info().rss/1048576 for p in processes])
                    stop.wait(.1)
            monitor = pool.submit(sample)
            elapsed = []
            run_ids = set()
            start = time.perf_counter()
            try:
                waves = int(os.getenv("SIM_WAVES","30"))
                assert 30 <= waves <= 300
                for wave in range(waves):
                    # Only the disposable accounts above. Changing the trailing
                    # comment forces a new fingerprint without changing evidence.
                    with SessionLocal.begin() as db:
                        answer = m.AssessmentAnswer
                        n = db.query(answer).filter(answer.question_id.in_(questions[:3]),
                            answer.assignment_id.between(10000,10999)).update(
                            {answer.code:func.split_part(answer.code,"\n#soak-",1)+f"\n#soak-{wave:03d}"},
                            synchronize_session=False)
                        assert n==3000
                    batch = list(pool.map(post,zip(clients,questions)))
                    assert all(r[0]==200 and r[2]==independent[0][2] for r in batch)
                    run_ids.update(r[1] for r in batch)
                    elapsed.extend(r[-1] for r in batch)
                    if wave == 29:
                        print("SIM first 90",round(time.perf_counter()-start,2),
                              median(elapsed),sorted(elapsed)[85],max(elapsed),
                              "aggregate peak",round(max(map(sum,samples)),1))
            finally:
                stop.set()
                monitor.result()
            assert len(run_ids)==waves*3
            with SessionLocal.begin() as db:
                assert db.query(m.CodeReviewRun).filter(m.CodeReviewRun.id.in_(run_ids)).count()==waves*3
            print("SIM sustained",len(elapsed),round(time.perf_counter()-start,2),
                  "p50 p95 max",median(elapsed),sorted(elapsed)[(95*len(elapsed)-1)//100],max(elapsed),
                  "first last",median(elapsed[:15]),median(elapsed[-15:]))
            print("SIM samples",len(samples),"RSS MiB start peak end",
                [(round(v[0],1),round(max(v),1),round(v[-1],1)) for v in zip(*samples)],
                "aggregate peak",round(max(map(sum,samples)),1))
        print("SIM independent seconds",[r[-1] for r in independent],
              "race",Counter(r[0] for r in race),"success seconds",[r[-1] for r in success])

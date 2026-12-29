"""Opt-in full path. Only the generated problem request leaves the local fixture."""
import os
import secrets
import time
import traceback
from http.server import ThreadingHTTPServer
from threading import Thread

from playwright.sync_api import expect
from sqlalchemy import text
from app import models as m
from app.database import engine, SessionLocal
from app.utils import hash_password
from similarity_browser import Assets, check_browser
from test_skill_load import instance
from test_company_assessment_results import _company_user, _company, _user
from coding_browser import check


TOPIC = "Maximum sum of one nonempty contiguous subarray. Input N then N signed integers. Output only maximum sum."
PROGRAMS = [(20,"python","""import sys
def maximum(values):
    running = values[0]
    best = running
    for index in range(1,len(values)):
        current = values[index]
        if running < 0:
            running = current
        else:
            running += current
        if running > best:
            best = running
    return best

numbers = list(map(int,sys.stdin.buffer.read().split()))
length = numbers[0]
print(maximum(numbers[1:length+1]))
"""),(22,"java","""import java.util.Scanner;
public class Main {
    public static void main(String[] args) {
        Scanner input = new Scanner(System.in);
        int n = input.nextInt();
        long running = input.nextLong();
        long best = running;
        for (int i = 1; i < n; ++i) {
            long current = input.nextLong();
            if (running < 0) { running = current; }
            else { running += current; }
            if (running > best) { best = running; }
        }
        System.out.println(best);
    }
}
"""),(24,"cpp","""#include <iostream>
using namespace std;
int main() {
    int n;
    cin >> n;
    long long running;
    cin >> running;
    long long best = running;
    for (int i = 1; i < n; ++i) {
        long long current;
        cin >> current;
        if (running < 0) { running = current; }
        else { running += current; }
        if (running > best) { best = running; }
    }
    cout << best << endl;
    return 0;
}
""")]


COUNT = 100 if os.environ.get("SIM_LOAD")=="100" else 6


def workflow(login, origin, api, nodes):
    page = login(1)
    page.set_default_timeout(12000)
    page.on("dialog", lambda dialog:dialog.accept())
    def click(name):
        page.get_by_role("button", name=name,exact=True).click()
    def response(r):
        if r.url.startswith(api) and r.request.method != "OPTIONS" and (
                r.request.method!="GET" or r.status>=400):
            print("LIVE",r.request.method,r.url.split("?")[0].replace(api,""),r.status)
    page.on("response", response)
    page.goto(origin+"/company/assessments")
    click("Create Test")
    form = page.locator("form").filter(has_text="Configure assessment")
    form.locator("select").first.select_option("coding")
    form.locator("input[name=focus]").fill(TOPIC)
    form.get_by_placeholder("Assessment title").fill("Synthetic coding challenge")
    click("Save draft")
    page.wait_for_url(origin+"/company/assessments/*")
    exam = int(page.url.split("/")[-1])
    click("Show questions")
    click("Generate with AI")
    page.locator("#generation-topics").fill(TOPIC)
    page.get_by_label("Hidden cases").fill("3")
    click("Generate Questions")
    start = time.monotonic()
    while True:
        page.wait_for_timeout(1500)
        with SessionLocal() as db:
            job = db.query(m.AssessmentGenerationJob).filter_by(assessment_id=exam).first()
            if job is None:
                assert time.monotonic()-start < 15, "No generation job"
            elif job.status not in ("running","queued"):
                print("LIVE generation",job.status.value,round(time.monotonic()-start,1),"seconds")
                assert job.status == "succeeded"
                question = db.query(m.AssessmentQuestion).filter_by(generation_job_id=job.id).one()
                assert question.model_used == os.environ["GEMINI_MODEL"]
                assert question.source == "ai" and question.validation_status == "valid"
                assert len(question.hidden_cases)==3 and len(question.sample_cases)==2
                assert set(question.validation_notes["verified_languages"]) == {"python","cpp","java"}
                assert question.validation_notes["verified_cases"] == 5
                print("LIVE configured Gemini model verified, 2 examples and 3 hidden cases",question.title[:75])
                qid = question.id
                break
        assert time.monotonic()-start < 240
    page.wait_for_timeout(3500)
    click("Close")
    click("Approve question")
    expect(page.get_by_role("button",name="Approve question",exact=True)).to_have_count(0)
    click("Edit")
    page.locator("select").filter(has=page.locator('option[value="published"]')).first.select_option("published")
    click("Save Changes")
    expect(page.get_by_role("button",name="Save Changes")).to_have_count(0)
    click("Assign Candidates")
    page.get_by_text(f"Select all {COUNT} available").click()
    with page.expect_response(lambda r:r.url.endswith("/assignments") and r.request.method=="POST") as pending:
        click(f"Assign ({COUNT})")
    assert pending.value.status==201 and len(pending.value.json())==COUNT
    expect(page.get_by_text(f"Select all {COUNT} available")).to_have_count(0)
    with SessionLocal() as db:
        assert db.get(m.Assessment,exam).status=="published"
        assert db.get(m.AssessmentQuestion,qid).review_status=="approved"
        rows = db.query(m.AssessmentAssignment).filter_by(assessment_id=exam).all()
        assert len(rows)==COUNT and all(a.paper_snapshot and a.status=="assigned" for a in rows)
        assert db.query(m.AssessmentAnswer).count()==0
        initial = db.query(m.Notification).filter_by(user_id=1).count()
    print("LIVE approved, published,",COUNT,"assigned with snapshots and zero answers")
    page.context.close()
    if COUNT == 100:
        from coding_load import load
        load(login,origin,api,(exam,qid,initial),PROGRAMS,nodes=nodes)
    else:
        check(login,origin,api,(exam,qid,initial),programs=PROGRAMS)


def run():
    assert os.environ.get("SIM_TEMP_PG")=="isolated" and not os.environ["EMAIL_PASSWORD"]
    assert engine.url.username=="testonly" and engine.url.database=="postgres" and engine.url.host=="127.0.0.1"
    with engine.begin() as conn:
        assert conn.scalar(text("SELECT count(*) FROM pg_tables WHERE schemaname='public'")) == 0
        conn.execute(text("CREATE EXTENSION vector"))
        m.Base.metadata.create_all(conn)
    password = secrets.token_urlsafe(24)
    hashed = hash_password(password)
    with SessionLocal.begin() as db:
        owner = _company_user(db,1)
        owner.password=hashed
        co = _company(db,owner)
        job = m.Job(company_id=co.id,title="Synthetic Developer")
        db.add(job)
        db.flush()
        for uid in range(20,20+COUNT):
            u = _user(db,uid)
            u.password = hashed
            db.add(m.Application(user_id=uid, job_id=job.id))
    from tempfile import TemporaryDirectory
    from pathlib import Path
    with TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1",0),Assets) as web:
        os.environ["CORS_ORIGINS"]=f"http://127.0.0.1:{web.server_port}"
        from contextlib import ExitStack
        from functools import partial
        from unittest.mock import patch
        from app.assessment_capacity import CODE_WORKERS
        with ExitStack() as stack:
            nodes = []
            clients = []
            sizes = [CODE_WORKERS]
            if os.environ.get("SIM_CLUSTER") == "1":
                sizes = [(CODE_WORKERS+2-i)//3 for i in range(3)]
                assert min(sizes) >= 1
            for i,slots in enumerate(sizes):
                with patch.dict(os.environ,RECRUITO_CODE_WORKERS=str(slots)):
                    client = stack.enter_context(instance(Path(tmp),i+1))
                clients.append(client)
                nodes.append((str(client.base_url).rstrip("/"),slots))
            assert len(set(u for u,_ in nodes))==len(nodes)
            print("LIVE isolated API ports and Docker slots", [(u.rsplit(":",1)[1],n) for u,n in nodes])
            web.api = nodes[0][0]
            client = clients[0]
            Thread(target=web.serve_forever, daemon=True).start()
            try:
                check_browser(client,password,None,None,None,None,live=partial(workflow,nodes=nodes))
            finally:
                web.shutdown()
                if os.environ.get("SIM_ENDURANCE") == "1":
                    events = [line for file in Path(tmp).glob("*.retries") for line in file.read_text().splitlines()]
                    print("LOAD internal sandbox retries",len(events),"unavailable",sum(line.endswith("unavailable") for line in events))
    print("LIVE complete")


if __name__ == "__main__":
    try:
        run()
    except Exception as exc:
        for f in traceback.extract_tb(exc.__traceback__):
            if f.filename.endswith(("live_coding_qa.py","coding_browser.py","similarity_browser.py","coding_load.py")):
                print("LIVE step",f.name,f.lineno,type(exc).__name__)
        raise SystemExit(1)

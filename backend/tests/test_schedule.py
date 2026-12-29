"""Real API and Alembic, disposable loopback PostgreSQL only."""

import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from statistics import median
from time import perf_counter
from uuid import uuid4

import pytest
from sqlalchemy import text

from app import models as m
from app.services import scheduling as s


def test_search_matches_individual_booking_checks():
    # Includes touching, nested and unordered intervals, a time off exception,
    # two participants sharing a zone and two occurrences of the fall-back hour.
    lo = datetime(2027,11,7,0,1,5)
    hi = lo + timedelta(days=2)
    hours = [dict(day=d,start="00:00",end="23:59") for d in range(7)]
    rules = [
        s.Calendar(zone="America/New_York",windows=hours,preference="morning"),
        s.Calendar(zone="America/New_York",windows=hours,preference="afternoon"),
        s.Calendar(zone="Asia/Kathmandu",windows=hours,unavailable=["2027-11-08"]),
    ]
    busy = [(lo+timedelta(minutes=a),lo+timedelta(minutes=b))
            for a,b in [(550,660),(120,180),(600,640),(180,210),(600,720)]]
    expected = []
    cursor = lo.replace(minute=15,second=0,microsecond=0)
    while cursor + 30*s.MIN <= hi:
        result = s.evaluate(cursor,30,10,rules,busy,lo)
        if result:
            expected.append(result)
        cursor += 15*s.MIN
    assert expected
    assert s._rank(rules,busy,lo,hi,30,10)==sorted(expected,key=lambda r:(-r["score"],r["start"]))


def test_dst_and_ranking():
    def rule(zone, start="00:00", end="06:00", pref="any"):
        return s.Calendar(
            zone=zone, windows=[dict(day=6, start=start, end=end)], preference=pref
        )

    ny = rule("America/New_York")
    # On spring forward Sunday 06:45 UTC corresponds to 01:45 local.
    spring = datetime(2027, 3, 14, 6, 45)
    assert not s.evaluate(spring, 30, 0, [ny], [], spring)
    assert s.evaluate(spring + timedelta(hours=1), 30, 0, [ny], [], spring)
    fall = datetime(2027, 11, 7, 5, 15)
    assert s.evaluate(fall, 15, 0, [ny], [], fall)
    assert s.evaluate(fall + timedelta(hours=1), 15, 0, [ny], [], fall)
    assert not s.evaluate(fall, 60, 0, [ny], [], fall)
    a = datetime(2027, 3, 14, 11)
    rules = [rule("UTC", "09:00", "17:00", "morning")]
    assert (
        s.evaluate(a, 30, 0, rules, [], a)["score"]
        > s.evaluate(a + timedelta(hours=3), 30, 0, rules, [], a)["score"]
    )
    assert not s.evaluate(a, 30, 10, rules, [(a + 35 * s.MIN, a + 60 * s.MIN)], a)
    assert s.evaluate(a, 30, 10, rules, [(a + 40 * s.MIN, a + 60 * s.MIN)], a)
    assert not s.evaluate(a, 30, 0, [*rules, ny], [], a)
    with pytest.raises(ValueError):
        rule("Invalid/Zone")


@pytest.mark.skipif(
    os.getenv("SCHEDULE_TEMP_PG") != "isolated", reason="use isolated launcher"
)
def test_schedule(tmp_path):
    from test_skill_load import instance
    from app.database import engine, SessionLocal
    from app.auth import create_access_token
    from alembic import command
    from alembic.config import Config
    from sqlalchemy.schema import CreateTable

    assert engine.url.username == "testonly" and engine.url.host == "127.0.0.1"
    assert engine.url.database == "postgres" and not os.environ["EMAIL_PASSWORD"]
    with engine.begin() as db:
        assert (
            db.scalar(text("SELECT count(*) FROM pg_tables WHERE schemaname='public'"))
            == 0
        )
        db.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        # Newer tables that point at interviews are added after the migration.
        later = {t for t in m.Base.metadata.sorted_tables if t.name in ("interviews", "interview_calendars", "interview_events")}
        for t in m.Base.metadata.sorted_tables:
            if any(f.column.table in later for f in t.foreign_keys):
                later.add(t)
        m.Base.metadata.create_all(
            db,
            tables=[
                t
                for t in m.Base.metadata.sorted_tables
                if t.name
                not in ("interviews", "interview_calendars", "interview_events")
                and t not in later
            ],
        )
        # Construct the prior table shape without altering an existing database.
        m.Interview.status.type.create(db, checkfirst=True)
        ddl = str(CreateTable(m.Interview.__table__).compile(engine))
        db.exec_driver_sql(
            "\n".join(line for line in ddl.splitlines() if "round_number" not in line)
        )
        db.exec_driver_sql(
            "CREATE UNIQUE INDEX ix_interviews_application_id ON interviews(application_id)"
        )
    headers = {}
    with SessionLocal.begin() as db:
        for i in range(1, 7):
            u = m.User(
                id=i,
                name=f"Demo {i}",
                email=f"user{i}@example.org",
                password="disabled",
                role="company" if i < 3 else "user",
            )
            db.add(u)
            headers[i] = {
                "Authorization": "Bearer "
                + create_access_token(dict(id=i, sub=u.email))
            }
        db.flush()
        for i in (1, 2):
            db.add(m.Company(id=i, user_id=i, name=f"Team {i}", approved=True))
        db.flush()
        for i in (1, 2):
            db.add(m.Job(id=i, title="Developer", company_id=i))
        db.flush()
        for i, (job, uid) in enumerate([(1, 3), (1, 4), (2, 3), (2, 5), (1, 6)], 1):
            db.add(m.Application(id=i, job_id=job, user_id=uid))
        db.flush()
        db.execute(
            text(
                """INSERT INTO interviews(application_id,job_id,user_id,status,created_at,notes)
                     VALUES(5,1,6,'cancelled',now(),'legacy')"""
            )
        )
    cfg = Config("alembic.ini")
    command.stamp(cfg, "0028_ml_preferences")
    command.upgrade(cfg, "0029_interview_schedule")
    m.Base.metadata.create_all(engine)
    with SessionLocal() as db:
        row = db.query(m.Interview).one()
        assert row.round_number == 1 and row.notes == "legacy"
    with SessionLocal.begin() as db:
        exam = m.Assessment(
            company_id=1, title="Synthetic timed test", duration_minutes=60
        )
        db.add(exam)
        db.flush()
        now = m.utc_now_naive()
        db.add(
            m.AssessmentAssignment(
                candidate_id=3,
                assessment_id=exam.id,
                status="in_progress",
                started_at=now,
            )
        )
        db.flush()
        assert (now, now + timedelta(hours=1)) in s.busy(
            db, db.get(m.Application, 1), [1], now, now + timedelta(hours=2)
        )
    with ExitStack() as stack:
        clients = [stack.enter_context(instance(tmp_path, i)) for i in range(2)]
        workflow(clients, headers, SessionLocal)
        if os.getenv("SCHEDULE_BROWSER") == "1":
            browser_check(clients[0], headers)


def browser_check(client, headers):
    """Serve built assets from dist in memory, and route requests to the isolated API only."""
    import json
    from pathlib import Path
    from urllib.parse import urlsplit
    from playwright.sync_api import sync_playwright, expect

    dist = Path("../frontend/dist").resolve()
    assert (dist / "index.html").exists()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel="msedge", headless=True, args=["--disable-background-networking"]
        )

        def page_for(uid, role, url, width):
            page = browser.new_page(
                viewport=dict(width=width, height=850), service_workers="block"
            )
            auth = dict(
                state=dict(
                    token=headers[uid]["Authorization"][7:],
                    role=role,
                    name="Synthetic",
                    email="demo@example.invalid",
                ),
                version=0,
            )
            base = "http://127.0.0.1:5173"

            def route(r):
                req = r.request
                u = urlsplit(req.url)
                if u.netloc == "127.0.0.1:8000":
                    if req.method == "OPTIONS":
                        r.fulfill(
                            status=204,
                            headers={
                                "Access-Control-Allow-Origin": base,
                                "Access-Control-Allow-Headers": "authorization,content-type",
                                "Access-Control-Allow-Methods": "GET,POST,PUT,OPTIONS",
                            },
                        )
                        return
                    res = client.request(
                        req.method,
                        u.path + ("?" + u.query if u.query else ""),
                        headers={
                            k: v
                            for k, v in req.headers.items()
                            if k in ("authorization", "content-type")
                        },
                        content=req.post_data_buffer,
                    )
                    if res.status_code >= 400:
                        print("SCHED api", req.method, u.path, res.status_code)
                    r.fulfill(
                        status=res.status_code,
                        body=res.content,
                        headers={
                            "Access-Control-Allow-Origin": base,
                            "Content-Type": "application/json",
                        },
                    )
                elif u.netloc == "127.0.0.1:5173":
                    path = (dist / u.path.lstrip("/")).resolve()
                    if not path.is_relative_to(dist):
                        r.abort()
                    else:
                        r.fulfill(path=path if path.is_file() else dist / "index.html")
                else:
                    r.abort()

            page.on("pageerror", lambda e: print("SCHED page error", type(e).__name__))
            page.on(
                "console",
                lambda msg: (
                    print("SCHED module MIME error") if "MIME" in msg.text else None
                ),
            )
            page.route("**/*", route)
            page.goto(base)
            page.evaluate(
                "(v)=>localStorage.setItem('recruito-auth',JSON.stringify(v))", auth
            )
            page.goto(base + url)
            page.set_default_timeout(6000)
            return page

        try:
            owner = page_for(1, "company", "/company/applicants/5", 1280)
            owner.wait_for_load_state("networkidle")
            owner.get_by_text("Find an interview time", exact=True).click()
            owner.get_by_label("engineer", exact=True).check()
            owner.get_by_role("button", name="Rank available times").click()
            owner.get_by_role("radio").first.check()
            owner.get_by_role("button", name="Confirm selected time").click()
            expect(owner.get_by_text("Booked.", exact=False)).to_be_visible()
            print("SCHED browser recruiter confirmed")
            candidate = page_for(6, "user", "/dashboard/interview", 390)
            candidate.get_by_role("button", name="Accept", exact=True).click()
            expect(
                candidate.get_by_text("Round 1 · accepted", exact=True)
            ).to_be_visible()
            candidate.get_by_role("button", name="Request rescheduling").click()
            expect(
                candidate.get_by_text("Round 1 · reschedule requested", exact=True)
            ).to_be_visible()
            candidate.get_by_text("My availability", exact=False).first.click()
            candidate.get_by_label("Preferred start").select_option("morning")
            candidate.get_by_role("button", name="Save availability").click()
            expect(
                candidate.get_by_text("Saved. Existing", exact=False)
            ).to_be_visible()
            print("SCHED browser mobile accept, request, availability passed")
            owner.goto("http://127.0.0.1:5173/company/interview")
            expect(
                owner.get_by_text("Candidate: reschedule requested", exact=True)
            ).to_be_visible()
            owner.get_by_role("button", name="Sessions and calendars").click()
            expect(
                owner.get_by_text("Round 1 · reschedule requested", exact=True)
            ).to_be_visible()
            owner.get_by_text("Interviewer calendars", exact=False).first.click()
            owner.get_by_label("Team member").select_option("new")
            owner.get_by_label("Interviewer name or team identifier").fill("QA panel")
            owner.get_by_role("button", name="Save availability").click()
            expect(owner.get_by_text("Saved. Existing", exact=False)).to_be_visible()
            print("SCHED browser recruiter calendar and response passed")
        finally:
            browser.close()


def workflow(clients, headers, SessionLocal):
    prefix = "/interview-scheduling"

    def req(uid, method, path, payload=None, expected=200, node=0):
        r = clients[node].request(
            method, path, headers=headers.get(uid, {}), json=payload
        )
        assert r.status_code == expected, (path, r.status_code, expected)
        return r.json()

    def post(uid, path, data, status=200):
        return req(uid, "POST", prefix + path, data, status)

    def cal(uid, name="self", zone="UTC", start="07:00", end="19:00", status=200):
        return req(
            uid,
            "PUT",
            prefix + "/calendars",
            dict(
                label=name,
                zone=zone,
                windows=[dict(day=i, start=start, end=end) for i in range(7)],
            ),
            status,
        )

    req(0, "GET", prefix + "/calendars", expected=401)
    cal(3, zone="Bogus", status=422)
    cal(3, start="20:00", status=422)
    cal(3, "unauthorized", status=403)
    a = cal(1)["id"]
    b = cal(1, "Engineer", "Asia/Kolkata", "13:00", "22:00")["id"]
    c = cal(2)["id"]
    lo = (datetime.now(timezone.utc) + timedelta(days=2)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    cfg = dict(
        application_id=1,
        round_number=1,
        panel=[a, b],
        duration=45,
        buffer=15,
        after=lo.isoformat(),
        before=(lo + timedelta(days=14)).isoformat(),
    )
    post(1, "/suggest", cfg, 409)
    assert len(req(1, "GET", prefix + "/calendars/history")) == 2
    assert req(3, "GET", prefix + "/calendars/history") == []
    for i in [3, 4, 5, 6]:
        cal(i)
    post(1, "/suggest", dict(cfg, panel=[c]), 422)
    post(2, "/suggest", cfg, 404)
    post(3, "/suggest", cfg, 403)
    post(1, "/suggest", dict(cfg, after="2027-05-01T00:00"), 422)
    times = []
    for i in range(10):
        t = perf_counter()
        result = post(1, "/suggest", cfg)
        times.append((perf_counter() - t) * 1000)
    slots = result["slots"]
    assert len(slots) == 30 and all(
        slots[i]["score"] >= slots[i + 1]["score"] for i in range(29)
    )
    assert all(7 <= datetime.fromisoformat(slot["start"]).hour < 16 for slot in slots)
    print(
        "SCHED suggestions 14 days, 3 people, feasible",
        result["total"],
        "median/max ms",
        round(median(times), 2),
        round(max(times), 2),
    )
    key = lambda: uuid4().hex
    # A preview must not authorize a slot once availability changes.
    me = req(3, "GET", prefix + "/calendars")[0]
    me.pop("id")
    me["unavailable"] = [slots[0]["start"][:10]]
    req(3, "PUT", prefix + "/calendars", me)
    post(1, "/confirm", dict(cfg, start=slots[0]["start"], key=key()), 409)
    me["unavailable"] = []
    req(3, "PUT", prefix + "/calendars", me, 409)
    me["version"] = 2
    req(3, "PUT", prefix + "/calendars", me)
    book = dict(cfg, start=slots[0]["start"], key=key())

    def race(payloads):
        def send(pair):
            i, p = pair
            return clients[i % 2].post(prefix + "/confirm", headers=headers[1], json=p)

        with ThreadPoolExecutor(12) as pool:
            return list(pool.map(send, enumerate(payloads)))

    t = perf_counter()
    results = race([dict(book, key=key(), application_id=1 + i % 2) for i in range(12)])
    assert sorted(r.status_code for r in results) == [200] + [409] * 11
    print("SCHED 12-way collision ms", round((perf_counter() - t) * 1000, 2))
    original = next(r.json() for r in results if r.status_code == 200)
    aid = original["application_id"]
    user = aid + 2
    iid = original["id"]
    path = f"/{iid}/response"
    other = 3 - aid
    who = other + 2
    req(who, "GET", prefix + f"/{iid}/history", expected=404)
    respond = dict(action="accept", key=key(), version=1)
    post(who, path, respond, 404)
    post(1, path, respond, 403)
    assert post(user, path, respond)["response"] == "accepted"
    assert post(user, path, respond)["version"] == 2
    post(user, path, dict(respond, action="decline"), 409)
    post(user, path, dict(action="request_reschedule", key=key(), version=2))
    assert post(1, "/confirm", dict(book, application_id=other, key=key()), 409)
    req(
        1,
        "POST",
        "/interviews",
        dict(application_id=other, scheduled_at=book["start"]),
        409,
    )
    if aid == 1:
        post(2, "/confirm", dict(book, application_id=3, panel=[c], key=key()), 409)
    post(1, "/suggest", dict(cfg, application_id=aid, round_number=2), 409)
    move = dict(cfg, application_id=aid, interview_id=iid, version=3, panel=[a])
    new = post(1, "/suggest", move)["slots"][-1]["start"]
    changed = post(1, "/confirm", dict(move, start=new, key=key()))
    assert changed["response"] == "pending" and changed["id"] == iid
    post(1, "/confirm", dict(move, start=new, key=key()), 409)
    post(user, path, dict(action="decline", version=4, key=key()))
    same = race([dict(book, application_id=1, key="synthetic-retry-key")] * 12)
    assert (
        all(r.status_code == 200 for r in same)
        and len({r.json()["id"] for r in same}) == 1
    )
    booked = same[0].json()
    post(2, "/confirm", dict(book, application_id=3, panel=[c], key=key()), 409)
    req(2, "PUT", "/interviews/" + str(booked["id"]), dict(status="cancelled"), 403)
    req(
        1,
        "PUT",
        "/interviews/" + str(booked["id"]),
        dict(status="completed", score=9, notes="private"),
    )
    safe = req(3, "GET", "/interviews/" + str(booked["id"]))
    assert (
        safe["score"] is None
        and safe["notes"] is None
        and "panel" not in safe["interview_preferences"]
    )
    second = post(
        1,
        "/confirm",
        dict(
            book,
            round_number=2,
            key=key(),
            duration=30,
            start=(lo + timedelta(days=4, hours=12)).isoformat(),
        ),
    )
    post(1, f"/{second['id']}/response", dict(action="cancel", version=1, key=key()))
    hist = req(user, "GET", prefix + f"/{iid}/history")
    assert [e["action"] for e in hist] == [
        "scheduled",
        "accept",
        "request_reschedule",
        "rescheduled",
        "decline",
    ]
    assert all("panel" not in e for e in hist)
    with SessionLocal() as db:
        assert db.query(m.Interview).count() == 4
        assert (
            db.query(m.InterviewEvent)
            .filter_by(request_key="synthetic-retry-key")
            .count()
            == 1
        )
        assert db.get(m.Application, 1).status == "interviewed"
    manual = dict(
        application_id=4,
        scheduled_at=(lo + timedelta(days=6, hours=12)).isoformat(),
        request_key=key(),
    )
    legacy = req(2, "POST", "/interviews", manual, 201)
    assert req(2, "POST", "/interviews", manual, 201)["id"] == legacy["id"]
    req(2, "PUT", f"/interviews/{legacy['id']}", dict(status="cancelled"))
    again = req(2, "POST", "/interviews", dict(manual, request_key=key()), 201)
    assert legacy["id"] != again["id"]
    assert req(2, "GET", f"/interviews/{legacy['id']}")["status"] == "cancelled"
    print("SCHED migration, rounds, idempotency, responses, privacy, audit passed")

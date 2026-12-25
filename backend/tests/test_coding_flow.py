"""Full coding API tests using synthetic accounts, SQLite and the Docker runner."""
from datetime import datetime, timedelta
import secrets

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import models as m
from app.deps import get_db
from app.routes import auth_routes, coding_tests
from app.services import coding_tests as bank
from app.utils import hash_password


def synthetic_client():
    engine = create_engine("sqlite://", poolclass=StaticPool,
                           connect_args={"check_same_thread": False})
    for table in (m.User, m.Company, m.Job, m.Application, m.CodingTest,
                  m.CodingProblem, m.CodingSubmission):
        table.__table__.create(engine)
    db = Session(engine)
    password = secrets.token_hex(16)
    hashed = hash_password(password)
    for i in (1, 2):
        db.add(m.User(id=i, name=f"Student{i}", email=f"demo{i}@example.org", password=hashed))
    db.add_all([m.Company(id=1, user_id=2, name="ExampleWorks"),
                m.Job(id=1, company_id=1, title="Developer"),
                m.Application(id=1, user_id=1, job_id=1)])
    db.commit()
    app = FastAPI()
    app.include_router(auth_routes.router)
    app.include_router(coding_tests.router)
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app), password, db


def login(client, password, i):
    res = client.post("/login", json={"email": f"demo{i}@example.org", "password": password})
    assert res.status_code == 200
    client.headers["Authorization"] = "Bearer " + res.json()["access_token"]


def test_rotation():
    for _ in range(20):
        problems = bank.draw_problems(5)
        assert len({p["title"] for p in problems}) == 5
        assert {p["difficulty"] for p in problems} == {"easy", "medium", "hard"}


def test_coding_flow(monkeypatch):
    client, password, db = synthetic_client()
    monkeypatch.setenv("CODING_TEST_PROBLEM_COUNT", "5")
    monkeypatch.setattr(bank, "draw_problems", lambda n: bank.QUESTION_BANK[5:5+n])
    root = "/coding-tests"
    start = {"application_id": 1}
    assert client.post(root, json=start).status_code == 401
    login(client, password, 1)
    paper = client.post(root, json=start)
    assert paper.status_code == 201
    assert "hidden_cases" not in paper.text and "duration_seconds" not in paper.text
    assert 4490 <= paper.json()["remaining_seconds"] <= 4500
    path = root + "/1"
    assert client.post(root, json=start).status_code == 409
    login(client, password, 2)
    assert client.get(path).status_code == 403
    assert client.post(root, json=start).status_code == 403
    login(client, password, 1)
    for language, code in [
        ("python", "from itertools import accumulate; print(*accumulate(map(int,input().split())))"),
        ("java", "import java.util.*; public class Main {public static void main(String[] args){"
                 "Scanner in=new Scanner(System.in);int s=0;while(in.hasNextInt()){s+=in.nextInt();System.out.print(s+\" \");}}}"),
        ("cpp", "#include <iostream>\nint main(){int s=0,x;while(std::cin>>x){s+=x;std::cout<<s<<\" \";}}"),
    ]:
        payload = dict(language=language, code=code, problem_index=0)
        run = client.post(path + "/run", json=payload)
        assert run.status_code == 200 and sum(c["passed"] for c in run.json()["test_results"]) == 2
        grade = client.post(path + "/submit", json=payload)
        assert grade.status_code == 200 and grade.json()["score"] == 100
        assert all(not r["stderr"] and not r["stdout"] for r in grade.json()["results"])
    assert client.get(path).json()["solved_count"] == 1
    assert db.query(m.CodingSubmission).count() == 1
    from app.services.code_executor import ExecutionResult
    monkeypatch.setattr(coding_tests, "execute_code", lambda *args, **kwargs: ExecutionResult(error="offline"))
    assert client.post(path + "/submit", json=payload).status_code == 503
    assert db.query(m.CodingSubmission).one().score == 100
    result = client.post(path + "/finish").json()
    assert result["solve_summary"] == dict(independent=1, hints=0, answer=0, unsolved=4, unknown=0)
    assert result["score"] == 20 and result["status"] == "completed"
    assert client.post(path + "/submit", json=payload).status_code == 400
    assert client.get(root).json()[0]["score"] == 20
    assert client.post(root, json=start).status_code == 201
    db.get(m.CodingTest, 2).started_at = datetime.utcnow() - timedelta(hours=2)
    db.commit()
    assert client.post(root + "/2/run", json=payload).status_code == 400
    assert client.get(root + "/2").json()["status"] == "completed"


def test_runner_down_does_not_start_timer(monkeypatch):
    client, password, db = synthetic_client()
    login(client, password, 1)

    def offline():
        raise coding_tests.SandboxUnavailableError("private diagnostic")

    monkeypatch.setattr(coding_tests, "prepare_code_runner", offline)
    response = client.post("/coding-tests", json={"application_id": 1})
    assert response.status_code == 503
    assert "private diagnostic" not in response.text
    assert db.query(m.CodingTest).count() == 0


def test_guides_are_private_and_progressive(monkeypatch):
    client, password, db = synthetic_client()
    monkeypatch.setattr(coding_tests, "prepare_code_runner", lambda: None)
    monkeypatch.setattr(bank, "draw_problems", lambda n: bank.QUESTION_BANK)
    login(client, password, 1)
    response = client.post("/coding-tests", json={"application_id": 1})
    assert response.status_code == 201
    paper = response.json()
    counts = paper.pop("solve_summary")
    assert counts == dict(independent=0, hints=0, answer=0, unsolved=len(paper["problems"]), unknown=0)
    assert '"approach"' not in response.text and response.text.count('"hints"') == 1
    assert all("hint" not in problem and "hints" not in problem for problem in paper["problems"])
    problems = response.json()["problems"]
    assert len(problems) == len(bank.QUESTION_BANK)
    for problem in problems:
        base = f"/coding-tests/1/problems/{problem['problem_index']}/guide/"
        first = client.post(base + "hint1").json()
        second = client.post(base + "hint2").json()
        assert set(first) == set(second) == {"hint", "views"}
        assert first["hint"] and second["hint"] and first != second
        for language in ("python", "java", "cpp"):
            answer = client.post(base + language).json()
            assert set(answer) == {"code", "approach", "time", "space", "views"}
            assert all(answer.values())
    assert client.post(base + "hidden_cases").status_code == 422
    login(client, password, 2)
    assert client.post(base + "python").status_code == 403
    client.headers.pop("Authorization")
    assert client.post(base + "hint1").status_code == 401
    db.close()


def test_first_solve_and_post_test_review(monkeypatch):
    from app.services.code_executor import ExecutionResult, TestCaseResult
    client, password, db = synthetic_client()
    monkeypatch.setattr(coding_tests, "prepare_code_runner", lambda: None)
    monkeypatch.setenv("CODING_TEST_PROBLEM_COUNT", "5")
    monkeypatch.setattr(coding_tests, "execute_code", lambda lang, code, cases, **kw:
                        ExecutionResult(test_results=[
                            TestCaseResult(i, True, "passed") for i in range(len(cases))
                        ]))
    login(client, password, 1)
    root = "/coding-tests/1"
    assert client.post("/coding-tests", json={"application_id": 1}).status_code == 201
    def view(index, item):
        assert client.post(f"{root}/problems/{index}/guide/{item}").status_code == 200
    view(1, "hint1")
    view(2, "hint1")
    view(2, "cpp")
    view(3, "python")
    legacy = db.query(m.CodingProblem).filter_by(problem_index=4).one()
    legacy.guide_usage = None
    db.commit()
    for i in (0, 1, 2, 4, 0):
        payload = dict(language="python", problem_index=i, code="print(1)")
        assert client.post(root + "/submit", json=payload).status_code == 200
        view(i, "java")
    assert client.post(root + "/finish").status_code == 200
    view(0, "python")
    login(client, password, 1)
    problems = client.get(root).json()["problems"]
    assert [p["first_solve"] for p in problems] == [
        "independent", "hints", "answer", None, "unknown"
    ]
    expected = dict(independent=1, hints=1, answer=1, unsolved=1, unknown=1)
    assert client.get(root).json()["solve_summary"] == expected
    assert client.get("/coding-tests").json()[0]["solve_summary"] == expected
    assert problems[0]["guide_views"] == ["java", "python"]
    assert problems[1]["guide_views"] == ["hint1", "java"]
    db.close()

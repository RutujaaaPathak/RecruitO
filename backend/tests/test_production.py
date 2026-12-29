"""Settings that a public server must not start with, and what it does not show."""
import asyncio
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from app import config, main
from app.services import recruitment_mart as mart

GOOD = dict(RECRUITO_ENV="production", CORS_ORIGINS="https://example.com", EMAIL_ADDRESS="a@example.com", EMAIL_PASSWORD="x",
            BYPASS_EMAIL_OTP="false", RATE_LIMIT_ENABLED="true", ADMIN_PASSWORD="long-and-private",
            DATABASE_URL="postgresql://recruito:strong@db:5432/recruito")


def use(monkeypatch, **changes):
    for name, value in {**GOOD, **changes}.items():
        monkeypatch.setenv(name, value)


def test_good_settings_pass(monkeypatch):
    use(monkeypatch)
    assert config.production() and config.production_problems() == []


@pytest.mark.parametrize("name,value", [
    ("BYPASS_EMAIL_OTP", "true"), ("RATE_LIMIT_ENABLED", "false"), ("EMAIL_PASSWORD", ""), ("CORS_ORIGINS", ""),
    ("CORS_ORIGINS", "http://localhost:5173"), ("CORS_ORIGINS", "https://example.com,*"),
    ("DATABASE_URL", "postgresql://postgres:postgres@db/recruito"), ("ADMIN_PASSWORD", "change-me-strong-password")])
def test_server_does_not_start_with_unsafe_settings(monkeypatch, name, value):
    use(monkeypatch, **{name: value})
    problems = config.production_problems()
    assert len(problems) == 1 and name in problems[0]

    async def start():
        async with main.lifespan(main.app):
            pytest.fail("It started")
    with pytest.raises(RuntimeError, match=name):
        asyncio.run(start())


@pytest.mark.parametrize("env,shown", [("production", False), ("", True)])
def test_api_documentation_is_for_developers(env, shown):
    code = "from app.main import app; print(app.docs_url, app.redoc_url, app.openapi_url)"
    out = subprocess.run([sys.executable, "-B", "-c", code], env=dict(os.environ, RECRUITO_ENV=env), capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert ("/docs" in out.stdout) is shown and ("/openapi.json" in out.stdout) is shown


def test_reporting_accepts_only_named_database_hosts(monkeypatch):
    from sqlalchemy.engine import make_url
    monkeypatch.delenv("ML_TEMP_PG", raising=False)
    at = lambda host: SimpleNamespace(url=make_url(f"postgresql://recruito:x@{host}/recruito"))
    monkeypatch.delenv("RECRUITO_DATABASE_HOSTS", raising=False)
    assert mart.origin(at("localhost"), False) == "operational"
    with pytest.raises(PermissionError):
        mart.origin(at("db"), False)
    monkeypatch.setenv("RECRUITO_DATABASE_HOSTS", "db")
    assert mart.origin(at("db"), False) == "operational"
    with pytest.raises(PermissionError):
        mart.origin(at("elsewhere"), False)


def test_visitors_do_not_read_mail_settings(monkeypatch):
    from fastapi import HTTPException
    from app.routes.auth_routes import send_email_otp
    use(monkeypatch, EMAIL_PASSWORD="")
    with pytest.raises(HTTPException) as caught:
        send_email_otp("a@example.com", "123456")
    assert "EMAIL" not in caught.value.detail and "try again" in caught.value.detail
    monkeypatch.setenv("RECRUITO_ENV", "")
    with pytest.raises(HTTPException) as caught:
        send_email_otp("a@example.com", "123456")
    assert "EMAIL_PASSWORD" in caught.value.detail


def test_administrator_needs_a_usable_email(monkeypatch):
    from app import seed_admin
    monkeypatch.setattr(seed_admin, "SessionLocal", lambda: pytest.fail("The database was opened"))
    monkeypatch.setenv("ADMIN_PASSWORD", "long-and-private")
    monkeypatch.setenv("ADMIN_EMAIL", "admin@localhost")
    with pytest.raises(SystemExit, match="ADMIN_EMAIL"):
        seed_admin.seed_admin()


def test_api_asks_the_runner_and_reports_its_absence(monkeypatch):
    import httpx
    from fastapi.testclient import TestClient
    from app.execution import runner
    from app.services import code_executor as sandbox
    token, cases = "t" * 40, [dict(input="1", expected="1")]
    monkeypatch.setenv("CODE_RUNNER_TOKEN", token)
    client = TestClient(runner.app)
    assert client.get("/ready").status_code == client.post("/run", json={}).status_code == 403

    done = sandbox.ExecutionResult(test_results=[sandbox.TestCaseResult(0, True, "passed", "1")], total_time_ms=5)
    monkeypatch.setattr(runner, "sandbox", SimpleNamespace(execute_code=lambda *a, **k: done))
    monkeypatch.setattr(httpx, "request", lambda method, url, json, headers, **_: client.request(
        method, url.removeprefix("http://runner"), json=json, headers=headers))
    monkeypatch.setattr(sandbox, "RUNNER_URL", "http://runner")
    assert sandbox.execute_code("python", "print(1)", cases) == done

    def away(*_, **__):
        raise httpx.ConnectError("away")
    monkeypatch.setattr(httpx, "request", away)
    assert sandbox.execute_code("python", "print(1)", cases).error
    with pytest.raises(sandbox.SandboxUnavailableError):
        sandbox.prepare_code_runner()

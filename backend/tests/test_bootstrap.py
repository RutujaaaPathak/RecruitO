"""Importing the application must not touch a database. Startup must not run ahead of migrations."""
import os
from pathlib import Path
import subprocess
import sys

import pytest
from sqlalchemy import Column, Integer, MetaData, Table, create_engine, inspect, text
from sqlalchemy.pool import StaticPool

from app import bootstrap

BACKEND = Path(__file__).resolve().parent.parent

# Every connection attempt fails the import, whichever driver or module makes it.
PROBE = """
import importlib, pkgutil, sqlalchemy as sa
from sqlalchemy.engine import Engine
from sqlalchemy.pool import Pool
def refuse(*a, **k):
    raise AssertionError("database used during import")
Engine.connect = Engine.begin = Engine.raw_connection = Pool.connect = refuse
import app
for found in pkgutil.walk_packages(app.__path__, "app."):
    importlib.import_module(found.name)
import app.main
print("imported", len(app.main.app.routes))
"""


def test_imports_never_use_the_database():
    env = dict(os.environ, DATABASE_URL="postgresql://nobody:none@127.0.0.1:1/none", RECRUITO_ML_WORKER="off")
    result = subprocess.run([sys.executable, "-B", "-c", PROBE], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=180)
    assert result.returncode == 0 and "imported" in result.stdout, result.stderr[-1500:]


@pytest.fixture
def database(monkeypatch):
    monkeypatch.setattr(bootstrap, "heads", lambda: {"0002_new"})
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    # SQLite has no extensions, so only that one statement is skipped.
    from sqlalchemy import event

    @event.listens_for(engine, "before_cursor_execute", retval=True)
    def skip(conn, cursor, statement, parameters, context, executemany):
        return ("select 1" if statement.startswith("CREATE EXTENSION") else statement), parameters
    metadata = MetaData()
    for name in ("users", "new_feature"):
        Table(name, metadata, Column("id", Integer, primary_key=True))
    yield engine, metadata
    engine.dispose()


def tables(engine):
    return set(inspect(engine).get_table_names())


def revision(engine, name):
    with engine.begin() as conn:
        conn.execute(text("create table alembic_version (version_num varchar(32))"))
        if name:
            conn.execute(text("insert into alembic_version values (:name)"), dict(name=name))


def test_fresh_database_gets_every_table(database):
    engine, metadata = database
    assert bootstrap.prepare(engine, metadata) == ["new_feature", "users"]
    assert tables(engine) == {"users", "new_feature"}
    assert bootstrap.prepare(engine, metadata) == []


@pytest.mark.parametrize("current", ["0001_old", None])
def test_pending_migration_blocks_table_creation(database, caplog, current):
    engine, metadata = database
    metadata.tables["users"].create(engine)
    revision(engine, current)
    assert bootstrap.prepare(engine, metadata) == []
    assert "new_feature" not in tables(engine)
    assert "alembic upgrade head" in caplog.text


def test_current_database_only_gains_missing_tables(database):
    """email_otps has no migration, so a current database still depends on this."""
    engine, metadata = database
    metadata.tables["users"].create(engine)
    with engine.begin() as conn:
        conn.execute(text("insert into users values (7)"))
    revision(engine, "0002_new")
    assert bootstrap.prepare(engine, metadata) == ["new_feature"]
    with engine.connect() as conn:
        assert conn.scalar(text("select id from users")) == 7


def test_real_migrations_have_one_head():
    assert len(bootstrap.heads()) == 1

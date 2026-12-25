"""Database preparation at server startup. Importing the application never touches a database."""
import logging
from pathlib import Path

from sqlalchemy import inspect, text

log = logging.getLogger("recruito.bootstrap")
MIGRATIONS = Path(__file__).resolve().parent.parent / "alembic"


def heads():
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS).replace("%", "%%"))
    return set(ScriptDirectory.from_config(config).get_heads())


def prepare(engine, metadata):
    """Create missing tables unless the database still has migrations to run.

    A pending migration must create its own tables, because it also seeds and
    transforms data. Creating them early would leave them empty.
    Returns the names of the tables that were created.
    """
    with engine.begin() as conn:
        existing = set(inspect(conn).get_table_names())
        if "alembic_version" in existing:
            current = set(conn.scalars(text("select version_num from alembic_version")))
            expected = heads()
            if current != expected:
                log.warning("Database revision is %s but this code expects %s. No tables were created. "
                            "Back up the database, then run: python -m alembic upgrade head",
                            ", ".join(sorted(current)) or "empty", ", ".join(sorted(expected)))
                return []
        missing = [t.name for t in metadata.sorted_tables if t.name not in existing]
        if missing:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            metadata.create_all(conn)
            log.info("Created %d missing tables: %s", len(missing), ", ".join(missing))
        return missing

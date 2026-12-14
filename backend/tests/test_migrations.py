"""The Alembic migrations build the same schema as the models (no drift)."""

from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

from app.config import BACKEND_DIR
from app.models import Base


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "migrated.db"


def alembic_config(db_path: Path) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path.as_posix()}")
    config.attributes["configure_logger"] = False
    return config


def test_upgrade_applies_to_empty_database_and_matches_models(db_path):
    command.upgrade(alembic_config(db_path), "head")

    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    with engine.connect() as conn:
        context = MigrationContext.configure(conn, opts={"compare_type": True})
        diff = compare_metadata(context, Base.metadata)
        tables = set(inspect(conn).get_table_names())
        index_sql = conn.scalar(
            text("SELECT sql FROM sqlite_master WHERE name = :name"),
            {"name": "uq_access_requests_open_per_user_resource"},
        )
    engine.dispose()

    assert diff == [], f"Models and migrations differ: {diff}"
    assert {"users", "resources", "access_requests", "audit_events"} <= tables
    # compare_metadata does not look at index WHERE clauses, so check the partial index here.
    assert "WHERE status IN ('pending', 'provisioning')" in index_sql


def test_downgrade_removes_everything(db_path):
    config = alembic_config(db_path)
    command.upgrade(config, "head")
    command.downgrade(config, "base")

    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    with engine.connect() as conn:
        tables = set(inspect(conn).get_table_names())
    engine.dispose()
    assert tables == {"alembic_version"}

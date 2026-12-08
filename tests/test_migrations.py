from __future__ import annotations

import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "clawhunt_2361_migrations"
EXPECTED_TABLES = {
    "app_user",
    "sales_lead",
    "sales_stage_log",
    "sales_stage_sla",
    "sales_stage_reminder",
    "config_change_log",
    "notification_log",
}

pytestmark = pytest.mark.skipif(
    TEST_DATABASE_URL is None,
    reason="set TEST_DATABASE_URL to run the migration test against PostgreSQL",
)


def test_upgrade_and_downgrade(monkeypatch):
    monkeypatch.setenv("SALES_DATABASE_URL", TEST_DATABASE_URL)
    monkeypatch.setenv("SALES_DB_SCHEMA", SCHEMA)
    admin = create_engine(TEST_DATABASE_URL, future=True)
    with admin.begin() as connection:
        connection.execute(text(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))

    from alembic import command
    from alembic.config import Config

    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))

    command.upgrade(config, "head")
    upgraded = set(inspect(admin).get_table_names(schema=SCHEMA))
    assert EXPECTED_TABLES <= upgraded
    assert "alembic_version" in upgraded

    command.downgrade(config, "base")
    downgraded = set(inspect(admin).get_table_names(schema=SCHEMA))
    assert EXPECTED_TABLES.isdisjoint(downgraded)
    assert downgraded <= {"alembic_version"}
    admin.dispose()


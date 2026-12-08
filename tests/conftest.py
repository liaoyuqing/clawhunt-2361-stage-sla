from __future__ import annotations

import os
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
TEST_DB_SCHEMA = os.environ.get("TEST_DB_SCHEMA", "clawhunt_2361_test")

if TEST_DATABASE_URL:
    _admin = create_engine(TEST_DATABASE_URL, future=True)
    with _admin.begin() as _connection:
        _connection.execute(text(f'DROP SCHEMA IF EXISTS "{TEST_DB_SCHEMA}" CASCADE'))
        _connection.execute(text(f'CREATE SCHEMA "{TEST_DB_SCHEMA}"'))
    _admin.dispose()
    engine = create_engine(
        TEST_DATABASE_URL,
        future=True,
        connect_args={"options": f"-csearch_path={TEST_DB_SCHEMA}"},
    )
else:
    engine = create_engine(
        "sqlite+pysqlite://",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)

from app.clock import FrozenClock  # noqa: E402
from app.db import get_db  # noqa: E402
from app.deps import clock_dependency  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _create_schema():
    Base.metadata.create_all(engine)
    yield


@pytest.fixture()
def db():
    session = TestingSession()
    try:
        for table in reversed(Base.metadata.sorted_tables):
            session.execute(table.delete())
        session.commit()
        yield session
    finally:
        session.close()


@pytest.fixture()
def clock() -> FrozenClock:
    return FrozenClock(datetime(2026, 2, 10, 0, 0, 0, tzinfo=timezone.utc))


@pytest.fixture()
def client(db, clock):
    from fastapi.testclient import TestClient

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[clock_dependency] = lambda: clock
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


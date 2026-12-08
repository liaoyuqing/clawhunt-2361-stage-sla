from __future__ import annotations

from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings


def _connect_args() -> dict:
    args: dict = {}
    if settings.database_url.startswith("sqlite"):
        args["check_same_thread"] = False
    if settings.db_schema and settings.is_postgres:
        args["options"] = f"-csearch_path={settings.db_schema}"
    return args


engine = create_engine(
    settings.database_url,
    future=True,
    pool_pre_ping=True,
    connect_args=_connect_args(),
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


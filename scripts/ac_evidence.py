"""HTTP-level evidence for the configuration endpoint and the role check (AC4)."""
from __future__ import annotations

import json
import logging
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.clock import FrozenClock  # noqa: E402
from app.constants import DEFAULT_LIMIT_HOURS, PIPELINE_STAGES  # noqa: E402
from app.db import get_db  # noqa: E402
from app.deps import clock_dependency  # noqa: E402
from app.main import app  # noqa: E402
from app.models import AppUser, Base, ConfigChangeLog, SalesStageSla  # noqa: E402

ORG_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")
SITE_ID = uuid.UUID("00000000-0000-4000-8000-0000000000a1")
URL = "/api/sales/stage-sla"
CHANGES_URL = "/api/sales/stage-sla/changes"

engine = create_engine(
    "sqlite+pysqlite://",
    future=True,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)
Base.metadata.create_all(engine)


def emit(step: str, **payload) -> None:
    print(json.dumps({"step": step, **payload}, ensure_ascii=False, default=str))


def make_user(session, role: str, name: str, supervisor_id: uuid.UUID | None = None) -> AppUser:
    user = AppUser(
        id=uuid.uuid4(),
        org_id=ORG_ID,
        site_id=SITE_ID,
        name=name,
        role=role,
        supervisor_id=supervisor_id,
        is_active=True,
    )
    session.add(user)
    session.commit()
    return user


def payload(overrides: dict | None = None) -> dict:
    overrides = overrides or {}
    items = []
    for stage in PIPELINE_STAGES:
        item = {
            "stage": stage,
            "limit_hours": DEFAULT_LIMIT_HOURS[stage],
            "remind_owner_at_pct": 80,
            "enabled": True,
        }
        item.update(overrides.get(stage, {}))
        items.append(item)
    return {"site_id": str(SITE_ID), "items": items}


def headers(user: AppUser) -> dict[str, str]:
    return {"X-User-Id": str(user.id)}


def active_rows(session) -> list[SalesStageSla]:
    return [row for row in session.scalars(select(SalesStageSla)).all() if row.deleted_at is None]


def main() -> int:
    session = Session()
    manager = make_user(session, "site_manager", "赵会所负责人")
    supervisor = make_user(session, "supervisor", "王主管")
    consultant = make_user(session, "consultant", "钱顾问", supervisor.id)
    clock = FrozenClock(datetime(2026, 2, 10, 0, 0, 0, tzinfo=timezone.utc))

    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[clock_dependency] = lambda: clock
    try:
        with TestClient(app) as client:
            response = client.get(URL, params={"site_id": str(SITE_ID)}, headers=headers(consultant))
            body = response.json()
            emit(
                "get_as_consultant",
                request="GET /api/sales/stage-sla",
                role="consultant",
                status=response.status_code,
                stages=[item["stage"] for item in body["items"]],
                new_limit_hours=body["items"][0]["limit_hours"],
                sources=sorted({item["source"] for item in body["items"]}),
            )

            response = client.put(URL, json=payload(), headers=headers(consultant))
            emit(
                "put_as_consultant",
                request="PUT /api/sales/stage-sla",
                role="consultant",
                status=response.status_code,
                detail=response.json().get("detail"),
                rows_after=len(active_rows(session)),
            )

            response = client.put(URL, json=payload(), headers=headers(supervisor))
            emit(
                "put_as_supervisor",
                request="PUT /api/sales/stage-sla",
                role="supervisor",
                status=response.status_code,
                detail=response.json().get("detail"),
            )

            response = client.put(
                URL, json=payload({"new": {"limit_hours": 36, "remind_owner_at_pct": 70}}), headers=headers(manager)
            )
            body = response.json()
            emit(
                "put_as_site_manager",
                request="PUT /api/sales/stage-sla",
                role="site_manager",
                status=response.status_code,
                change_log_id=body.get("change_log_id"),
                new_limit_hours={item["stage"]: item["limit_hours"] for item in body["items"]}["new"],
                active_rows=len(active_rows(session)),
            )

            response = client.get(URL, params={"site_id": str(SITE_ID)}, headers=headers(consultant))
            body = response.json()
            emit(
                "get_after_put",
                request="GET /api/sales/stage-sla",
                role="consultant",
                status=response.status_code,
                new_limit_hours=body["items"][0]["limit_hours"],
                new_remind_pct=body["items"][0]["remind_owner_at_pct"],
                new_source=body["items"][0]["source"],
            )

            response = client.get(CHANGES_URL, params={"site_id": str(SITE_ID)}, headers=headers(manager))
            body = response.json()
            emit(
                "changes_after_put",
                request="GET /api/sales/stage-sla/changes",
                status=response.status_code,
                rows=len(body),
                before=body[0]["before"],
                after_new_limit=body[0]["after"][0]["limit_hours"],
            )

            response = client.put(URL, json=payload())
            emit(
                "put_without_identity",
                request="PUT /api/sales/stage-sla",
                role=None,
                status=response.status_code,
                detail=response.json().get("detail"),
            )
    finally:
        app.dependency_overrides.clear()
        session.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

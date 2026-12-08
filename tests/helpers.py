from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy.orm import Session

from app.constants import DEFAULT_LIMIT_HOURS, PIPELINE_STAGES
from sqlalchemy import select

from app.models import (
    AppUser,
    NotificationLog,
    SalesLead,
    SalesStageLog,
    SalesStageSla,
)

ORG_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")
OTHER_ORG_ID = uuid.UUID("00000000-0000-4000-8000-000000000002")
SITE_A = uuid.UUID("00000000-0000-4000-8000-0000000000a1")
SITE_B = uuid.UUID("00000000-0000-4000-8000-0000000000b2")


def make_user(
    db: Session,
    role: str,
    site_id: uuid.UUID,
    name: str,
    supervisor_id: uuid.UUID | None = None,
    org_id: uuid.UUID = ORG_ID,
    is_active: bool = True,
) -> AppUser:
    user = AppUser(
        id=uuid.uuid4(),
        org_id=org_id,
        site_id=site_id,
        name=name,
        role=role,
        supervisor_id=supervisor_id,
        is_active=is_active,
    )
    db.add(user)
    db.flush()
    return user


def make_lead(
    db: Session,
    site_id: uuid.UUID,
    owner_id: uuid.UUID | None = None,
    company_name: str = "示例企业",
    stage: str = "new",
    is_public_pool: bool = False,
    org_id: uuid.UUID = ORG_ID,
) -> SalesLead:
    lead = SalesLead(
        id=uuid.uuid4(),
        org_id=org_id,
        site_id=site_id,
        company_name=company_name,
        stage=stage,
        owner_id=owner_id,
        is_public_pool=is_public_pool,
        overdue=False,
        overdue_since=None,
    )
    db.add(lead)
    db.flush()
    return lead


def enter_stage(db: Session, lead: SalesLead, entered_at: datetime, stage: str | None = None, actor_id: uuid.UUID | None = None) -> SalesStageLog:
    log = SalesStageLog(
        id=uuid.uuid4(),
        org_id=lead.org_id,
        site_id=lead.site_id,
        lead_id=lead.id,
        stage=stage or lead.stage,
        entered_at=entered_at,
        created_at=entered_at,
        updated_at=entered_at,
        created_by=actor_id,
    )
    if stage is not None:
        lead.stage = stage
    db.add(log)
    db.flush()
    return log


def configure_sla(
    db: Session,
    site_id: uuid.UUID,
    overrides: dict | None = None,
    org_id: uuid.UUID = ORG_ID,
) -> list[SalesStageSla]:
    overrides = overrides or {}
    rows: list[SalesStageSla] = []
    for stage in PIPELINE_STAGES:
        config = {
            "limit_hours": DEFAULT_LIMIT_HOURS[stage],
            "remind_owner_at_pct": 80,
            "enabled": True,
        }
        config.update(overrides.get(stage, {}))
        row = SalesStageSla(
            id=uuid.uuid4(),
            org_id=org_id,
            site_id=site_id,
            stage=stage,
            **config,
        )
        db.add(row)
        rows.append(row)
    db.flush()
    return rows


def sla_payload(site_id: uuid.UUID, overrides: dict | None = None) -> dict:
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
    return {"site_id": str(site_id), "items": items}


def notifications(db: Session, level: str | None = None) -> list[NotificationLog]:
    rows = list(
        db.scalars(
            select(NotificationLog).order_by(NotificationLog.created_at, NotificationLog.level)
        ).all()
    )
    if level is not None:
        rows = [row for row in rows if row.level == level]
    return rows

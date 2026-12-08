from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import as_utc
from app.constants import DEFAULT_LIMIT_HOURS, DEFAULT_REMIND_OWNER_AT_PCT, PIPELINE_STAGES
from app.models import AppUser, ConfigChangeLog, SalesStageSla
from app.schemas import StageSlaGroupIn, StageSlaGroupOut, StageSlaItemOut


def active_rows(db: Session, site_id: UUID) -> list[SalesStageSla]:
    return list(
        db.scalars(
            select(SalesStageSla)
            .where(SalesStageSla.site_id == site_id, SalesStageSla.deleted_at.is_(None))
            .order_by(SalesStageSla.stage)
        ).all()
    )


def _snapshot(rows: list[SalesStageSla]) -> list[dict]:
    return [
        {
            "stage": row.stage,
            "limit_hours": row.limit_hours,
            "remind_owner_at_pct": row.remind_owner_at_pct,
            "enabled": row.enabled,
        }
        for row in sorted(rows, key=lambda item: PIPELINE_STAGES.index(item.stage))
    ]


def build_group(db: Session, site_id: UUID) -> StageSlaGroupOut:
    rows = {row.stage: row for row in active_rows(db, site_id)}
    items: list[StageSlaItemOut] = []
    for stage in PIPELINE_STAGES:
        row = rows.get(stage)
        if row is None:
            items.append(
                StageSlaItemOut(
                    stage=stage,
                    limit_hours=DEFAULT_LIMIT_HOURS[stage],
                    remind_owner_at_pct=DEFAULT_REMIND_OWNER_AT_PCT,
                    enabled=True,
                    source="default",
                    updated_at=None,
                )
            )
        else:
            items.append(
                StageSlaItemOut(
                    stage=stage,
                    limit_hours=row.limit_hours,
                    remind_owner_at_pct=row.remind_owner_at_pct,
                    enabled=row.enabled,
                    source="configured",
                    updated_at=row.updated_at,
                )
            )
    return StageSlaGroupOut(site_id=site_id, items=items)


def replace_group(
    db: Session,
    payload: StageSlaGroupIn,
    actor: AppUser,
    now: datetime,
) -> StageSlaGroupOut:
    """Replace the whole SLA group of one site and write an audit row."""
    moment = as_utc(now)
    existing = active_rows(db, payload.site_id)
    before = _snapshot(existing)
    for row in existing:
        row.deleted_at = moment
        row.updated_at = moment
    db.flush()
    for item in payload.items:
        db.add(
            SalesStageSla(
                org_id=actor.org_id,
                site_id=payload.site_id,
                stage=item.stage,
                limit_hours=item.limit_hours,
                remind_owner_at_pct=item.remind_owner_at_pct,
                enabled=item.enabled,
                created_by=actor.id,
                created_at=moment,
                updated_at=moment,
            )
        )
    db.flush()
    after = _snapshot(active_rows(db, payload.site_id))
    change = ConfigChangeLog(
        org_id=actor.org_id,
        site_id=payload.site_id,
        entity="sales_stage_sla",
        change_type="replace",
        before_json=before,
        after_json=after,
        created_by=actor.id,
        created_at=moment,
        updated_at=moment,
    )
    db.add(change)
    db.commit()
    group = build_group(db, payload.site_id)
    group.change_log_id = change.id
    return group


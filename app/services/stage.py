from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import as_utc
from app.models import SalesLead, SalesStageLog


def change_lead_stage(
    db: Session,
    lead: SalesLead,
    new_stage: str,
    now: datetime,
    actor_id: UUID | None = None,
    note: str | None = None,
) -> SalesStageLog:
    """Move a lead to a new stage.

    Writes the stage log entry that anchors the next SLA window and clears the
    overdue flag in the same transaction (AC3).
    """
    if new_stage == lead.stage:
        raise ValueError("lead is already in the requested stage")
    moment = as_utc(now)
    log = SalesStageLog(
        org_id=lead.org_id,
        site_id=lead.site_id,
        lead_id=lead.id,
        stage=new_stage,
        entered_at=moment,
        note=note,
        created_by=actor_id,
        created_at=moment,
        updated_at=moment,
    )
    lead.stage = new_stage
    lead.overdue = False
    lead.overdue_since = None
    lead.updated_at = moment
    db.add(log)
    db.flush()
    return log


def current_stage_log(db: Session, lead_id: UUID) -> SalesStageLog | None:
    return db.scalars(
        select(SalesStageLog)
        .where(SalesStageLog.lead_id == lead_id, SalesStageLog.deleted_at.is_(None))
        .order_by(SalesStageLog.entered_at.desc(), SalesStageLog.created_at.desc())
        .limit(1)
    ).first()


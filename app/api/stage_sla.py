from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import Clock
from app.constants import ROLE_ORG_ADMIN
from app.db import get_db
from app.deps import clock_dependency, require_reader, require_site_manager_for
from app.models import AppUser, ConfigChangeLog
from app.schemas import ConfigChangeOut, StageSlaGroupIn, StageSlaGroupOut
from app.services.stage_sla import active_rows, build_group, replace_group

router = APIRouter(prefix="/api/sales/stage-sla", tags=["sales-stage-sla"])


def _guard_site_org(db: Session, site_id: UUID, user: AppUser) -> None:
    """Reject a site that already belongs to another organization (IAM data scope)."""
    if user.role == ROLE_ORG_ADMIN:
        return
    rows = active_rows(db, site_id)
    if rows and rows[0].org_id != user.org_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="site is outside your organization scope",
        )


@router.get("", response_model=StageSlaGroupOut)
def get_stage_sla(
    site_id: UUID = Query(description="site id"),
    user: AppUser = Depends(require_reader),
    db: Session = Depends(get_db),
) -> StageSlaGroupOut:
    _guard_site_org(db, site_id, user)
    return build_group(db, site_id)


@router.put("", response_model=StageSlaGroupOut)
def put_stage_sla(
    payload: StageSlaGroupIn,
    user: AppUser = Depends(require_reader),
    db: Session = Depends(get_db),
    clock: Clock = Depends(clock_dependency),
) -> StageSlaGroupOut:
    require_site_manager_for(user, payload.site_id)
    _guard_site_org(db, payload.site_id, user)
    return replace_group(db, payload, user, clock.now())


@router.get("/changes", response_model=list[ConfigChangeOut])
def list_changes(
    site_id: UUID = Query(description="site id"),
    limit: int = Query(default=20, ge=1, le=100),
    user: AppUser = Depends(require_reader),
    db: Session = Depends(get_db),
) -> list[ConfigChangeOut]:
    _guard_site_org(db, site_id, user)
    rows = db.scalars(
        select(ConfigChangeLog)
        .where(ConfigChangeLog.site_id == site_id, ConfigChangeLog.deleted_at.is_(None))
        .order_by(ConfigChangeLog.created_at.desc(), ConfigChangeLog.id.desc())
        .limit(limit)
    ).all()
    return [
        ConfigChangeOut(
            id=row.id,
            site_id=row.site_id,
            entity=row.entity,
            change_type=row.change_type,
            before=row.before_json,
            after=row.after_json,
            created_by=row.created_by,
            created_at=row.created_at,
        )
        for row in rows
    ]


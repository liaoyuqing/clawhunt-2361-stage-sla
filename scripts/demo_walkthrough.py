"""End-to-end walkthrough against a real database.

Run it after the migrations have been applied; it prints every scan report and
the notifications the stub recorded, so the acceptance criteria can be read from
real output rather than from test names.
"""
from __future__ import annotations

import json
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import delete, func, select  # noqa: E402

from app.clock import FrozenClock  # noqa: E402
from app.constants import DEFAULT_LIMIT_HOURS, PIPELINE_STAGES  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import (  # noqa: E402
    AppUser,
    Base,
    ConfigChangeLog,
    NotificationLog,
    SalesLead,
    SalesStageLog,
    SalesStageReminder,
    SalesStageSla,
)
from app.notifications import DatabaseNotifier  # noqa: E402
from app.schemas import StageSlaGroupIn, StageSlaItemIn  # noqa: E402
from app.services.scan import scan_stage_overdue  # noqa: E402
from app.services.stage import change_lead_stage  # noqa: E402
from app.services.stage_sla import replace_group  # noqa: E402

ORG_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")
SITE_ID = uuid.UUID("00000000-0000-4000-8000-0000000000a1")
MANAGER_ID = uuid.UUID("00000000-0000-4000-8000-000000000101")
SUPERVISOR_ID = uuid.UUID("00000000-0000-4000-8000-000000000102")
OWNER_ID = uuid.UUID("00000000-0000-4000-8000-000000000103")
LEAD_ID = uuid.UUID("00000000-0000-4000-8000-000000000201")


def emit(step: str, **payload) -> None:
    print(json.dumps({"step": step, **payload}, ensure_ascii=False, default=str))


def reset(db) -> None:
    for table in reversed(Base.metadata.sorted_tables):
        db.execute(delete(table))
    db.commit()


def seed(db, now: datetime) -> None:
    db.add_all(
        [
            AppUser(
                id=MANAGER_ID,
                org_id=ORG_ID,
                site_id=SITE_ID,
                name="赵会所负责人",
                role="site_manager",
                is_active=True,
                created_at=now,
                updated_at=now,
            ),
            AppUser(
                id=SUPERVISOR_ID,
                org_id=ORG_ID,
                site_id=SITE_ID,
                name="王主管",
                role="supervisor",
                is_active=True,
                created_at=now,
                updated_at=now,
            ),
            AppUser(
                id=OWNER_ID,
                org_id=ORG_ID,
                site_id=SITE_ID,
                name="李顾问",
                role="consultant",
                supervisor_id=SUPERVISOR_ID,
                is_active=True,
                created_at=now,
                updated_at=now,
            ),
            SalesLead(
                id=LEAD_ID,
                org_id=ORG_ID,
                site_id=SITE_ID,
                company_name="星河示例科技",
                stage="new",
                owner_id=OWNER_ID,
                is_public_pool=False,
                overdue=False,
                created_at=now,
                updated_at=now,
            ),
            SalesStageLog(
                id=uuid.uuid4(),
                org_id=ORG_ID,
                site_id=SITE_ID,
                lead_id=LEAD_ID,
                stage="new",
                entered_at=now,
                created_at=now,
                updated_at=now,
            ),
        ]
    )
    db.commit()


def configure(db, actor: AppUser, now: datetime) -> None:
    group = StageSlaGroupIn(
        site_id=SITE_ID,
        items=[
            StageSlaItemIn(
                stage=stage,
                limit_hours=DEFAULT_LIMIT_HOURS[stage],
                remind_owner_at_pct=80,
                enabled=True,
            )
            for stage in PIPELINE_STAGES
        ],
    )
    result = replace_group(db, group, actor, now)
    emit("configure", change_log_id=str(result.change_log_id), items=len(result.items))


def main() -> int:
    clock = FrozenClock(datetime(2026, 2, 10, 0, 0, 0, tzinfo=timezone.utc))
    started = clock.now()
    with SessionLocal() as db:
        reset(db)
        seed(db, started)
        actor = db.get(AppUser, MANAGER_ID)
        configure(db, actor, started)

        def sweep(label: str) -> None:
            report = scan_stage_overdue(db, clock, DatabaseNotifier())
            lead = db.get(SalesLead, LEAD_ID)
            sent = db.scalar(select(func.count()).select_from(NotificationLog))
            emit(
                label,
                clock=clock.now().isoformat(),
                report=report.as_dict(),
                overdue_flag=lead.overdue,
                notifications_total=sent,
                reminders=db.scalar(select(func.count()).select_from(SalesStageReminder)),
            )

        sweep("scan_at_entry")

        clock.set(started + timedelta(hours=19, minutes=12))
        sweep("ac1_scan_at_80pct")
        sweep("ac2_scan_again_at_80pct")

        clock.set(started + timedelta(hours=24))
        sweep("ac1_scan_at_100pct")
        sweep("ac2_scan_again_at_100pct")

        clock.set(started + timedelta(hours=48))
        sweep("ac2_scan_at_200pct")

        change_lead_stage(db, db.get(SalesLead, LEAD_ID), "contacted", clock.now(), actor_id=OWNER_ID)
        db.commit()
        lead = db.get(SalesLead, LEAD_ID)
        emit("ac3_stage_changed", stage=lead.stage, overdue_flag=lead.overdue, overdue_since=lead.overdue_since)
        sweep("ac3_scan_after_stage_change")

        for row in db.scalars(select(NotificationLog).order_by(NotificationLog.created_at, NotificationLog.level)):
            emit(
                "notification",
                level=row.level,
                recipient_id=str(row.recipient_id) if row.recipient_id else None,
                recipient_name=row.recipient_name,
                title=row.title,
                body=row.body,
            )

        config_rows = db.scalar(select(func.count()).select_from(SalesStageSla))
        change_rows = db.scalar(select(func.count()).select_from(ConfigChangeLog))
        emit("summary", sla_rows=config_rows, change_rows=change_rows)
        lead = db.get(SalesLead, LEAD_ID)
        assert lead.overdue is False
        assert db.scalar(select(func.count()).select_from(NotificationLog)) == 3
        return 0


if __name__ == "__main__":
    raise SystemExit(main())


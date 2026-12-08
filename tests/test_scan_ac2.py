from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.models import SalesStageReminder
from app.services.scan import (
    LEVEL_ESCALATION,
    LEVEL_OVERDUE,
    LEVEL_WARN,
    scan_stage_overdue,
)
from tests.helpers import (
    SITE_A,
    configure_sla,
    enter_stage,
    make_lead,
    make_user,
    notifications,
)


def _setup(db):
    supervisor = make_user(db, "supervisor", SITE_A, "王主管")
    owner = make_user(db, "consultant", SITE_A, "李顾问", supervisor_id=supervisor.id)
    lead = make_lead(db, SITE_A, owner.id, company_name="星河示例")
    configure_sla(db, SITE_A)
    db.commit()
    return supervisor, owner, lead


def test_ac2_repeated_scans_send_each_level_once(db, clock):
    _supervisor, _owner, lead = _setup(db)
    enter_stage(db, lead, clock.now() - timedelta(hours=20))
    db.commit()

    first = scan_stage_overdue(db, clock)
    second = scan_stage_overdue(db, clock)
    assert first.warned == 1
    assert second.warned == 0
    assert second.duplicates_suppressed == 1
    assert len(notifications(db, LEVEL_WARN)) == 1

    clock.advance(hours=4)
    third = scan_stage_overdue(db, clock)
    fourth = scan_stage_overdue(db, clock)
    assert third.overdue_notified == 1
    assert fourth.overdue_notified == 0
    assert len(notifications(db, LEVEL_OVERDUE)) == 1

    clock.advance(hours=24)
    fifth = scan_stage_overdue(db, clock)
    sixth = scan_stage_overdue(db, clock)
    assert fifth.escalated == 1
    assert sixth.escalated == 0
    assert len(notifications(db, LEVEL_ESCALATION)) == 1

    assert len(notifications(db)) == 3
    reminders = db.scalars(select(SalesStageReminder).order_by(SalesStageReminder.level)).all()
    assert sorted(row.level for row in reminders) == sorted([LEVEL_WARN, LEVEL_OVERDUE, LEVEL_ESCALATION])
    db.refresh(lead)
    assert lead.overdue is True


def test_ac2_escalation_also_emits_the_missed_overdue_notice(db, clock):
    supervisor, owner, lead = _setup(db)
    enter_stage(db, lead, clock.now() - timedelta(hours=50))
    db.commit()

    report = scan_stage_overdue(db, clock)
    assert report.overdue_marked == 1
    assert report.overdue_notified == 1
    assert report.escalated == 1
    levels = sorted(row.level for row in notifications(db))
    assert levels == sorted([LEVEL_OVERDUE, LEVEL_ESCALATION])
    assert all(row.recipient_id == supervisor.id for row in notifications(db))
    assert all(row.stage_log_id is not None for row in notifications(db))

    again = scan_stage_overdue(db, clock)
    assert again.overdue_notified == 0
    assert again.escalated == 0
    assert len(notifications(db)) == 2


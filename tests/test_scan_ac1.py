from __future__ import annotations

from datetime import timedelta

from app.services.scan import LEVEL_OVERDUE, LEVEL_WARN, scan_stage_overdue
from tests.helpers import (
    SITE_A,
    configure_sla,
    enter_stage,
    make_lead,
    make_user,
    notifications,
)


def _setup(db, sla=None):
    supervisor = make_user(db, "supervisor", SITE_A, "王主管")
    owner = make_user(db, "consultant", SITE_A, "李顾问", supervisor_id=supervisor.id)
    lead = make_lead(db, SITE_A, owner.id, company_name="星河示例")
    configure_sla(db, SITE_A, sla)
    db.commit()
    return supervisor, owner, lead


def test_ac1_80_percent_reminds_owner_only(db, clock):
    supervisor, owner, lead = _setup(db)
    entered = clock.now() - timedelta(hours=19, minutes=12)
    enter_stage(db, lead, entered)
    db.commit()

    report = scan_stage_overdue(db, clock)
    assert report.scanned == 1
    assert report.warned == 1
    assert report.overdue_marked == 0
    assert report.overdue_notified == 0
    assert lead.overdue is False

    rows = notifications(db)
    assert len(rows) == 1
    assert rows[0].level == LEVEL_WARN
    assert rows[0].recipient_id == owner.id
    assert rows[0].recipient_id != supervisor.id
    body = rows[0].body
    assert "星河示例" in body
    assert "new" in body
    assert "19.2 小时" in body
    assert "24 小时" in body
    assert "李顾问" in body


def test_ac1_100_percent_marks_overdue_and_notifies_supervisor(db, clock):
    supervisor, owner, lead = _setup(db)
    entered = clock.now() - timedelta(hours=24)
    enter_stage(db, lead, entered)
    db.commit()

    report = scan_stage_overdue(db, clock)
    assert report.warned == 0
    assert report.overdue_marked == 1
    assert report.overdue_notified == 1
    db.refresh(lead)
    assert lead.overdue is True
    assert lead.overdue_since is not None

    rows = notifications(db)
    assert len(rows) == 1
    assert rows[0].level == LEVEL_OVERDUE
    assert rows[0].recipient_id == supervisor.id
    assert "星河示例" in rows[0].body
    assert "24.0 小时" in rows[0].body
    assert "李顾问" in rows[0].body


def test_ac1_no_reminder_below_the_configured_threshold(db, clock):
    _supervisor, _owner, lead = _setup(db)
    enter_stage(db, lead, clock.now() - timedelta(hours=19))
    db.commit()
    report = scan_stage_overdue(db, clock)
    assert report.warned == 0
    assert report.overdue_marked == 0
    assert notifications(db) == []


def test_ac1_threshold_is_configurable_per_stage(db, clock):
    supervisor, owner, lead = _setup(db, {"new": {"limit_hours": 10, "remind_owner_at_pct": 50}})
    enter_stage(db, lead, clock.now() - timedelta(hours=5))
    db.commit()
    report = scan_stage_overdue(db, clock)
    assert report.warned == 1
    rows = notifications(db)
    assert len(rows) == 1
    assert rows[0].body.count("10 小时") == 1

    clock.advance(hours=5)
    second = scan_stage_overdue(db, clock)
    assert second.overdue_notified == 1
    assert notifications(db, LEVEL_OVERDUE)[0].recipient_id == supervisor.id


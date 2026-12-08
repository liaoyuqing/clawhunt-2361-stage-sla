from __future__ import annotations

from datetime import timedelta

from app.services.scan import LEVEL_OVERDUE, LEVEL_WARN, scan_stage_overdue
from app.services.stage import change_lead_stage
from tests.helpers import (
    SITE_A,
    configure_sla,
    enter_stage,
    make_lead,
    make_user,
    notifications,
)


def _overdue_lead(db, clock):
    supervisor = make_user(db, "supervisor", SITE_A, "王主管")
    owner = make_user(db, "consultant", SITE_A, "李顾问", supervisor_id=supervisor.id)
    lead = make_lead(db, SITE_A, owner.id, company_name="星河示例")
    configure_sla(db, SITE_A)
    enter_stage(db, lead, clock.now() - timedelta(hours=26))
    db.commit()
    scan_stage_overdue(db, clock)
    db.refresh(lead)
    assert lead.overdue is True
    return owner, lead


def test_ac3_stage_change_clears_overdue_flag(db, clock):
    owner, lead = _overdue_lead(db, clock)
    clock.advance(minutes=30)

    log = change_lead_stage(db, lead, "contacted", clock.now(), actor_id=owner.id)
    db.commit()
    db.refresh(lead)
    assert log.stage == "contacted"
    assert lead.stage == "contacted"
    assert lead.overdue is False
    assert lead.overdue_since is None

    report = scan_stage_overdue(db, clock)
    assert report.overdue_marked == 0
    assert report.overdue_notified == 0
    db.refresh(lead)
    assert lead.overdue is False
    assert len(notifications(db, LEVEL_OVERDUE)) == 1


def test_ac3_stage_change_to_lost_clears_overdue_and_leaves_the_scan(db, clock):
    owner, lead = _overdue_lead(db, clock)
    clock.advance(minutes=30)
    change_lead_stage(db, lead, "lost", clock.now(), actor_id=owner.id)
    db.commit()
    db.refresh(lead)
    assert lead.overdue is False
    report = scan_stage_overdue(db, clock)
    assert report.scanned == 0
    assert report.overdue_marked == 0


def test_ac3_new_stage_entry_gets_its_own_reminder_levels(db, clock):
    owner, lead = _overdue_lead(db, clock)
    clock.advance(minutes=30)
    change_lead_stage(db, lead, "contacted", clock.now(), actor_id=owner.id)
    db.commit()

    clock.advance(hours=168 * 0.8)
    warn = scan_stage_overdue(db, clock)
    assert warn.warned == 1
    assert len(notifications(db, LEVEL_WARN)) == 1

    clock.advance(hours=168 * 0.2)
    due = scan_stage_overdue(db, clock)
    assert due.overdue_notified == 1
    assert len(notifications(db, LEVEL_OVERDUE)) == 2


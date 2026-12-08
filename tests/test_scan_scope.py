from __future__ import annotations

from datetime import timedelta

from app.services.scan import LEVEL_OVERDUE, LEVEL_WARN, scan_stage_overdue
from tests.helpers import (
    ORG_ID,
    SITE_A,
    SITE_B,
    configure_sla,
    enter_stage,
    make_lead,
    make_user,
    notifications,
)


def test_terminal_public_and_disabled_rows_are_not_reminded(db, clock):
    manager = make_user(db, "site_manager", SITE_A, "赵会所负责人")
    owner = make_user(db, "consultant", SITE_A, "李顾问", supervisor_id=manager.id)
    configure_sla(db, SITE_A, {"contacted": {"enabled": False}})
    late = clock.now() - timedelta(hours=200)
    lost_lead = make_lead(db, SITE_A, owner.id, company_name="甲公司", stage="lost")
    enter_stage(db, lost_lead, late)
    signed_lead = make_lead(db, SITE_A, owner.id, company_name="乙公司", stage="signed")
    enter_stage(db, signed_lead, late)
    pool_lead = make_lead(db, SITE_A, owner.id, company_name="丙公司", is_public_pool=True)
    enter_stage(db, pool_lead, late)
    disabled_lead = make_lead(db, SITE_A, owner.id, company_name="丁公司", stage="contacted")
    enter_stage(db, disabled_lead, late)
    normal_lead = make_lead(db, SITE_A, owner.id, company_name="戊公司")
    enter_stage(db, normal_lead, clock.now() - timedelta(hours=2))
    db.commit()

    report = scan_stage_overdue(db, clock)
    assert report.scanned == 2
    assert report.skipped_disabled == 1
    assert report.warned == 0
    assert report.overdue_marked == 0
    assert notifications(db) == []
    db.refresh(pool_lead)
    assert pool_lead.overdue is False


def test_site_without_configuration_is_skipped(db, clock):
    owner = make_user(db, "consultant", SITE_B, "周顾问")
    lead = make_lead(db, SITE_B, owner.id, company_name="己公司")
    enter_stage(db, lead, clock.now() - timedelta(days=10))
    configure_sla(db, SITE_A)
    db.commit()
    report = scan_stage_overdue(db, clock)
    assert report.scanned == 0
    assert notifications(db) == []


def test_latest_log_of_the_current_stage_drives_the_window(db, clock):
    supervisor = make_user(db, "supervisor", SITE_A, "王主管")
    owner = make_user(db, "consultant", SITE_A, "李顾问", supervisor_id=supervisor.id)
    lead = make_lead(db, SITE_A, owner.id, company_name="星河示例")
    configure_sla(db, SITE_A)
    enter_stage(db, lead, clock.now() - timedelta(hours=30))
    enter_stage(db, lead, clock.now() - timedelta(hours=1), stage="contacted")
    db.commit()
    report = scan_stage_overdue(db, clock)
    assert report.scanned == 1
    assert report.overdue_marked == 0
    assert report.warned == 0


def test_overdue_falls_back_to_site_manager_without_supervisor(db, clock):
    manager = make_user(db, "site_manager", SITE_A, "赵会所负责人")
    owner = make_user(db, "consultant", SITE_A, "李顾问")
    lead = make_lead(db, SITE_A, owner.id, company_name="星河示例")
    configure_sla(db, SITE_A)
    enter_stage(db, lead, clock.now() - timedelta(hours=25))
    db.commit()
    scan_stage_overdue(db, clock)
    rows = notifications(db, LEVEL_OVERDUE)
    assert len(rows) == 1
    assert rows[0].recipient_id == manager.id


def test_overdue_falls_back_to_org_admin_then_unrouted(db, clock):
    owner = make_user(db, "consultant", SITE_A, "李顾问")
    lead = make_lead(db, SITE_A, owner.id, company_name="星河示例")
    configure_sla(db, SITE_A)
    enter_stage(db, lead, clock.now() - timedelta(hours=25))
    db.commit()
    report = scan_stage_overdue(db, clock)
    assert report.unrouted == 1
    rows = notifications(db, LEVEL_OVERDUE)
    assert len(rows) == 1
    assert rows[0].recipient_id is None
    assert rows[0].payload["routing"] == "unrouted"

    again = scan_stage_overdue(db, clock)
    assert again.unrouted == 0
    assert len(notifications(db, LEVEL_OVERDUE)) == 1

    admin = make_user(db, "org_admin", SITE_A, "周集团管理员", org_id=ORG_ID)
    other = make_lead(db, SITE_A, owner.id, company_name="星河二示例")
    enter_stage(db, other, clock.now() - timedelta(hours=25))
    db.commit()
    scan_stage_overdue(db, clock)
    sent = [row for row in notifications(db, LEVEL_OVERDUE) if row.lead_id == other.id]
    assert len(sent) == 1
    assert sent[0].recipient_id == admin.id


def test_warning_without_owner_goes_to_site_manager(db, clock):
    manager = make_user(db, "site_manager", SITE_A, "赵会所负责人")
    lead = make_lead(db, SITE_A, owner_id=None, company_name="星河示例")
    configure_sla(db, SITE_A)
    enter_stage(db, lead, clock.now() - timedelta(hours=20))
    db.commit()
    scan_stage_overdue(db, clock)
    rows = notifications(db, LEVEL_WARN)
    assert len(rows) == 1
    assert rows[0].recipient_id == manager.id
    assert "未分配" in rows[0].body


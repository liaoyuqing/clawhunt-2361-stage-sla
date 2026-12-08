from __future__ import annotations

import os
import threading
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import NotificationLog, SalesStageReminder
from app.services.scan import LEVEL_WARN, scan_stage_overdue
from tests.conftest import TestingSession
from tests.helpers import SITE_A, configure_sla, enter_stage, make_lead, make_user

pytestmark = pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"),
    reason="true concurrent sessions need PostgreSQL; SQLite shares one connection",
)


def _setup(db):
    supervisor = make_user(db, "supervisor", SITE_A, "王主管")
    owner = make_user(db, "consultant", SITE_A, "李顾问", supervisor_id=supervisor.id)
    lead = make_lead(db, SITE_A, owner.id, company_name="星河示例")
    configure_sla(db, SITE_A)
    db.commit()
    return owner, lead


def test_two_concurrent_scans_send_exactly_one_warn(db, clock):
    """Two overlapping sweeps race for the same (stage log, warn) reminder."""
    owner, lead = _setup(db)
    stage_log = enter_stage(db, lead, clock.now() - timedelta(hours=20))
    db.commit()

    barrier = threading.Barrier(2)
    reports: list = []
    errors: list[BaseException] = []
    lock = threading.Lock()

    def worker() -> None:
        session = TestingSession()
        try:
            barrier.wait(timeout=10)
            report = scan_stage_overdue(session, clock)
            with lock:
                reports.append(report)
        except BaseException as exc:  # pragma: no cover - surfaced by the assertions
            with lock:
                errors.append(exc)
        finally:
            session.close()

    threads = [threading.Thread(target=worker, name=f"scan-{i}") for i in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert not errors
    assert len(reports) == 2

    reminders = db.scalars(
        select(SalesStageReminder).where(
            SalesStageReminder.stage_log_id == stage_log.id,
            SalesStageReminder.level == LEVEL_WARN,
        )
    ).all()
    assert len(reminders) == 1
    assert reminders[0].recipient_id == owner.id

    notes = db.scalars(
        select(NotificationLog).where(
            NotificationLog.stage_log_id == stage_log.id,
            NotificationLog.level == LEVEL_WARN,
        )
    ).all()
    assert len(notes) == 1
    assert notes[0].recipient_id == owner.id

    assert sum(report.warned for report in reports) == 1
    assert sum(report.duplicates_suppressed for report in reports) == 1

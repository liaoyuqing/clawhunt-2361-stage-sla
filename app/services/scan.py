from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.clock import Clock, as_utc
from app.constants import STAGE_LABELS, TERMINAL_STAGES
from app.models import AppUser, SalesLead, SalesStageLog, SalesStageReminder, SalesStageSla
from app.notifications import DatabaseNotifier, NotificationMessage, Notifier

logger = logging.getLogger(__name__)

LEVEL_WARN = "sla_warn"
LEVEL_OVERDUE = "sla_overdue"
LEVEL_ESCALATION = "sla_escalation"

LEVEL_TITLES = {
    LEVEL_WARN: "线索阶段即将超时",
    LEVEL_OVERDUE: "线索阶段已超时",
    LEVEL_ESCALATION: "线索阶段严重超时（升级提醒）",
}


@dataclass
class ScanReport:
    scanned: int = 0
    warned: int = 0
    overdue_marked: int = 0
    overdue_notified: int = 0
    escalated: int = 0
    skipped_disabled: int = 0
    unrouted: int = 0
    duplicates_suppressed: int = 0

    def as_dict(self) -> dict[str, int]:
        return asdict(self)


def _latest_log_for_current_stage():
    """Newest stage log per lead, restricted to the lead's current stage.

    A lead may hold older logs of previous stages; those must never drive the
    current SLA window.
    """
    log = aliased(SalesStageLog, name="log_entry")
    lead_ref = aliased(SalesLead, name="lead_ref")
    row_number = func.row_number().over(
        partition_by=log.lead_id,
        order_by=(log.entered_at.desc(), log.created_at.desc()),
    ).label("rn")
    return (
        select(
            log.id.label("log_id"),
            log.lead_id.label("lead_id"),
            log.entered_at.label("entered_at"),
            row_number,
        )
        .join(lead_ref, lead_ref.id == log.lead_id)
        .where(log.deleted_at.is_(None), log.stage == lead_ref.stage)
        .subquery("latest_stage_log")
    )


def _scan_statement():
    latest = _latest_log_for_current_stage()
    return (
        select(SalesLead, SalesStageSla, latest.c.log_id, latest.c.entered_at)
        .join(latest, latest.c.lead_id == SalesLead.id)
        .join(
            SalesStageSla,
            and_(
                SalesStageSla.site_id == SalesLead.site_id,
                SalesStageSla.stage == SalesLead.stage,
                SalesStageSla.deleted_at.is_(None),
            ),
        )
        .where(
            latest.c.rn == 1,
            SalesLead.deleted_at.is_(None),
            SalesLead.is_public_pool.is_(False),
            SalesLead.stage.notin_(TERMINAL_STAGES),
        )
        .order_by(SalesLead.created_at, SalesLead.id)
    )


def _level_for(elapsed_seconds: int, limit_seconds: int, remind_pct: int) -> str | None:
    if elapsed_seconds >= 2 * limit_seconds:
        return LEVEL_ESCALATION
    if elapsed_seconds >= limit_seconds:
        return LEVEL_OVERDUE
    if elapsed_seconds * 100 >= limit_seconds * remind_pct:
        return LEVEL_WARN
    return None


def _site_manager(db: Session, site_id: UUID) -> AppUser | None:
    return db.scalars(
        select(AppUser)
        .where(
            AppUser.role == "site_manager",
            AppUser.site_id == site_id,
            AppUser.is_active.is_(True),
            AppUser.deleted_at.is_(None),
        )
        .order_by(AppUser.created_at, AppUser.id)
        .limit(1)
    ).first()


def _org_admin(db: Session, org_id: UUID) -> AppUser | None:
    return db.scalars(
        select(AppUser)
        .where(
            AppUser.role == "org_admin",
            AppUser.org_id == org_id,
            AppUser.is_active.is_(True),
            AppUser.deleted_at.is_(None),
        )
        .order_by(AppUser.created_at, AppUser.id)
        .limit(1)
    ).first()


def resolve_recipient(
    db: Session, lead: SalesLead, level: str, owner: AppUser | None
) -> tuple[AppUser | None, str]:
    """Warn goes to the owner; due and escalation go to the supervisor first."""
    owner_active = owner is not None and owner.is_active and owner.deleted_at is None
    if level == LEVEL_WARN:
        if owner_active:
            return owner, "owner"
        manager = _site_manager(db, lead.site_id)
        if manager is not None:
            return manager, "site_manager_fallback"
        return None, "unrouted"
    if owner_active and owner.supervisor_id is not None:
        supervisor = db.get(AppUser, owner.supervisor_id)
        if supervisor is not None and supervisor.is_active and supervisor.deleted_at is None:
            return supervisor, "supervisor"
    manager = _site_manager(db, lead.site_id)
    if manager is not None:
        return manager, "site_manager_fallback"
    admin = _org_admin(db, lead.org_id)
    if admin is not None:
        return admin, "org_admin_fallback"
    return None, "unrouted"


def format_hours(seconds: int) -> str:
    return f"{seconds / 3600:.1f} 小时"


def build_message(
    lead: SalesLead,
    sla: SalesStageSla,
    elapsed_seconds: int,
    level: str,
    owner_name: str | None,
) -> tuple[str, str]:
    label = STAGE_LABELS.get(lead.stage, lead.stage)
    limit_seconds = int(sla.limit_hours) * 3600
    used_pct = elapsed_seconds * 100.0 / limit_seconds
    owner_text = owner_name or "未分配"
    title = LEVEL_TITLES[level]
    body = (
        f"企业「{lead.company_name}」在阶段「{lead.stage}（{label}）」已停留 {format_hours(elapsed_seconds)}，"
        f"阶段时限 {sla.limit_hours} 小时（已用 {used_pct:.1f}%），负责人：{owner_text}。"
    )
    return title, body


def _claim(
    db: Session,
    lead: SalesLead,
    stage_log_id: UUID,
    level: str,
    now: datetime,
    recipient: AppUser | None,
) -> bool:
    """Claim the (stage log, level) pair; False means this level was already sent."""
    reminder = SalesStageReminder(
        org_id=lead.org_id,
        site_id=lead.site_id,
        lead_id=lead.id,
        stage_log_id=stage_log_id,
        level=level,
        notified_at=now,
        recipient_id=recipient.id if recipient is not None else None,
        created_at=now,
        updated_at=now,
    )
    try:
        with db.begin_nested():
            db.add(reminder)
    except IntegrityError:
        return False
    return True


def _emit(
    db: Session,
    lead: SalesLead,
    sla: SalesStageSla,
    stage_log_id: UUID,
    level: str,
    now: datetime,
    elapsed_seconds: int,
    owner: AppUser | None,
    sender: Notifier,
) -> tuple[bool, bool]:
    """Claim, build and send one level. Returns (sent, unrouted)."""
    recipient, routing = resolve_recipient(db, lead, level, owner)
    if not _claim(db, lead, stage_log_id, level, now, recipient):
        return False, False
    title, body = build_message(lead, sla, elapsed_seconds, level, owner.name if owner else None)
    limit_seconds = int(sla.limit_hours) * 3600
    message = NotificationMessage(
        org_id=lead.org_id,
        site_id=lead.site_id,
        lead_id=lead.id,
        stage_log_id=stage_log_id,
        level=level,
        title=title,
        body=body,
        sent_at=now,
        recipient_id=recipient.id if recipient is not None else None,
        recipient_name=recipient.name if recipient is not None else None,
        context={
            "lead_id": str(lead.id),
            "enterprise": lead.company_name,
            "stage": lead.stage,
            "stage_label": STAGE_LABELS.get(lead.stage, lead.stage),
            "level": level,
            "elapsed_seconds": elapsed_seconds,
            "elapsed_hours": round(elapsed_seconds / 3600, 3),
            "limit_hours": sla.limit_hours,
            "used_pct": round(elapsed_seconds * 100.0 / limit_seconds, 3),
            "owner_name": owner.name if owner is not None else None,
            "routing": routing,
        },
    )
    sender.send(db, message)
    logger.info("stage SLA %s lead=%s routing=%s", level, lead.id, routing)
    return True, recipient is None


def scan_stage_overdue(db: Session, clock: Clock, notifier: Notifier | None = None) -> ScanReport:
    """Run one sweep; safe to call every 30 minutes (dedupe is per stage log and level)."""
    sender: Notifier = notifier or DatabaseNotifier()
    now = as_utc(clock.now())
    report = ScanReport()
    rows = db.execute(_scan_statement()).all()
    for lead, sla, stage_log_id, entered_at in rows:
        report.scanned += 1
        if not sla.enabled:
            report.skipped_disabled += 1
            continue
        elapsed_seconds = max(0, int((now - as_utc(entered_at)).total_seconds()))
        limit_seconds = int(sla.limit_hours) * 3600
        owner = db.get(AppUser, lead.owner_id) if lead.owner_id is not None else None
        if elapsed_seconds >= limit_seconds and not lead.overdue:
            lead.overdue = True
            lead.overdue_since = now
            lead.updated_at = now
            report.overdue_marked += 1
        level = _level_for(elapsed_seconds, limit_seconds, int(sla.remind_owner_at_pct))
        if level is None:
            db.commit()
            continue
        if level == LEVEL_ESCALATION:
            sent, unrouted = _emit(
                db, lead, sla, stage_log_id, LEVEL_OVERDUE, now, elapsed_seconds, owner, sender
            )
            if sent:
                report.overdue_notified += 1
                if unrouted:
                    report.unrouted += 1
        sent, unrouted = _emit(
            db, lead, sla, stage_log_id, level, now, elapsed_seconds, owner, sender
        )
        if not sent:
            report.duplicates_suppressed += 1
        else:
            if unrouted:
                report.unrouted += 1
            if level == LEVEL_WARN:
                report.warned += 1
            elif level == LEVEL_OVERDUE:
                report.overdue_notified += 1
            else:
                report.escalated += 1
        db.commit()
    return report

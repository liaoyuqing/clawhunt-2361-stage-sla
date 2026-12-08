from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.clock import utcnow


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    """Columns every business table carries, as required by the platform convention."""

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class SalesStageSla(TimestampMixin, Base):
    """Per-site, per-stage time limit configuration."""

    __tablename__ = "sales_stage_sla"
    __table_args__ = (
        Index(
            "uq_sales_stage_sla_site_stage_active",
            "site_id",
            "stage",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
            sqlite_where=text("deleted_at IS NULL"),
        ),
    )

    stage: Mapped[str] = mapped_column(String(32), nullable=False)
    limit_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    remind_owner_at_pct: Mapped[int] = mapped_column(Integer, nullable=False, default=80)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class SalesLead(TimestampMixin, Base):
    """Minimal lead projection owned by the sales workbench order."""

    __tablename__ = "sales_lead"

    company_name: Mapped[str] = mapped_column(String(200), nullable=False)
    stage: Mapped[str] = mapped_column(String(32), nullable=False, default="new")
    owner_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    is_public_pool: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    overdue: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    overdue_since: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class SalesStageLog(TimestampMixin, Base):
    """One row per stage entry. The newest row for the lead's current stage is the SLA anchor."""

    __tablename__ = "sales_stage_log"
    __table_args__ = (
        Index("ix_sales_stage_log_lead_entered", "lead_id", "entered_at"),
    )

    lead_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    stage: Mapped[str] = mapped_column(String(32), nullable=False)
    entered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class SalesStageReminder(TimestampMixin, Base):
    """Idempotency ledger: at most one row per (stage log, level)."""

    __tablename__ = "sales_stage_reminder"
    __table_args__ = (
        Index(
            "uq_sales_stage_reminder_log_level",
            "stage_log_id",
            "level",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
            sqlite_where=text("deleted_at IS NULL"),
        ),
    )

    lead_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    stage_log_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    level: Mapped[str] = mapped_column(String(16), nullable=False)
    notified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recipient_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)


class AppUser(TimestampMixin, Base):
    """IAM stub projection. Real identity comes from S2-IAM (see README integration points)."""

    __tablename__ = "app_user"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    supervisor_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class ConfigChangeLog(TimestampMixin, Base):
    """Audit trail written on every group replacement of the SLA table."""

    __tablename__ = "config_change_log"

    entity: Mapped[str] = mapped_column(String(64), nullable=False)
    change_type: Mapped[str] = mapped_column(String(32), nullable=False)
    before_json: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    after_json: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)


class NotificationLog(TimestampMixin, Base):
    """What the notification stub actually sent; the real platform call is stubbed."""

    __tablename__ = "notification_log"

    lead_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    stage_log_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    level: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    recipient_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    recipient_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    channel: Mapped[str] = mapped_column(String(32), nullable=False, default="stub")
    payload: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)


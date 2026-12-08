"""sales stage SLA, stage logs, reminders and notification stub"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def _business_columns() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "app_user",
        *_business_columns(),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("supervisor_id", sa.Uuid(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_app_user"),
    )
    op.create_table(
        "sales_lead",
        *_business_columns(),
        sa.Column("company_name", sa.String(length=200), nullable=False),
        sa.Column("stage", sa.String(length=32), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.Column("is_public_pool", sa.Boolean(), nullable=False),
        sa.Column("overdue", sa.Boolean(), nullable=False),
        sa.Column("overdue_since", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_sales_lead"),
    )
    op.create_table(
        "sales_stage_log",
        *_business_columns(),
        sa.Column("lead_id", sa.Uuid(), nullable=False),
        sa.Column("stage", sa.String(length=32), nullable=False),
        sa.Column("entered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_sales_stage_log"),
    )
    op.create_index("ix_sales_stage_log_lead_entered", "sales_stage_log", ["lead_id", "entered_at"])
    op.create_table(
        "sales_stage_sla",
        *_business_columns(),
        sa.Column("stage", sa.String(length=32), nullable=False),
        sa.Column("limit_hours", sa.Integer(), nullable=False),
        sa.Column("remind_owner_at_pct", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_sales_stage_sla"),
    )
    op.create_index(
        "uq_sales_stage_sla_site_stage_active",
        "sales_stage_sla",
        ["site_id", "stage"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.create_table(
        "sales_stage_reminder",
        *_business_columns(),
        sa.Column("lead_id", sa.Uuid(), nullable=False),
        sa.Column("stage_log_id", sa.Uuid(), nullable=False),
        sa.Column("level", sa.String(length=16), nullable=False),
        sa.Column("notified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recipient_id", sa.Uuid(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_sales_stage_reminder"),
    )
    op.create_index(
        "uq_sales_stage_reminder_log_level",
        "sales_stage_reminder",
        ["stage_log_id", "level"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )
    op.create_table(
        "config_change_log",
        *_business_columns(),
        sa.Column("entity", sa.String(length=64), nullable=False),
        sa.Column("change_type", sa.String(length=32), nullable=False),
        sa.Column("before_json", sa.JSON(), nullable=True),
        sa.Column("after_json", sa.JSON(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_config_change_log"),
    )
    op.create_table(
        "notification_log",
        *_business_columns(),
        sa.Column("lead_id", sa.Uuid(), nullable=False),
        sa.Column("stage_log_id", sa.Uuid(), nullable=False),
        sa.Column("level", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("recipient_id", sa.Uuid(), nullable=True),
        sa.Column("recipient_name", sa.String(length=120), nullable=True),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_notification_log"),
    )


def downgrade() -> None:
    op.drop_table("notification_log")
    op.drop_table("config_change_log")
    op.drop_index("uq_sales_stage_reminder_log_level", table_name="sales_stage_reminder")
    op.drop_table("sales_stage_reminder")
    op.drop_index("uq_sales_stage_sla_site_stage_active", table_name="sales_stage_sla")
    op.drop_table("sales_stage_sla")
    op.drop_index("ix_sales_stage_log_lead_entered", table_name="sales_stage_log")
    op.drop_table("sales_stage_log")
    op.drop_table("sales_lead")
    op.drop_table("app_user")


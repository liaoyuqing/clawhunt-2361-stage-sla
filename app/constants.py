from __future__ import annotations

PIPELINE_STAGES = (
    "new",
    "contacted",
    "visit_scheduled",
    "quoting",
    "contracting",
)

TERMINAL_STAGES = ("lost", "signed")

STAGE_LABELS = {
    "new": "新线索",
    "contacted": "已联系",
    "visit_scheduled": "已预约参观",
    "quoting": "报价中",
    "contracting": "签约中",
    "lost": "已流失",
    "signed": "已签约",
}

DEFAULT_LIMIT_HOURS = {
    "new": 24,
    "contacted": 7 * 24,
    "visit_scheduled": 14 * 24,
    "quoting": 14 * 24,
    "contracting": 14 * 24,
}

DEFAULT_REMIND_OWNER_AT_PCT = 80

ROLE_CONSULTANT = "consultant"
ROLE_SUPERVISOR = "supervisor"
ROLE_SITE_MANAGER = "site_manager"
ROLE_ORG_ADMIN = "org_admin"
READ_ROLES = (ROLE_CONSULTANT, ROLE_SUPERVISOR, ROLE_SITE_MANAGER, ROLE_ORG_ADMIN)
WRITE_ROLES = (ROLE_SITE_MANAGER, ROLE_ORG_ADMIN)


from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import NotificationLog

logger = logging.getLogger(__name__)


@dataclass
class NotificationMessage:
    org_id: UUID
    site_id: UUID
    lead_id: UUID
    stage_log_id: UUID
    level: str
    title: str
    body: str
    sent_at: datetime
    recipient_id: UUID | None = None
    recipient_name: str | None = None
    context: dict[str, Any] = field(default_factory=dict)


class Notifier(Protocol):
    def send(self, db: Session, message: NotificationMessage) -> NotificationLog:
        ...


class DatabaseNotifier:
    """Notification stub: persists what would be sent by the platform notification API.

    The real integration point is documented in README (integration points).
    """

    channel = "stub"

    def send(self, db: Session, message: NotificationMessage) -> NotificationLog:
        row = NotificationLog(
            org_id=message.org_id,
            site_id=message.site_id,
            lead_id=message.lead_id,
            stage_log_id=message.stage_log_id,
            level=message.level,
            title=message.title,
            body=message.body,
            recipient_id=message.recipient_id,
            recipient_name=message.recipient_name,
            channel=self.channel,
            payload=message.context,
            created_at=message.sent_at,
            updated_at=message.sent_at,
        )
        db.add(row)
        db.flush()
        logger.info(
            "stub notification level=%s lead=%s recipient=%s",
            message.level,
            message.lead_id,
            message.recipient_id,
        )
        return row


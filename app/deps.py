from __future__ import annotations

import uuid

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.clock import Clock, get_clock
from app.constants import READ_ROLES, ROLE_ORG_ADMIN, ROLE_SITE_MANAGER
from app.db import get_db
from app.models import AppUser


def get_current_user(
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
) -> AppUser:
    """IAM stub: the gateway is expected to inject a resolved user id.

    Production replaces this dependency with the S2-IAM adapter (see README).
    """
    if not x_user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing X-User-Id header (IAM stub)",
        )
    try:
        user_id = uuid.UUID(x_user_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="X-User-Id must be a UUID",
        ) from exc
    user = db.get(AppUser, user_id)
    if user is None or user.deleted_at is not None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="unknown or inactive user",
        )
    return user


def require_reader(user: AppUser = Depends(get_current_user)) -> AppUser:
    if user.role not in READ_ROLES:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="role is not allowed to read stage SLA")
    return user


def require_site_manager_for(user: AppUser, site_id: uuid.UUID) -> None:
    """Only the site's own manager (or an org admin) may replace the SLA group."""
    if user.role == ROLE_ORG_ADMIN:
        return
    if user.role == ROLE_SITE_MANAGER and user.site_id == site_id:
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="only the site manager of this site may replace the stage SLA",
    )


def clock_dependency() -> Clock:
    return get_clock()


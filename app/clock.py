from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Protocol


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime) -> datetime:
    """Normalize a datetime to timezone-aware UTC.

    SQLite drops timezone information on round-trip, so every comparison in this
    project goes through this helper instead of trusting the stored value.
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class Clock(Protocol):
    def now(self) -> datetime:
        ...


class SystemClock:
    def now(self) -> datetime:
        return utcnow()


class FrozenClock:
    """Deterministic clock used by tests and by the demo script."""

    def __init__(self, moment: datetime) -> None:
        self._moment = as_utc(moment)

    def now(self) -> datetime:
        return self._moment

    def set(self, moment: datetime) -> None:
        self._moment = as_utc(moment)

    def advance(self, seconds: float = 0, *, hours: float = 0, minutes: float = 0) -> datetime:
        self._moment = self._moment + timedelta(seconds=seconds, hours=hours, minutes=minutes)
        return self._moment


def get_clock() -> Clock:
    return SystemClock()


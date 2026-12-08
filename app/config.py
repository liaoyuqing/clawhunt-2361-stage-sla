from __future__ import annotations

import os


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise RuntimeError(f"environment variable {name} must be an integer") from exc


class Settings:
    """Runtime settings. Every value comes from the environment; see README."""

    def __init__(self) -> None:
        self.database_url: str = os.environ.get("SALES_DATABASE_URL") or os.environ.get("DATABASE_URL") or "sqlite+pysqlite:///./sales_dev.db"
        self.db_schema: str | None = os.environ.get("SALES_DB_SCHEMA") or None
        self.scan_interval_seconds: int = _int_env("SALES_SCAN_INTERVAL_SECONDS", 30 * 60)
        self.default_remind_owner_at_pct: int = _int_env("SALES_DEFAULT_REMIND_PCT", 80)

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")


settings = Settings()


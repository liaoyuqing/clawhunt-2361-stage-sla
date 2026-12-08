from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.constants import PIPELINE_STAGES

StageName = Literal["new", "contacted", "visit_scheduled", "quoting", "contracting"]


class StageSlaItemIn(BaseModel):
    stage: StageName
    limit_hours: int = Field(ge=1, le=8760, description="time limit in hours, 1..8760")
    remind_owner_at_pct: int = Field(default=80, ge=1, le=100)
    enabled: bool = True


class StageSlaGroupIn(BaseModel):
    """Whole-group replacement payload for one site."""

    site_id: UUID
    items: list[StageSlaItemIn] = Field(min_length=5, max_length=5)

    @model_validator(mode="after")
    def _must_cover_every_stage_once(self) -> "StageSlaGroupIn":
        stages = [item.stage for item in self.items]
        if len(set(stages)) != len(stages):
            raise ValueError("duplicate stage in items")
        missing = sorted(set(PIPELINE_STAGES) - set(stages))
        if missing:
            raise ValueError(f"items must cover every stage, missing: {', '.join(missing)}")
        return self


class StageSlaItemOut(BaseModel):
    stage: str
    limit_hours: int
    remind_owner_at_pct: int
    enabled: bool
    source: Literal["configured", "default"]
    updated_at: datetime | None = None


class StageSlaGroupOut(BaseModel):
    site_id: UUID
    items: list[StageSlaItemOut]
    change_log_id: UUID | None = None


class ConfigChangeOut(BaseModel):
    id: UUID
    site_id: UUID
    entity: str
    change_type: str
    before: list[dict] | None = None
    after: list[dict] | None = None
    created_by: UUID | None = None
    created_at: datetime


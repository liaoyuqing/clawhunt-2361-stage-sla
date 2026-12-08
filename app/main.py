from __future__ import annotations

import logging

from fastapi import FastAPI

from app.api.stage_sla import router as stage_sla_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def create_app() -> FastAPI:
    app = FastAPI(
        title="Sales stage SLA service",
        version="1.0.0",
        description="Stage time limits and the overdue scan job for the sales workbench.",
    )
    app.include_router(stage_sla_router)

    @app.get("/healthz", tags=["ops"])
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()


"""
HS Code Recommendation Service — FastAPI entrypoint.

This service is the recommendation brain.
nopCommerce (or any other client) calls it via HTTP.
It does NOT control nopCommerce — it advises it.
"""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.core.logging import configure_logging
from app.routers import health, classification, hs, integration

settings = get_settings()

configure_logging(settings.log_level)
logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    app = FastAPI(
        title="HS Code Recommendation Service",
        description=(
            "Local-first, deterministic HS code recommendation engine "
            "integrated with nopCommerce onboarding workflows."
        ),
        version="0.1.0",
        docs_url="/docs" if settings.is_development else None,
        redoc_url="/redoc" if settings.is_development else None,
    )

    # CORS — restrict in production to nopCommerce origin only
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"] if settings.is_development else [settings.nop_base_url],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Register routers
    app.include_router(health.router, tags=["Health"])
    app.include_router(classification.router, prefix="/classification", tags=["Classification"])
    app.include_router(hs.router, prefix="/hs", tags=["HS Taxonomy"])
    app.include_router(integration.router, prefix="/integration", tags=["Integration"])

    @app.on_event("startup")
    async def on_startup() -> None:
        logger.info(
            "HS Code Service starting",
            extra={"env": settings.app_env, "llm_enabled": settings.llm_enabled},
        )

    @app.on_event("shutdown")
    async def on_shutdown() -> None:
        logger.info("HS Code Service shutting down")

    return app


app = create_app()

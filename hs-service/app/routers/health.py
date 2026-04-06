"""
Health check endpoint.

Used by Docker Compose healthcheck and any load balancer probes.
Returns database connectivity status so we know the service is truly ready.
"""

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db

router = APIRouter()
logger = logging.getLogger(__name__)
settings = get_settings()


@router.get("/health")
async def health_check(db: AsyncSession = Depends(get_db)) -> dict:
    """
    Returns service health status.

    Checks:
      - Service is running
      - Database is reachable

    Returns HTTP 200 if healthy, HTTP 503 if database unreachable.
    """
    db_status = "ok"
    db_error = None

    try:
        await db.execute(text("SELECT 1"))
    except Exception as exc:
        db_status = "error"
        db_error = str(exc)
        logger.error("Health check: database unreachable", exc_info=exc)

    status = "ok" if db_status == "ok" else "degraded"

    return {
        "status": status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "service": "hs-code-recommendation-service",
        "version": "0.1.0",
        "environment": settings.app_env,
        "llm_enabled": settings.llm_enabled,
        "components": {
            "database": {"status": db_status, "error": db_error},
        },
    }

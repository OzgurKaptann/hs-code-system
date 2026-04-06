"""
Audit service.

Every meaningful state change in the classification workflow must
produce an audit event. Call emit() at every transition point.

This service is intentionally simple. It does one thing:
write an immutable append-only record to classification_audit_events.

Do NOT add business logic here.
"""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.integration import ClassificationAuditEvent


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def emit(
    db: AsyncSession,
    *,
    event_type: str,
    classification_request_id: Optional[uuid.UUID] = None,
    actor: Optional[str] = None,
    actor_type: str = "system",
    previous_state: Optional[str] = None,
    new_state: Optional[str] = None,
    event_data: Optional[Dict[str, Any]] = None,
    nop_product_id: Optional[str] = None,
    hs_code: Optional[str] = None,
) -> ClassificationAuditEvent:
    """
    Write a single audit event to the database.

    Call this at every state transition in the classification workflow:
      - request_created
      - recommendation_generated
      - user_accepted
      - user_overrode
      - synced_to_nop
      - sync_failed
      - reclassification_triggered
      - feedback_submitted
    """
    event = ClassificationAuditEvent(
        occurred_at=_now_iso(),
        event_type=event_type,
        classification_request_id=classification_request_id,
        actor=actor,
        actor_type=actor_type,
        previous_state=previous_state,
        new_state=new_state,
        event_data=event_data,
        nop_product_id=nop_product_id,
        hs_code=hs_code,
    )
    db.add(event)
    await db.flush()  # make event visible within current transaction before caller queries
    return event

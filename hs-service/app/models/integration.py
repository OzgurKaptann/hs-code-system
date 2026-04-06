"""
Integration and audit models.

Tables:
  - integration_sync_log        : Record of every sync event with nopCommerce
  - classification_audit_events : Immutable audit trail of all state changes

The audit table is append-only. No rows are deleted or updated.
"""

import uuid
from typing import Optional

from sqlalchemy import ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, PortableJSON, TimestampMixin, UUIDPrimaryKeyMixin


class IntegrationSyncLog(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """
    Record of each synchronization event between nopCommerce and hs-service.

    Direction:
      nop_to_hs  — nopCommerce pushing product data to hs-service
      hs_to_nop  — hs-service pushing confirmed HS code back to nopCommerce

    sync_status:
      success | partial | failed | retrying
    """

    __tablename__ = "integration_sync_log"
    __table_args__ = (
        Index("ix_isl_nop_product_id", "nop_product_id"),
        Index("ix_isl_sync_status", "sync_status"),
        Index("ix_isl_created_at", "created_at"),
    )

    nop_product_id: Mapped[str] = mapped_column(String(100), nullable=False)
    nop_store_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    direction: Mapped[str] = mapped_column(String(20), nullable=False)  # nop_to_hs | hs_to_nop
    sync_status: Mapped[str] = mapped_column(String(20), nullable=False)  # success | partial | failed | retrying
    error_detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # The classification request this sync event relates to
    classification_request_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("product_classification_requests.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Full request/response payloads for debugging
    request_payload: Mapped[Optional[dict]] = mapped_column(PortableJSON, nullable=True)
    response_payload: Mapped[Optional[dict]] = mapped_column(PortableJSON, nullable=True)

    # HTTP status from nopCommerce (when pushing back)
    http_status_code: Mapped[Optional[int]] = mapped_column(nullable=True)

    # Retry tracking
    attempt_number: Mapped[int] = mapped_column(default=1, nullable=False)

    def __repr__(self) -> str:
        return (
            f"<SyncLog dir={self.direction!r} status={self.sync_status!r} "
            f"product={self.nop_product_id!r}>"
        )


class ClassificationAuditEvent(UUIDPrimaryKeyMixin, Base):
    """
    Immutable audit trail for classification lifecycle events.

    APPEND-ONLY. No rows are updated or deleted.

    Every meaningful state transition in the classification workflow
    produces an audit event. This enables full reconstruction of
    what happened, who did it, and when.

    event_type examples:
      request_created
      recommendation_generated
      user_accepted
      user_overrode
      synced_to_nop
      sync_failed
      reclassification_triggered
      feedback_submitted
    """

    __tablename__ = "classification_audit_events"
    __table_args__ = (
        Index("ix_cae_request_id", "classification_request_id"),
        Index("ix_cae_event_type", "event_type"),
        Index("ix_cae_occurred_at", "occurred_at"),
    )

    # occurred_at is separate from created_at — it records WHEN the business event happened
    occurred_at: Mapped[str] = mapped_column(
        String(50), nullable=False, index=True
    )  # ISO8601 UTC string

    classification_request_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("product_classification_requests.id", ondelete="SET NULL"),
        nullable=True,
    )

    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    actor: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    actor_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="system"
    )  # system | user | nop_plugin | admin

    # Snapshot of relevant fields at time of event
    event_data: Mapped[Optional[dict]] = mapped_column(PortableJSON, nullable=True)

    # Optional: previous state → new state for state machine visibility
    previous_state: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    new_state: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)

    nop_product_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    hs_code: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)

    def __repr__(self) -> str:
        return f"<AuditEvent type={self.event_type!r} actor={self.actor!r}>"

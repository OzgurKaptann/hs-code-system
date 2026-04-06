"""
Classification workflow models.

These track the full lifecycle of a single product's HS code classification:
  1. Request created (product data ingested from nopCommerce)
  2. Predictions generated (candidates ranked by rule engine ± LLM)
  3. Selection confirmed (user picks, overrides, or accepts a candidate)

All IDs are UUIDs. nopCommerce product IDs are stored as external references.
"""

import uuid
from typing import List, Optional

from sqlalchemy import (
    Boolean,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, PortableJSON, TimestampMixin, UUIDPrimaryKeyMixin


class ProductClassificationRequest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """
    Represents a request to classify a product from nopCommerce.

    One request per product per classification event.
    A product may have multiple requests over time (reclassification).

    nop_product_id: The numeric product ID from nopCommerce.
    nop_vendor_id:  The vendor/store from nopCommerce.
    status:
      pending     — request received, awaiting recommendation
      processing  — engine is running
      recommended — candidates generated, awaiting user review
      confirmed   — user confirmed a selection
      failed      — engine error, review required
    """

    __tablename__ = "product_classification_requests"
    __table_args__ = (
        Index("ix_pcr_nop_product_id", "nop_product_id"),
        Index("ix_pcr_status", "status"),
        Index("ix_pcr_created_at", "created_at"),
    )

    nop_product_id: Mapped[str] = mapped_column(String(100), nullable=False)
    nop_vendor_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    nop_store_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # Product data snapshot at time of request
    product_name: Mapped[str] = mapped_column(String(500), nullable=False)
    product_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    product_category: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    product_attributes: Mapped[Optional[dict]] = mapped_column(PortableJSON, nullable=True)

    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", index=True
    )  # pending | processing | recommended | confirmed | failed

    # Who triggered this request
    requested_by: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    request_source: Mapped[str] = mapped_column(
        String(50), nullable=False, default="manual"
    )  # manual | bulk_import | api | nop_onboarding

    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Relationships
    predictions: Mapped[List["ProductHsPrediction"]] = relationship(
        "ProductHsPrediction",
        back_populates="classification_request",
        cascade="all, delete-orphan",
        order_by="ProductHsPrediction.rank",
    )
    selection: Mapped[Optional["ProductHsSelection"]] = relationship(
        "ProductHsSelection",
        back_populates="classification_request",
        uselist=False,
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<ClassificationRequest id={self.id} product={self.product_name!r} status={self.status!r}>"


class ProductHsPrediction(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """
    A single HS code candidate predicted for a classification request.

    Multiple predictions are generated per request (ranked by score).
    The engine records HOW each prediction was generated for auditability.

    engine_version: Identifies the rule engine version that generated this.
    method: How the candidate was derived.
      keyword_match     — deterministic keyword/rule matching
      example_match     — match against known examples
      llm_suggestion    — LLM-assisted (Phase 2+, clearly flagged)
    """

    __tablename__ = "product_hs_predictions"
    __table_args__ = (
        Index("ix_php_request_id", "classification_request_id"),
        Index("ix_php_hs_node_id", "hs_node_id"),
    )

    classification_request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("product_classification_requests.id", ondelete="CASCADE"),
        nullable=False,
    )
    hs_node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hs_nodes.id", ondelete="RESTRICT"),
        nullable=False,
    )

    hs_code: Mapped[str] = mapped_column(String(10), nullable=False)
    rank: Mapped[int] = mapped_column(Integer, nullable=False)  # 1 = top candidate
    score: Mapped[float] = mapped_column(Float, nullable=False)
    confidence_label: Mapped[str] = mapped_column(
        String(20), nullable=False, default="low"
    )  # low | medium | high

    method: Mapped[str] = mapped_column(
        String(30), nullable=False, default="keyword_match"
    )  # keyword_match | example_match | llm_suggestion
    engine_version: Mapped[str] = mapped_column(String(20), nullable=False, default="v1")

    # Human-readable explanation of why this code was suggested
    explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Matched evidence (keywords/examples that contributed)
    matched_evidence: Mapped[Optional[dict]] = mapped_column(PortableJSON, nullable=True)

    is_llm_assisted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Relationships
    classification_request: Mapped["ProductClassificationRequest"] = relationship(
        "ProductClassificationRequest", back_populates="predictions"
    )
    hs_node: Mapped["HsNode"] = relationship("HsNode")

    def __repr__(self) -> str:
        return (
            f"<HsPrediction code={self.hs_code!r} rank={self.rank} score={self.score:.3f}>"
        )


class ProductHsSelection(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """
    The final, user-confirmed HS code selection for a classification request.

    This is the authoritative output of the classification workflow.
    Once confirmed, this value should be written back to nopCommerce.

    selection_type:
      accepted_recommendation — user accepted a system candidate
      manual_override         — user searched and picked manually
      bulk_import             — confirmed via bulk import file

    confirmed_by: Username/email of the operator who confirmed.
    """

    __tablename__ = "product_hs_selections"
    __table_args__ = (
        UniqueConstraint(
            "classification_request_id", name="uq_phs_one_selection_per_request"
        ),
        Index("ix_phs_request_id", "classification_request_id"),
        Index("ix_phs_hs_node_id", "hs_node_id"),
    )

    classification_request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("product_classification_requests.id", ondelete="CASCADE"),
        nullable=False,
    )
    hs_node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hs_nodes.id", ondelete="RESTRICT"),
        nullable=False,
    )

    hs_code: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    selection_type: Mapped[str] = mapped_column(
        String(30), nullable=False
    )  # accepted_recommendation | manual_override | bulk_import

    confirmed_by: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    confirmation_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Was this selection written back to nopCommerce?
    synced_to_nop: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    synced_at: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # Link to the prediction that was accepted (NULL if manual override)
    accepted_prediction_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("product_hs_predictions.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Relationships
    classification_request: Mapped["ProductClassificationRequest"] = relationship(
        "ProductClassificationRequest", back_populates="selection"
    )
    hs_node: Mapped["HsNode"] = relationship("HsNode")

    def __repr__(self) -> str:
        return (
            f"<HsSelection code={self.hs_code!r} type={self.selection_type!r} "
            f"synced={self.synced_to_nop}>"
        )

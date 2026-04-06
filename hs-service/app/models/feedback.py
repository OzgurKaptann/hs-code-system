"""
Feedback model.

Records explicit user feedback on HS predictions.
Used to improve keyword weights and example quality over time.
This is NOT LLM training data — it feeds the deterministic engine.
"""

import uuid
from typing import Optional

from sqlalchemy import ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class HsFeedbackLog(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """
    Feedback record on a specific prediction.

    feedback_type:
      correct         — user confirmed this prediction was right
      incorrect       — user said this prediction was wrong
      partially_correct — user accepted but noted issues
      wrong_level     — right chapter/heading but wrong subheading
    """

    __tablename__ = "hs_feedback_log"
    __table_args__ = (
        Index("ix_hfl_request_id", "classification_request_id"),
        Index("ix_hfl_prediction_id", "prediction_id"),
        Index("ix_hfl_feedback_type", "feedback_type"),
    )

    classification_request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("product_classification_requests.id", ondelete="CASCADE"),
        nullable=False,
    )
    prediction_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("product_hs_predictions.id", ondelete="SET NULL"),
        nullable=True,
    )

    feedback_type: Mapped[str] = mapped_column(
        String(30), nullable=False
    )  # correct | incorrect | partially_correct | wrong_level

    feedback_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    submitted_by: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    # The HS code the user believed was actually correct (if different from prediction)
    correct_hs_code: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)

    # Relationships
    classification_request: Mapped["ProductClassificationRequest"] = relationship(
        "ProductClassificationRequest"
    )

    def __repr__(self) -> str:
        return f"<HsFeedbackLog type={self.feedback_type!r} by={self.submitted_by!r}>"

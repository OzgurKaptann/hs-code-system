"""
HS Taxonomy models.

These tables represent the HS code taxonomy loaded from official sources.
They are READ-ONLY during classification. Updates happen via a data import job (Phase 2).

Tables:
  - hs_nodes       : The HS code tree (chapters, headings, subheadings)
  - hs_keywords    : Keywords associated with each node (for deterministic matching)
  - hs_examples    : Concrete product examples tied to nodes (for matching + LLM context)
"""

import uuid
from typing import List, Optional

from sqlalchemy import (
    Boolean,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class HsNode(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """
    A node in the HS code taxonomy tree.

    Hierarchy levels:
      0 = Section  (e.g., "Section I — Live animals...")
      1 = Chapter  (e.g., "01 — Live animals")
      2 = Heading  (e.g., "0101 — Horses, asses, mules...")
      3 = Subheading (e.g., "010121 — Pure-bred breeding horses")

    The code field stores the HS code without dots (e.g., "010121").
    """

    __tablename__ = "hs_nodes"
    __table_args__ = (
        UniqueConstraint("code", name="uq_hs_nodes_code"),
        Index("ix_hs_nodes_parent_id", "parent_id"),
        Index("ix_hs_nodes_level", "level"),
    )

    code: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    level: Mapped[int] = mapped_column(Integer, nullable=False)  # 0=Section, 1=Chapter, 2=Heading, 3=Subheading
    is_leaf: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    parent_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hs_nodes.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Relationships
    parent: Mapped[Optional["HsNode"]] = relationship(
        "HsNode", remote_side="HsNode.id", back_populates="children"
    )
    children: Mapped[List["HsNode"]] = relationship(
        "HsNode", back_populates="parent", cascade="all, delete-orphan"
    )
    keywords: Mapped[List["HsKeyword"]] = relationship(
        "HsKeyword", back_populates="hs_node", cascade="all, delete-orphan"
    )
    examples: Mapped[List["HsExample"]] = relationship(
        "HsExample", back_populates="hs_node", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<HsNode code={self.code!r} level={self.level}>"


class HsKeyword(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """
    Keywords associated with an HS node.

    These are used by the deterministic rule engine (Phase 2) to match
    product name/description tokens against known HS code terms.

    keyword_type distinguishes:
      - 'primary'   : core technical term (high-weight match)
      - 'synonym'   : known synonym or trade term
      - 'exclusion' : product terms that explicitly do NOT belong here
    """

    __tablename__ = "hs_keywords"
    __table_args__ = (
        Index("ix_hs_keywords_hs_node_id", "hs_node_id"),
        Index("ix_hs_keywords_keyword", "keyword"),
    )

    hs_node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hs_nodes.id", ondelete="CASCADE"),
        nullable=False,
    )
    keyword: Mapped[str] = mapped_column(String(200), nullable=False)
    keyword_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="primary"
    )  # primary | synonym | exclusion
    weight: Mapped[float] = mapped_column(default=1.0, nullable=False)
    language: Mapped[str] = mapped_column(String(10), nullable=False, default="en")

    # Hard exclusions immediately disqualify the candidate regardless of positive score.
    # Soft exclusions (is_hard_exclusion=False) only reduce net_score.
    # Rule: set True for material/category incompatibilities (plastic vs steel).
    is_hard_exclusion: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Relationships
    hs_node: Mapped["HsNode"] = relationship("HsNode", back_populates="keywords")

    def __repr__(self) -> str:
        return f"<HsKeyword keyword={self.keyword!r} type={self.keyword_type!r}>"


class HsExample(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """
    Concrete product examples linked to an HS node.

    Sources:
      - Official HS Explanatory Notes
      - Historical confirmed classifications
      - Operator-entered examples

    Used for:
      - Deterministic example matching
      - LLM context injection (Phase 2+)
    """

    __tablename__ = "hs_examples"
    __table_args__ = (Index("ix_hs_examples_hs_node_id", "hs_node_id"),)

    hs_node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hs_nodes.id", ondelete="CASCADE"),
        nullable=False,
    )
    product_name: Mapped[str] = mapped_column(String(500), nullable=False)
    product_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(
        String(50), nullable=False, default="manual"
    )  # manual | official_notes | historical
    is_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Relationships
    hs_node: Mapped["HsNode"] = relationship("HsNode", back_populates="examples")

    def __repr__(self) -> str:
        return f"<HsExample product={self.product_name!r}>"

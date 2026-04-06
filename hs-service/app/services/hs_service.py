"""
HS Taxonomy service.

Handles read access to hs_nodes, hs_keywords, hs_examples.
All writes to taxonomy tables happen via data import jobs (Phase 2), not here.
"""

import logging
from typing import List, Optional

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.hs_taxonomy import HsNode, HsKeyword

logger = logging.getLogger(__name__)


async def search_hs_nodes(
    db: AsyncSession,
    *,
    query: str,
    level: Optional[int] = None,
    parent_code: Optional[str] = None,
    limit: int = 20,
) -> List[HsNode]:
    """
    Search HS nodes by keyword match against code and description.

    Phase 2 will replace this with proper full-text search or
    keyword-weighted scoring. For now, ilike is sufficient for
    interactive search.
    """
    stmt = select(HsNode).where(HsNode.is_active == True)

    # Text match on code or description
    stmt = stmt.where(
        or_(
            HsNode.code.ilike(f"%{query}%"),
            HsNode.description.ilike(f"%{query}%"),
        )
    )

    if level is not None:
        stmt = stmt.where(HsNode.level == level)

    if parent_code:
        # Resolve parent_code to a parent_id first
        parent_stmt = select(HsNode).where(HsNode.code == parent_code)
        result = await db.execute(parent_stmt)
        parent = result.scalar_one_or_none()
        if parent:
            stmt = stmt.where(HsNode.parent_id == parent.id)

    stmt = stmt.order_by(HsNode.code).limit(limit)
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def get_hs_node_by_code(db: AsyncSession, code: str) -> Optional[HsNode]:
    """Fetch a single HS node by its code."""
    stmt = select(HsNode).where(HsNode.code == code, HsNode.is_active == True)
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def get_hs_tree(
    db: AsyncSession,
    *,
    parent_id: Optional[str] = None,
    max_level: int = 1,
) -> List[HsNode]:
    """
    Fetch top-level HS nodes for tree display.

    Returns level 0 (sections) or level 1 (chapters) by default.
    Tree expansion is done incrementally by the UI — do NOT
    load the full tree in one query.
    """
    stmt = select(HsNode).where(
        HsNode.is_active == True,
        HsNode.level <= max_level,
    )
    if parent_id is None:
        stmt = stmt.where(HsNode.parent_id == None)  # noqa: E711

    stmt = stmt.order_by(HsNode.code)
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def count_hs_nodes(db: AsyncSession) -> int:
    """Return total count of active HS nodes (used in health check)."""
    stmt = select(func.count()).select_from(HsNode).where(HsNode.is_active == True)
    result = await db.execute(stmt)
    return result.scalar_one()

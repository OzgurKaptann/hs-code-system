"""
HS Taxonomy router.

Endpoints:
  GET /hs/search  — Search HS codes by keyword or product name
  GET /hs/tree    — Browse top-level HS tree structure
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.schemas.hs import (
    HsNodeResponse,
    HsSearchResponse,
    HsTreeResponse,
    HsTreeNode,
)
from app.services import hs_service

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get(
    "/search",
    response_model=HsSearchResponse,
    summary="Search HS codes by product name or keyword",
)
async def search_hs(
    q: str = Query(..., min_length=2, description="Search term"),
    level: Optional[int] = Query(None, ge=0, le=3, description="Filter by tree level"),
    parent_code: Optional[str] = Query(None, description="Restrict to children of this code"),
    limit: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> HsSearchResponse:
    """
    Search the HS taxonomy by product name or keyword.

    Used by the nopCommerce UI when an operator manually searches
    for an HS code to override a recommendation.

    PHASE 1: Simple ilike match against code and description.
    PHASE 2: Full-text search with keyword weight scoring.
    """
    nodes = await hs_service.search_hs_nodes(
        db, query=q, level=level, parent_code=parent_code, limit=limit
    )

    return HsSearchResponse(
        query=q,
        results=[
            HsNodeResponse(
                id=n.id,
                code=n.code,
                description=n.description,
                level=n.level,
                is_leaf=n.is_leaf,
                is_active=n.is_active,
                parent_id=n.parent_id,
            )
            for n in nodes
        ],
        total=len(nodes),
    )


@router.get(
    "/tree",
    response_model=HsTreeResponse,
    summary="Browse top-level HS code tree",
)
async def get_hs_tree(
    db: AsyncSession = Depends(get_db),
) -> HsTreeResponse:
    """
    Returns the top-level HS taxonomy tree (Sections and Chapters).

    The UI should load children lazily via /hs/search with parent_code.
    Do NOT return the full tree in one call — it is too large.

    PHASE 1: Returns level 0 + level 1 nodes with no children.
    PHASE 2: Support recursive expansion up to a configurable depth.
    """
    nodes = await hs_service.get_hs_tree(db, max_level=1)

    tree_nodes = [
        HsTreeNode(
            id=n.id,
            code=n.code,
            description=n.description,
            level=n.level,
            is_leaf=n.is_leaf,
            children=[],  # Phase 2: lazy load
        )
        for n in nodes
    ]

    return HsTreeResponse(nodes=tree_nodes, total_nodes=len(tree_nodes))

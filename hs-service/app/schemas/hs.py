"""
Pydantic schemas for HS taxonomy endpoints.
"""

import uuid
from typing import List, Optional

from pydantic import BaseModel, Field


class HsNodeBase(BaseModel):
    code: str
    description: str
    level: int
    is_leaf: bool


class HsNodeResponse(HsNodeBase):
    id: uuid.UUID
    parent_id: Optional[uuid.UUID]
    is_active: bool

    class Config:
        from_attributes = True


class HsNodeDetail(HsNodeResponse):
    """Detailed node response including keywords."""
    keywords: List[str] = []
    children_count: int = 0


class HsSearchRequest(BaseModel):
    """
    GET /hs/search?q=...&level=...&parent_code=...

    Query parameters for HS code search.
    """

    q: str = Field(..., min_length=2, description="Search query (product name or keyword)")
    level: Optional[int] = Field(None, ge=0, le=3, description="Filter by tree level")
    parent_code: Optional[str] = Field(None, description="Restrict to children of this code")
    limit: int = Field(default=20, ge=1, le=100)

    class Config:
        json_schema_extra = {
            "example": {
                "q": "stainless steel bottle",
                "level": 3,
                "limit": 10,
            }
        }


class HsSearchResponse(BaseModel):
    query: str
    results: List[HsNodeResponse]
    total: int


class HsTreeNode(HsNodeBase):
    """Recursive tree node for GET /hs/tree."""

    id: uuid.UUID
    children: List["HsTreeNode"] = []

    class Config:
        from_attributes = True


HsTreeNode.model_rebuild()


class HsTreeResponse(BaseModel):
    """Response for GET /hs/tree"""

    nodes: List[HsTreeNode]
    total_nodes: int

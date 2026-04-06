"""
Pydantic schemas for nopCommerce integration endpoints.
"""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------
# Inbound sync (nopCommerce → hs-service)
# ---------------------------------------------------------------

class NopProductSyncItem(BaseModel):
    """A single product payload from nopCommerce sync."""

    nop_product_id: str
    nop_vendor_id: Optional[str] = None
    nop_store_id: Optional[str] = None
    product_name: str
    product_description: Optional[str] = None
    product_category: Optional[str] = None
    product_attributes: Optional[Dict[str, Any]] = None


class NopSyncRequest(BaseModel):
    """
    POST /integration/nopcommerce/sync

    Sent by nopCommerce plugin to batch-submit products for classification.
    The API key authenticates the request.
    """

    api_key: str = Field(..., description="Integration API key (from NOP_INTEGRATION_API_KEY)")
    products: List[NopProductSyncItem] = Field(..., min_length=1, max_length=100)
    requested_by: Optional[str] = Field(None)
    request_source: str = Field(default="nop_onboarding")

    class Config:
        json_schema_extra = {
            "example": {
                "api_key": "nop-dev-key",
                "products": [
                    {
                        "nop_product_id": "12345",
                        "nop_vendor_id": "vendor_42",
                        "product_name": "Stainless Steel Water Bottle 500ml",
                        "product_category": "Kitchen & Dining",
                        "product_attributes": {"material": "stainless steel"},
                    }
                ],
                "requested_by": "system",
                "request_source": "nop_onboarding",
            }
        }


class NopSyncResultItem(BaseModel):
    nop_product_id: str
    classification_request_id: Optional[str]
    status: str  # queued | skipped | failed
    message: Optional[str] = None


class NopSyncResponse(BaseModel):
    """Response summary from sync endpoint."""

    total_received: int
    queued: int
    skipped: int
    failed: int
    results: List[NopSyncResultItem]


# ---------------------------------------------------------------
# Product latest request (GET /classification/product/{id}/latest)
# ---------------------------------------------------------------

class ProductLatestSelectionResponse(BaseModel):
    """Embedded selection data in product-latest response."""

    hs_code: str
    selection_type: str
    confirmed_by: Optional[str]
    confirmation_note: Optional[str]
    accepted_prediction_id: Optional[uuid.UUID]
    synced_to_nop: bool
    confirmed_at: datetime


class ProductLatestResponse(BaseModel):
    """
    GET /classification/product/{nop_product_id}/latest

    Returns the most recent classification request for a given nopCommerce product ID,
    with its selection if confirmed. Used by the nopCommerce plugin to check current
    classification state before showing the panel.
    """

    nop_product_id: str
    classification_request_id: uuid.UUID
    status: str  # pending | processing | recommended | confirmed | failed
    product_name: str
    candidate_count: int
    created_at: datetime
    selection: Optional[ProductLatestSelectionResponse]

    class Config:
        from_attributes = True


# ---------------------------------------------------------------
# Review queue (GET /integration/nopcommerce/review-queue)
# ---------------------------------------------------------------

class ReviewQueueItemSelectionSummary(BaseModel):
    """Brief selection info embedded in a review queue row."""

    hs_code: str
    selection_type: str
    confirmed_by: Optional[str]
    confirmed_at: datetime


class ReviewQueueItem(BaseModel):
    """
    One row in the HS code review queue.

    Represents a classification request in a given review state.
    """

    classification_request_id: uuid.UUID
    nop_product_id: str
    nop_vendor_id: Optional[str]
    product_name: str
    status: str  # pending | processing | recommended | confirmed | failed
    candidate_count: int
    top_hs_code: Optional[str]
    top_confidence: Optional[str]
    request_source: str
    requested_by: Optional[str]
    created_at: datetime
    selection: Optional[ReviewQueueItemSelectionSummary]

    class Config:
        from_attributes = True


class ReviewQueueResponse(BaseModel):
    """
    GET /integration/nopcommerce/review-queue

    Paginated list of classification requests filtered by status.
    Used by the nopCommerce plugin's bulk review page.
    """

    total_count: int
    page: int
    page_size: int
    status_filter: Optional[str]
    items: List[ReviewQueueItem]

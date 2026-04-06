"""
Pydantic schemas for classification API endpoints.

These define the request/response contracts between nopCommerce and hs-service.
"""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------
# Classification Request
# ---------------------------------------------------------------

class ClassificationRequestCreate(BaseModel):
    """
    POST /classification/request

    Sent by the nopCommerce plugin when a product needs HS code classification.
    """

    nop_product_id: str = Field(..., description="Product ID from nopCommerce")
    nop_vendor_id: Optional[str] = Field(None, description="Vendor/store ID")
    nop_store_id: Optional[str] = Field(None, description="Store ID")

    product_name: str = Field(..., min_length=1, max_length=500)
    product_description: Optional[str] = Field(None)
    product_category: Optional[str] = Field(None, max_length=200)
    product_attributes: Optional[Dict[str, Any]] = Field(
        None,
        description="Key-value product attributes (material, weight, use case, etc.)",
    )

    requested_by: Optional[str] = Field(None, description="Username of requesting operator")
    request_source: str = Field(
        default="manual",
        description="How this request was triggered",
        pattern="^(manual|bulk_import|api|nop_onboarding)$",
    )

    class Config:
        json_schema_extra = {
            "example": {
                "nop_product_id": "12345",
                "nop_vendor_id": "vendor_42",
                "nop_store_id": "store_1",
                "product_name": "Stainless Steel Water Bottle 500ml",
                "product_description": "Double-wall vacuum insulated stainless steel bottle for hot and cold beverages.",
                "product_category": "Kitchen & Dining",
                "product_attributes": {
                    "material": "stainless steel",
                    "capacity": "500ml",
                    "insulated": True,
                },
                "requested_by": "ops@example.com",
                "request_source": "nop_onboarding",
            }
        }


class ClassificationRequestResponse(BaseModel):
    """Response after creating a classification request."""

    id: uuid.UUID
    nop_product_id: str
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


# ---------------------------------------------------------------
# Recommendation
# ---------------------------------------------------------------

class HsPredictionItem(BaseModel):
    """A single HS code candidate in the recommendation response."""

    prediction_id: uuid.UUID
    hs_code: str
    description: str
    rank: int
    score: float
    confidence_label: str  # low | medium | high
    method: str
    explanation: Optional[str]
    matched_evidence: Optional[Dict[str, Any]]
    is_llm_assisted: bool

    class Config:
        from_attributes = True


class RecommendationResponse(BaseModel):
    """
    POST /classification/{id}/recommend

    Returns the ranked list of HS code candidates for operator review.
    """

    classification_request_id: uuid.UUID
    status: str
    product_name: str
    candidates: List[HsPredictionItem]
    engine_version: str
    generated_at: datetime

    class Config:
        json_schema_extra = {
            "example": {
                "classification_request_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
                "status": "recommended",
                "product_name": "Stainless Steel Water Bottle 500ml",
                "candidates": [
                    {
                        "prediction_id": "7c4f8912-...",
                        "hs_code": "731020",
                        "description": "Containers of iron or steel, for compressed or liquefied gas",
                        "rank": 1,
                        "score": 0.87,
                        "confidence_label": "high",
                        "method": "keyword_match",
                        "explanation": "Matched keywords: stainless steel, container, bottle",
                        "matched_evidence": {"keywords": ["stainless steel", "bottle"]},
                        "is_llm_assisted": False,
                    }
                ],
                "engine_version": "v1",
                "generated_at": "2026-04-06T12:00:00Z",
            }
        }


# ---------------------------------------------------------------
# Confirmation
# ---------------------------------------------------------------

class ConfirmSelectionRequest(BaseModel):
    """
    POST /classification/{id}/confirm

    Sent by the operator (via nopCommerce UI or direct API call)
    to confirm the final HS code selection.
    """

    selected_hs_code: str = Field(..., min_length=4, max_length=10)
    accepted_prediction_id: Optional[uuid.UUID] = Field(
        None,
        description="Set if user accepted a system prediction. NULL for manual override.",
    )
    selection_type: str = Field(
        ...,
        pattern="^(accepted_recommendation|manual_override|bulk_import)$",
    )
    confirmed_by: Optional[str] = Field(None, description="Username/email of confirming operator")
    confirmation_note: Optional[str] = Field(None)

    class Config:
        json_schema_extra = {
            "example": {
                "selected_hs_code": "731020",
                "accepted_prediction_id": "7c4f8912-5717-4562-b3fc-2c963f66afa6",
                "selection_type": "accepted_recommendation",
                "confirmed_by": "ops@example.com",
                "confirmation_note": None,
            }
        }


class ConfirmSelectionResponse(BaseModel):
    """Response after a successful confirmation."""

    classification_request_id: uuid.UUID
    selected_hs_code: str
    status: str
    confirmed_by: Optional[str]
    confirmed_at: datetime

    class Config:
        from_attributes = True


# ---------------------------------------------------------------
# Audit
# ---------------------------------------------------------------

class AuditEventItem(BaseModel):
    """A single audit event entry."""

    id: uuid.UUID
    event_type: str
    actor: Optional[str]
    actor_type: str
    occurred_at: str
    previous_state: Optional[str]
    new_state: Optional[str]
    event_data: Optional[Dict[str, Any]]
    hs_code: Optional[str]

    class Config:
        from_attributes = True


class AuditTrailResponse(BaseModel):
    """GET /classification/{id}/audit"""

    classification_request_id: uuid.UUID
    product_name: str
    nop_product_id: str
    events: List[AuditEventItem]

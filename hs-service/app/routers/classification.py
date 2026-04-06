"""
Classification router.

Endpoints:
  POST /classification/request         — Create a new classification request
  POST /classification/{id}/recommend  — Trigger recommendation engine
  POST /classification/{id}/confirm    — Confirm final HS code selection
  GET  /classification/{id}/audit      — Retrieve full audit trail
"""

import uuid
import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    ClassificationAlreadyConfirmedError,
    ClassificationRequestNotFoundError,
    http_conflict,
    http_not_found,
)
from app.database import get_db
from app.schemas.classification import (
    AuditEventItem,
    AuditTrailResponse,
    ClassificationRequestCreate,
    ClassificationRequestResponse,
    ConfirmSelectionRequest,
    ConfirmSelectionResponse,
    HsPredictionItem,
    RecommendationResponse,
)
from app.schemas.integration import (
    ProductLatestResponse,
    ProductLatestSelectionResponse,
)
from app.services import classification_service

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post(
    "/request",
    response_model=ClassificationRequestResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new classification request",
)
async def create_classification_request(
    payload: ClassificationRequestCreate,
    db: AsyncSession = Depends(get_db),
) -> ClassificationRequestResponse:
    """
    Accepts product data from nopCommerce and creates a classification request.

    This is the entry point for the HS code classification workflow.
    After creation, call POST /classification/{id}/recommend to get candidates.
    """
    request = await classification_service.create_request(db, payload)
    return ClassificationRequestResponse(
        id=request.id,
        nop_product_id=request.nop_product_id,
        status=request.status,
        created_at=request.created_at,
    )


@router.post(
    "/{request_id}/recommend",
    response_model=RecommendationResponse,
    summary="Run recommendation engine for a classification request",
)
async def recommend(
    request_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> RecommendationResponse:
    """
    Triggers the HS code recommendation engine for the given request.

    Returns a ranked list of HS code candidates.

    PHASE 1: Returns an empty candidate list — engine stub only.
    PHASE 2: Will return keyword-matched and scored candidates.
    """
    try:
        request = await classification_service.generate_recommendations(db, request_id)
    except ClassificationRequestNotFoundError:
        raise http_not_found(f"Classification request {request_id} not found")
    except ClassificationAlreadyConfirmedError:
        raise http_conflict(f"Classification request {request_id} is already confirmed")

    # Load predictions after generation
    full_request = await classification_service.get_request_with_predictions(db, request_id)

    candidates = [
        HsPredictionItem(
            prediction_id=p.id,
            hs_code=p.hs_code,
            description="",  # Phase 2: join hs_node.description
            rank=p.rank,
            score=p.score,
            confidence_label=p.confidence_label,
            method=p.method,
            explanation=p.explanation,
            matched_evidence=p.matched_evidence,
            is_llm_assisted=p.is_llm_assisted,
        )
        for p in full_request.predictions
    ]

    return RecommendationResponse(
        classification_request_id=request_id,
        status=full_request.status,
        product_name=full_request.product_name,
        candidates=candidates,
        engine_version="v1",
        generated_at=datetime.now(timezone.utc),
    )


@router.post(
    "/{request_id}/confirm",
    response_model=ConfirmSelectionResponse,
    summary="Confirm final HS code selection",
)
async def confirm_selection(
    request_id: uuid.UUID,
    payload: ConfirmSelectionRequest,
    db: AsyncSession = Depends(get_db),
) -> ConfirmSelectionResponse:
    """
    Records the operator's confirmed HS code selection.

    This is the final step in the classification workflow.
    After confirmation, the result should be synced back to nopCommerce.
    """
    try:
        selection = await classification_service.confirm_selection(db, request_id, payload)
    except ClassificationRequestNotFoundError:
        raise http_not_found(f"Classification request {request_id} not found")
    except ClassificationAlreadyConfirmedError:
        raise http_conflict(f"Classification request {request_id} is already confirmed")

    return ConfirmSelectionResponse(
        classification_request_id=request_id,
        selected_hs_code=selection.hs_code,
        status="confirmed",
        confirmed_by=selection.confirmed_by,
        confirmed_at=selection.created_at,
    )


@router.get(
    "/product/{nop_product_id}/latest",
    response_model=ProductLatestResponse,
    summary="Get the latest classification request for a nopCommerce product",
)
async def get_product_latest(
    nop_product_id: str,
    db: AsyncSession = Depends(get_db),
) -> ProductLatestResponse:
    """
    Returns the most recent classification request for the given nopCommerce product ID.

    Used by the nopCommerce plugin to check classification state before rendering
    the admin panel. Returns 404 if no request exists for this product yet.
    """
    request = await classification_service.get_product_latest_request(db, nop_product_id)

    if request is None:
        raise http_not_found(f"No classification request found for product {nop_product_id!r}")

    selection_data = None
    if request.selection is not None:
        sel = request.selection
        selection_data = ProductLatestSelectionResponse(
            hs_code=sel.hs_code,
            selection_type=sel.selection_type,
            confirmed_by=sel.confirmed_by,
            confirmation_note=sel.confirmation_note,
            accepted_prediction_id=sel.accepted_prediction_id,
            synced_to_nop=sel.synced_to_nop,
            confirmed_at=sel.created_at,
        )

    return ProductLatestResponse(
        nop_product_id=request.nop_product_id,
        classification_request_id=request.id,
        status=request.status,
        product_name=request.product_name,
        candidate_count=len(request.predictions),
        created_at=request.created_at,
        selection=selection_data,
    )


@router.get(
    "/{request_id}/audit",
    response_model=AuditTrailResponse,
    summary="Retrieve full audit trail for a classification request",
)
async def get_audit_trail(
    request_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> AuditTrailResponse:
    """
    Returns the complete, ordered audit trail for a classification request.

    Each event records what happened, who did it, and when.
    This is the primary instrument for compliance review and override inspection.
    """
    try:
        request, events = await classification_service.get_audit_trail(db, request_id)
    except ClassificationRequestNotFoundError:
        raise http_not_found(f"Classification request {request_id} not found")

    return AuditTrailResponse(
        classification_request_id=request_id,
        product_name=request.product_name,
        nop_product_id=request.nop_product_id,
        events=[
            AuditEventItem(
                id=e.id,
                event_type=e.event_type,
                actor=e.actor,
                actor_type=e.actor_type,
                occurred_at=e.occurred_at,
                previous_state=e.previous_state,
                new_state=e.new_state,
                event_data=e.event_data,
                hs_code=e.hs_code,
            )
            for e in events
        ],
    )

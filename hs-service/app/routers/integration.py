"""
nopCommerce integration router.

Endpoints:
  POST /integration/nopcommerce/sync            — Batch sync products from nopCommerce
  GET  /integration/nopcommerce/review-queue    — Paginated review queue with status filter
  POST /integration/nopcommerce/mark-synced     — Mark a selection as written back to nopCommerce

All endpoints require API key authentication via X-Api-Key header or api_key query param.
"""

import logging
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.exceptions import http_unauthorized, http_not_found
from app.database import get_db
from app.models.integration import IntegrationSyncLog
from app.schemas.classification import ClassificationRequestCreate
from app.schemas.integration import (
    NopSyncRequest,
    NopSyncResponse,
    NopSyncResultItem,
    ProductLatestSelectionResponse,
    ReviewQueueItem,
    ReviewQueueItemSelectionSummary,
    ReviewQueueResponse,
)
from app.services import classification_service

router = APIRouter()
logger = logging.getLogger(__name__)
settings = get_settings()


def _verify_api_key(api_key: str) -> None:
    """Raise 401 if the provided API key does not match configured key."""
    if api_key != settings.nop_integration_api_key:
        raise http_unauthorized("Invalid integration API key")


@router.post(
    "/nopcommerce/sync",
    response_model=NopSyncResponse,
    status_code=status.HTTP_200_OK,
    summary="Batch sync products from nopCommerce for HS classification",
)
async def sync_from_nopcommerce(
    payload: NopSyncRequest,
    db: AsyncSession = Depends(get_db),
) -> NopSyncResponse:
    """
    Accepts a batch of products from nopCommerce and creates
    classification requests for each one.

    Authentication: payload.api_key must match NOP_INTEGRATION_API_KEY.

    Designed for:
      - Bulk onboarding import flows
      - Automated sync when products are created/updated in nopCommerce
      - Manual admin trigger for reclassification batches

    Returns a summary of queued/failed/skipped items so the caller
    knows what to retry.
    """
    _verify_api_key(payload.api_key)

    results: list[NopSyncResultItem] = []
    queued = 0
    skipped = 0
    failed = 0

    for product in payload.products:
        try:
            classification_request = await classification_service.create_request(
                db,
                ClassificationRequestCreate(
                    nop_product_id=product.nop_product_id,
                    nop_vendor_id=product.nop_vendor_id,
                    nop_store_id=product.nop_store_id,
                    product_name=product.product_name,
                    product_description=product.product_description,
                    product_category=product.product_category,
                    product_attributes=product.product_attributes,
                    requested_by=payload.requested_by,
                    request_source=payload.request_source,
                ),
            )

            sync_log = IntegrationSyncLog(
                nop_product_id=product.nop_product_id,
                nop_store_id=product.nop_store_id,
                direction="nop_to_hs",
                sync_status="success",
                classification_request_id=classification_request.id,
                request_payload=product.model_dump(),
            )
            db.add(sync_log)

            results.append(
                NopSyncResultItem(
                    nop_product_id=product.nop_product_id,
                    classification_request_id=str(classification_request.id),
                    status="queued",
                )
            )
            queued += 1

        except Exception as exc:
            logger.error(
                "Failed to create classification request for product %s: %s",
                product.nop_product_id,
                exc,
                exc_info=True,
            )

            sync_log = IntegrationSyncLog(
                nop_product_id=product.nop_product_id,
                nop_store_id=product.nop_store_id,
                direction="nop_to_hs",
                sync_status="failed",
                error_detail=str(exc),
                request_payload=product.model_dump(),
            )
            db.add(sync_log)

            results.append(
                NopSyncResultItem(
                    nop_product_id=product.nop_product_id,
                    classification_request_id=None,
                    status="failed",
                    message=str(exc),
                )
            )
            failed += 1

    return NopSyncResponse(
        total_received=len(payload.products),
        queued=queued,
        skipped=skipped,
        failed=failed,
        results=results,
    )


@router.get(
    "/nopcommerce/review-queue",
    response_model=ReviewQueueResponse,
    summary="Paginated HS code review queue for nopCommerce operators",
)
async def get_review_queue(
    api_key: str = Query(..., description="Integration API key"),
    status_filter: Optional[str] = Query(
        None,
        description="Filter by status: pending|processing|recommended|confirmed|failed|unconfirmed",
    ),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> ReviewQueueResponse:
    """
    Returns a paginated, filterable list of classification requests for bulk review.

    Used by the nopCommerce plugin's HS Review Queue admin page.

    status_filter shortcuts:
      unconfirmed — returns pending + processing + recommended + failed combined
      (any other value is passed through as-is)

    Example:
      GET /integration/nopcommerce/review-queue?api_key=nop-dev-key&status_filter=recommended&page=1&page_size=20
    """
    _verify_api_key(api_key)

    items, total_count = await classification_service.get_review_queue(
        db,
        status_filter=status_filter,
        page=page,
        page_size=page_size,
    )

    def _to_item(req) -> ReviewQueueItem:
        top_prediction = req.predictions[0] if req.predictions else None
        selection_summary = None
        if req.selection:
            selection_summary = ReviewQueueItemSelectionSummary(
                hs_code=req.selection.hs_code,
                selection_type=req.selection.selection_type,
                confirmed_by=req.selection.confirmed_by,
                confirmed_at=req.selection.created_at,
            )
        return ReviewQueueItem(
            classification_request_id=req.id,
            nop_product_id=req.nop_product_id,
            nop_vendor_id=req.nop_vendor_id,
            product_name=req.product_name,
            status=req.status,
            candidate_count=len(req.predictions),
            top_hs_code=top_prediction.hs_code if top_prediction else None,
            top_confidence=top_prediction.confidence_label if top_prediction else None,
            request_source=req.request_source,
            requested_by=req.requested_by,
            created_at=req.created_at,
            selection=selection_summary,
        )

    return ReviewQueueResponse(
        total_count=total_count,
        page=page,
        page_size=page_size,
        status_filter=status_filter,
        items=[_to_item(r) for r in items],
    )


@router.post(
    "/nopcommerce/mark-synced/{request_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Mark a confirmed selection as written back to nopCommerce",
)
async def mark_synced(
    request_id: uuid.UUID,
    api_key: str = Query(..., description="Integration API key"),
    db: AsyncSession = Depends(get_db),
) -> None:
    """
    Called by the nopCommerce plugin after successfully writing the confirmed
    HS code to the nopCommerce extension table.

    Updates the ProductHsSelection.synced_to_nop flag and emits an audit event.
    Idempotent — safe to call multiple times.
    """
    _verify_api_key(api_key)
    await classification_service.mark_synced_to_nop(db, request_id)

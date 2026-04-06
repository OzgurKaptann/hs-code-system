"""
Classification service.

Orchestrates the classification workflow:
  1. Create a classification request
  2. Run the rule engine and persist predictions
  3. Accept confirmation and record selection
  4. Return audit trail

This service is the coordinator. It does NOT contain matching or scoring logic.
All classification intelligence lives in app/engine/.
"""

import logging
import uuid
from datetime import datetime, timezone
from typing import List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.core.exceptions import (
    ClassificationAlreadyConfirmedError,
    ClassificationRequestNotFoundError,
)
from app.engine import rule_engine
from app.engine.models import PredictionCandidate, ProductInput
from app.models.classification import (
    ProductClassificationRequest,
    ProductHsPrediction,
    ProductHsSelection,
)
from app.models.integration import ClassificationAuditEvent
from app.schemas.classification import (
    ClassificationRequestCreate,
    ConfirmSelectionRequest,
)
from app.services import audit_service

logger = logging.getLogger(__name__)
settings = get_settings()


async def create_request(
    db: AsyncSession,
    payload: ClassificationRequestCreate,
) -> ProductClassificationRequest:
    """
    Create a new classification request from a nopCommerce product payload.
    Emits: request_created audit event.
    """
    request = ProductClassificationRequest(
        nop_product_id=payload.nop_product_id,
        nop_vendor_id=payload.nop_vendor_id,
        nop_store_id=payload.nop_store_id,
        product_name=payload.product_name,
        product_description=payload.product_description,
        product_category=payload.product_category,
        product_attributes=payload.product_attributes,
        status="pending",
        requested_by=payload.requested_by,
        request_source=payload.request_source,
    )
    db.add(request)
    await db.flush()

    await audit_service.emit(
        db,
        event_type="request_created",
        classification_request_id=request.id,
        actor=payload.requested_by,
        actor_type="user" if payload.requested_by else "system",
        new_state="pending",
        nop_product_id=payload.nop_product_id,
        event_data={"product_name": payload.product_name, "source": payload.request_source},
    )

    logger.info("Classification request created: %s", request.id)
    return request


async def generate_recommendations(
    db: AsyncSession,
    request_id: uuid.UUID,
) -> ProductClassificationRequest:
    """
    Run the rule engine for a classification request and persist predictions.

    Engine contract:
      - Returns [] if taxonomy is empty (valid — not an error)
      - Returns [] if no keywords matched above threshold (valid)
      - Does NOT call external APIs
      - Does NOT require LLM
      - Is deterministic — same input → same output

    Emits:
      - recommendation_started
      - recommendation_generated (with candidate count)
      - recommendation_failed    (on engine exception — does NOT crash the request)
    """
    request = await _get_request_or_raise(db, request_id)

    if request.status == "confirmed":
        raise ClassificationAlreadyConfirmedError(str(request_id))

    # Mark as processing
    request.status = "processing"
    db.add(request)
    await db.flush()

    await audit_service.emit(
        db,
        event_type="recommendation_started",
        classification_request_id=request.id,
        previous_state="pending",
        new_state="processing",
        nop_product_id=request.nop_product_id,
        event_data={"engine_version": "v1"},
    )

    # Build product input for the engine.
    # product_description maps to short_description.
    # long_description is sourced from product_attributes["long_description"]
    # if present, or left None. Full schema split happens in Phase 3.
    long_desc = None
    if request.product_attributes and isinstance(request.product_attributes, dict):
        long_desc = request.product_attributes.pop("long_description", None)

    product_input = ProductInput(
        product_name=request.product_name,
        short_description=request.product_description,
        long_description=long_desc,
        product_category=request.product_category,
        product_attributes=request.product_attributes,
    )

    try:
        candidates: List[PredictionCandidate] = await rule_engine.run(
            product_input=product_input,
            db=db,
            max_candidates=settings.max_candidates,
            min_raw_score=settings.engine_min_raw_score,
        )
    except Exception as exc:
        logger.error(
            "Rule engine failed for request %s: %s", request_id, exc, exc_info=True
        )
        request.status = "failed"
        request.error_message = f"Engine error: {exc}"
        db.add(request)
        await db.flush()

        await audit_service.emit(
            db,
            event_type="recommendation_failed",
            classification_request_id=request.id,
            previous_state="processing",
            new_state="failed",
            nop_product_id=request.nop_product_id,
            event_data={"error": str(exc)},
        )
        return request

    # Persist predictions
    await _persist_predictions(db, request.id, candidates)

    # Mark as recommended
    request.status = "recommended"
    db.add(request)
    await db.flush()

    await audit_service.emit(
        db,
        event_type="recommendation_generated",
        classification_request_id=request.id,
        previous_state="processing",
        new_state="recommended",
        nop_product_id=request.nop_product_id,
        event_data={
            "engine_version": "v1",
            "candidate_count": len(candidates),
            "top_hs_code": candidates[0].hs_code if candidates else None,
            "top_score": candidates[0].normalized_score if candidates else None,
            "top_confidence": candidates[0].confidence_label if candidates else None,
        },
    )

    logger.info(
        "Recommendations generated for request %s: %d candidates",
        request_id,
        len(candidates),
    )
    return request


async def confirm_selection(
    db: AsyncSession,
    request_id: uuid.UUID,
    payload: ConfirmSelectionRequest,
) -> ProductHsSelection:
    """
    Record the operator's confirmed HS code selection.

    Validates:
      - Request must exist
      - Request must not already be confirmed (no double-confirms)
    Emits: user_accepted or user_overrode audit event.
    """
    request = await _get_request_or_raise(db, request_id)

    if request.status == "confirmed":
        raise ClassificationAlreadyConfirmedError(str(request_id))

    from app.services.hs_service import get_hs_node_by_code
    hs_node = await get_hs_node_by_code(db, payload.selected_hs_code)

    if hs_node is None:
        logger.warning(
            "Confirming HS code %s but node not found in taxonomy — "
            "using fallback UUID. Load taxonomy or this is a test.",
            payload.selected_hs_code,
        )

    selection = ProductHsSelection(
        classification_request_id=request.id,
        hs_node_id=hs_node.id if hs_node else uuid.uuid4(),
        hs_code=payload.selected_hs_code,
        selection_type=payload.selection_type,
        confirmed_by=payload.confirmed_by,
        confirmation_note=payload.confirmation_note,
        accepted_prediction_id=payload.accepted_prediction_id,
        synced_to_nop=False,
    )
    db.add(selection)

    request.status = "confirmed"
    db.add(request)
    await db.flush()

    event_type = (
        "user_accepted"
        if payload.selection_type == "accepted_recommendation"
        else "user_overrode"
    )
    await audit_service.emit(
        db,
        event_type=event_type,
        classification_request_id=request.id,
        actor=payload.confirmed_by,
        actor_type="user",
        previous_state="recommended",
        new_state="confirmed",
        nop_product_id=request.nop_product_id,
        hs_code=payload.selected_hs_code,
        event_data={
            "selection_type": payload.selection_type,
            "accepted_prediction_id": str(payload.accepted_prediction_id)
            if payload.accepted_prediction_id
            else None,
        },
    )

    logger.info(
        "Classification confirmed: request=%s code=%s type=%s",
        request_id, payload.selected_hs_code, payload.selection_type,
    )
    return selection


async def get_audit_trail(
    db: AsyncSession,
    request_id: uuid.UUID,
) -> Tuple[ProductClassificationRequest, List[ClassificationAuditEvent]]:
    """Return the classification request and its full ordered audit trail."""
    request = await _get_request_or_raise(db, request_id)

    stmt = (
        select(ClassificationAuditEvent)
        .where(ClassificationAuditEvent.classification_request_id == request_id)
        .order_by(ClassificationAuditEvent.occurred_at)
    )
    result = await db.execute(stmt)
    events = list(result.scalars().all())
    return request, events


async def get_request_with_predictions(
    db: AsyncSession,
    request_id: uuid.UUID,
) -> ProductClassificationRequest:
    """Load a classification request with its predictions eagerly loaded."""
    stmt = (
        select(ProductClassificationRequest)
        .where(ProductClassificationRequest.id == request_id)
        .options(
            selectinload(ProductClassificationRequest.predictions),
            selectinload(ProductClassificationRequest.selection),
        )
    )
    result = await db.execute(stmt)
    request = result.scalar_one_or_none()
    if request is None:
        raise ClassificationRequestNotFoundError(str(request_id))
    return request


async def get_product_latest_request(
    db: AsyncSession,
    nop_product_id: str,
) -> Optional[ProductClassificationRequest]:
    """
    Return the most recent classification request for a given nopCommerce product ID.

    Returns None if no request exists for this product.
    Loads selection eagerly so the caller can check confirmation state without
    an extra query.
    """
    stmt = (
        select(ProductClassificationRequest)
        .where(ProductClassificationRequest.nop_product_id == nop_product_id)
        .options(
            selectinload(ProductClassificationRequest.predictions),
            selectinload(ProductClassificationRequest.selection),
        )
        .order_by(ProductClassificationRequest.created_at.desc())
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def get_review_queue(
    db: AsyncSession,
    status_filter: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
) -> Tuple[List[ProductClassificationRequest], int]:
    """
    Return a paginated list of classification requests for the review queue.

    status_filter options:
      pending         — request created, not yet recommended
      processing      — engine running (transient)
      recommended     — candidates available, awaiting user action
      confirmed       — user confirmed a code
      failed          — engine error, needs attention
      unconfirmed     — shorthand for pending | processing | recommended | failed
        (anything not yet confirmed)

    Returns (items, total_count).
    """
    base_stmt = select(ProductClassificationRequest).options(
        selectinload(ProductClassificationRequest.predictions),
        selectinload(ProductClassificationRequest.selection),
    )

    if status_filter == "unconfirmed":
        base_stmt = base_stmt.where(
            ProductClassificationRequest.status.in_(
                ["pending", "processing", "recommended", "failed"]
            )
        )
    elif status_filter:
        base_stmt = base_stmt.where(
            ProductClassificationRequest.status == status_filter
        )

    # Count query (no pagination, no eager loads)
    count_stmt = select(
        ProductClassificationRequest.id
    )
    if status_filter == "unconfirmed":
        count_stmt = count_stmt.where(
            ProductClassificationRequest.status.in_(
                ["pending", "processing", "recommended", "failed"]
            )
        )
    elif status_filter:
        count_stmt = count_stmt.where(
            ProductClassificationRequest.status == status_filter
        )

    count_result = await db.execute(count_stmt)
    total_count = len(count_result.all())

    # Paginated results
    offset = (page - 1) * page_size
    paginated_stmt = (
        base_stmt
        .order_by(ProductClassificationRequest.created_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    result = await db.execute(paginated_stmt)
    items = list(result.scalars().all())

    return items, total_count


async def mark_synced_to_nop(
    db: AsyncSession,
    request_id: uuid.UUID,
) -> None:
    """
    Mark a confirmed selection as synced to nopCommerce.

    Called by the nopCommerce plugin (via integration endpoint) after successfully
    writing the HS code to the extension table.
    Emits: synced_to_nop audit event.
    """
    stmt = (
        select(ProductClassificationRequest)
        .where(ProductClassificationRequest.id == request_id)
        .options(selectinload(ProductClassificationRequest.selection))
    )
    result = await db.execute(stmt)
    request = result.scalar_one_or_none()

    if request is None or request.selection is None:
        logger.warning(
            "mark_synced_to_nop called for request %s but no confirmed selection found",
            request_id,
        )
        return

    request.selection.synced_to_nop = True
    request.selection.synced_at = datetime.now(timezone.utc).isoformat()
    db.add(request.selection)
    await db.flush()

    await audit_service.emit(
        db,
        event_type="synced_to_nop",
        classification_request_id=request.id,
        actor_type="nop_plugin",
        nop_product_id=request.nop_product_id,
        hs_code=request.selection.hs_code,
        event_data={"synced_at": request.selection.synced_at},
    )

    logger.info("Selection synced to nopCommerce: request=%s code=%s", request_id, request.selection.hs_code)


# ---------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------

async def _persist_predictions(
    db: AsyncSession,
    request_id: uuid.UUID,
    candidates: List[PredictionCandidate],
) -> None:
    """
    Persist engine output as ProductHsPrediction rows.

    Called inside generate_recommendations after the engine runs.
    Each candidate maps 1:1 to a ProductHsPrediction row.
    """
    for candidate in candidates:
        prediction = ProductHsPrediction(
            classification_request_id=request_id,
            hs_node_id=candidate.hs_node_id,
            hs_code=candidate.hs_code,
            rank=candidate.rank,
            score=candidate.normalized_score,
            confidence_label=candidate.confidence_label,
            method=candidate.method,
            engine_version=candidate.engine_version,
            explanation=candidate.explanation,
            matched_evidence=candidate.matched_evidence,
            is_llm_assisted=candidate.is_llm_assisted,
        )
        db.add(prediction)
    await db.flush()


async def _get_request_or_raise(
    db: AsyncSession, request_id: uuid.UUID
) -> ProductClassificationRequest:
    stmt = select(ProductClassificationRequest).where(
        ProductClassificationRequest.id == request_id
    )
    result = await db.execute(stmt)
    request = result.scalar_one_or_none()
    if request is None:
        raise ClassificationRequestNotFoundError(str(request_id))
    return request

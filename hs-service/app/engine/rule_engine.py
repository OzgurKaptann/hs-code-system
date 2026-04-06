"""
Rule engine — async orchestrator.

The ONLY engine module that touches the database.
All other modules are pure functions called from here.

Pipeline:
  1. Load keywords via TTL cache (DB hit only when cache is stale)
  2. Chapter pre-filter (narrows keyword set before detailed matching)
  3. Normalize product input (field-aware)
  4. Match keywords against product (field-weighted)
  5. Score and rank (dedup + diversity bonus + hard exclusion)
  6. Attach explanations (field breakdown + score decomposition)
  7. Return List[PredictionCandidate]
"""

import logging
from typing import Dict, List, Optional, Tuple
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engine.cache import get_cache
from app.engine.explainer import attach_explanations
from app.engine.matcher import match_all_keywords
from app.engine.models import (
    KeywordRecord,
    PredictionCandidate,
    ProductInput,
    RawCandidate,
)
from app.engine.normalizer import normalize_keyword, normalize_product
from app.engine.prefilter import chapter_scores_for_product, prefilter_by_chapter
from app.engine.scorer import score_and_rank
from app.models.hs_taxonomy import HsKeyword, HsNode

logger = logging.getLogger(__name__)

ENGINE_VERSION = "v1"


# ---------------------------------------------------------------
# Keyword loader (called by cache)
# ---------------------------------------------------------------

async def _load_keywords_from_db(db: AsyncSession) -> List[KeywordRecord]:
    """
    Load all keywords for active HS nodes at level >= 2.

    Pre-normalizes keyword tokens once on load — this cost is amortized
    across all requests that use the cached result.
    """
    stmt = (
        select(
            HsKeyword,
            HsNode.code,
            HsNode.description,
            HsNode.is_active,
        )
        .join(HsNode, HsKeyword.hs_node_id == HsNode.id)
        .where(HsNode.is_active == True)
        .where(HsNode.level >= 2)
    )
    result = await db.execute(stmt)
    rows = result.all()

    keywords: List[KeywordRecord] = []
    for row in rows:
        kw: HsKeyword = row[0]
        hs_code: str = row[1]
        hs_desc: str = row[2]

        normalized_tokens, normalized_phrase = normalize_keyword(kw.keyword)

        keywords.append(
            KeywordRecord(
                id=kw.id,
                hs_node_id=kw.hs_node_id,
                hs_code=hs_code,
                hs_description=hs_desc,
                keyword=kw.keyword,
                keyword_type=kw.keyword_type,
                weight=kw.weight,
                normalized_tokens=normalized_tokens,
                normalized_phrase=normalized_phrase,
                is_hard_exclusion=getattr(kw, "is_hard_exclusion", False),
            )
        )

    logger.debug("Loaded %d keywords from DB", len(keywords))
    return keywords


# ---------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------

async def run(
    product_input: ProductInput,
    db: AsyncSession,
    max_candidates: int = 5,
    min_raw_score: float = 0.3,
) -> List[PredictionCandidate]:
    """
    Run the full deterministic classification pipeline for one product.

    Returns empty list when:
      - Taxonomy is empty or not seeded
      - Product normalizes to zero tokens
      - No keywords matched above threshold
      - All matches disqualified by exclusion rules

    Never raises for empty results — always raises for DB errors.
    """
    # Step 1: Load keywords (from cache or DB)
    cache = get_cache()
    keywords = await cache.get_or_load(db, _load_keywords_from_db)

    if not keywords:
        logger.warning("Rule engine: no keywords in taxonomy — seed the database first.")
        return []

    # Step 2: Normalize product (field-aware)
    normalized = normalize_product(
        product_name=product_input.product_name,
        short_description=product_input.short_description,
        long_description=product_input.long_description,
        product_category=product_input.product_category,
        product_attributes=product_input.product_attributes,
    )

    if not normalized.all_tokens:
        logger.warning(
            "Rule engine: product %r normalized to zero tokens.", product_input.product_name
        )
        return []

    logger.debug(
        "Normalized product %r: %d tokens across %d fields",
        product_input.product_name,
        len(normalized.all_tokens),
        len(normalized.fields),
    )

    # Step 3: Chapter pre-filter (narrows search space)
    chapter_scores = chapter_scores_for_product(normalized, keywords)
    filtered_keywords = prefilter_by_chapter(normalized, keywords, top_k=5, min_signal=0.02)

    logger.debug(
        "Pre-filter: %d → %d keywords (chapters scored: %s)",
        len(keywords),
        len(filtered_keywords),
        list(chapter_scores.items())[:5],
    )

    # Step 4: Match keywords
    matches = match_all_keywords(normalized, filtered_keywords)

    if not matches:
        logger.debug("Rule engine: no keywords matched for %r", product_input.product_name)
        return []

    logger.debug("Matched %d keywords for %r", len(matches), product_input.product_name)

    # Step 5: Build lookup structures
    keyword_records_by_id: Dict[uuid.UUID, KeywordRecord] = {
        kw.id: kw for kw in filtered_keywords
    }
    node_meta: Dict[str, Tuple[str, str]] = {
        str(kw.hs_node_id): (kw.hs_code, kw.hs_description)
        for kw in filtered_keywords
    }

    # Step 6: Score and rank
    candidates = score_and_rank(
        keyword_matches=matches,
        keyword_records_by_id=keyword_records_by_id,
        node_meta=node_meta,
        max_candidates=max_candidates,
        min_raw_score=min_raw_score,
    )

    if not candidates:
        return []

    # Step 7: Build raw candidates map for explainer
    raw_map = _rebuild_raw_candidates_map(matches, keyword_records_by_id)

    # Step 8: Attach explanations with score breakdown
    candidates = attach_explanations(
        candidates=candidates,
        raw_candidates_by_node_id=raw_map,
        product_name=product_input.product_name,
    )

    logger.info(
        "Engine result: %d candidates for %r (top: %s, score: %.3f, confidence: %s)",
        len(candidates),
        product_input.product_name,
        candidates[0].hs_code if candidates else "none",
        candidates[0].raw_score if candidates else 0.0,
        candidates[0].confidence_label if candidates else "n/a",
    )

    return candidates


# ---------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------

def _rebuild_raw_candidates_map(
    matches: List,
    keyword_records_by_id: Dict,
) -> Dict[str, RawCandidate]:
    """
    Re-aggregate matches into RawCandidate objects for the explainer.

    This is separate from scorer._build_raw_candidates() because the scorer
    already deduplicates and discards matches. The explainer gets its own
    full reconstruction so it has all the original match detail.
    """
    raw_map: Dict[str, RawCandidate] = {}

    for match in matches:
        kw = keyword_records_by_id.get(match.keyword_id)
        if kw is None:
            continue
        node_key = str(kw.hs_node_id)
        if node_key not in raw_map:
            raw_map[node_key] = RawCandidate(
                hs_node_id=kw.hs_node_id,
                hs_code=kw.hs_code,
                hs_description=kw.hs_description,
            )
        raw_map[node_key].add_match(match)

    # Set final_score on the raw candidates so rank context can reference it
    for raw in raw_map.values():
        if not raw.is_disqualified:
            from app.engine.scorer import _compute_diversity_bonus
            raw.diversity_bonus = _compute_diversity_bonus(raw)
            raw.final_score = raw.net_score * raw.diversity_bonus

    return raw_map

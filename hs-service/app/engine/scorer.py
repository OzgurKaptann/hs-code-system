"""
Scorer and ranker — with deduplication and diversity bonus.

Pure functions — no I/O, no DB, no state.

Scoring pipeline:
  1. Deduplicate matches (per node × keyword text — keep highest score only)
  2. Aggregate per hs_node into RawCandidate
  3. Hard exclusion check — immediately disqualify flagged candidates
  4. Apply diversity bonus (reward breadth of keyword coverage)
  5. Discard candidates below MIN_RAW_SCORE
  6. Normalize final scores to [0, 1] relative to best candidate
  7. Assign confidence labels
  8. Rank and return top MAX_CANDIDATES

Deduplication prevents score inflation when the same keyword text
appears multiple times in the seed data (e.g., "bottle" as primary
AND "bottle" as synonym for the same node).

Diversity bonus rewards candidates where multiple DISTINCT keywords
matched, rather than the same keyword matched many times.
"""

from collections import defaultdict
from typing import Dict, List, Tuple

from app.engine.models import (
    KeywordMatch,
    KeywordRecord,
    PredictionCandidate,
    RawCandidate,
)

ENGINE_VERSION = "v1"

# Minimum final_score (after diversity bonus) to appear in results.
MIN_RAW_SCORE: float = 0.3

# Diversity bonus per distinct keyword beyond the first.
# 1 kw=1.00, 2=1.06, 3=1.12, 4=1.18, 5=1.24, 6+=1.30 (capped)
_DIVERSITY_STEP: float = 0.06
_DIVERSITY_CAP: int = 5   # max 5 additional keywords counted


def _deduplicate_matches(
    keyword_matches: List[KeywordMatch],
    keyword_records_by_id: Dict,
) -> List[KeywordMatch]:
    """
    Per (hs_node_id, keyword_text) keep only the highest-scoring match.

    Prevents score inflation when the same keyword text exists as both
    "primary" and "synonym" for the same node, or appears in multiple
    fields and both matches slipped through.
    """
    # key: (node_id_str, normalized_kw_text) → best KeywordMatch
    seen: Dict[Tuple[str, str], KeywordMatch] = {}

    for match in keyword_matches:
        kw = keyword_records_by_id.get(match.keyword_id)
        if kw is None:
            continue

        dedup_key = (str(kw.hs_node_id), match.keyword.lower().strip())

        if dedup_key not in seen or match.match_score > seen[dedup_key].match_score:
            seen[dedup_key] = match

    return list(seen.values())


def _compute_diversity_bonus(candidate: RawCandidate) -> float:
    """
    Multiplier based on number of distinct positive keywords matched.

    Returns a multiplier >= 1.0. Applied to net_score to get final_score.
    """
    distinct = candidate.distinct_positive_keyword_count()
    extra = min(max(distinct - 1, 0), _DIVERSITY_CAP)
    return 1.0 + extra * _DIVERSITY_STEP


def _build_raw_candidates(
    keyword_matches: List[KeywordMatch],
    keyword_records_by_id: Dict,
    node_meta: Dict,
) -> Dict[str, RawCandidate]:
    """
    Aggregate deduplicated keyword matches into per-node RawCandidates.
    """
    candidates: Dict[str, RawCandidate] = {}

    for match in keyword_matches:
        kw = keyword_records_by_id.get(match.keyword_id)
        if kw is None:
            continue

        node_key = str(kw.hs_node_id)

        if node_key not in candidates:
            hs_code, hs_desc = node_meta.get(
                node_key, (kw.hs_code, kw.hs_description)
            )
            candidates[node_key] = RawCandidate(
                hs_node_id=kw.hs_node_id,
                hs_code=hs_code,
                hs_description=hs_desc,
            )

        candidates[node_key].add_match(match)

    return candidates


def score_and_rank(
    keyword_matches: List[KeywordMatch],
    keyword_records_by_id: Dict,
    node_meta: Dict,
    max_candidates: int = 5,
    min_raw_score: float = MIN_RAW_SCORE,
) -> List[PredictionCandidate]:
    """
    Deduplicate → aggregate → hard-exclusion filter → diversity bonus
    → threshold filter → normalize → rank → return top N.
    """
    if not keyword_matches:
        return []

    # Step 1: deduplicate
    deduped = _deduplicate_matches(keyword_matches, keyword_records_by_id)

    # Step 2: aggregate per node
    raw_candidates = _build_raw_candidates(deduped, keyword_records_by_id, node_meta)

    # Step 3: apply diversity bonus, set final_score, filter
    eligible: List[RawCandidate] = []
    for candidate in raw_candidates.values():
        # Hard exclusion or net_score <= 0 → discard immediately
        if candidate.is_disqualified:
            continue

        # Compute diversity bonus and final_score
        candidate.diversity_bonus = _compute_diversity_bonus(candidate)
        candidate.final_score = candidate.net_score * candidate.diversity_bonus

        if candidate.final_score >= min_raw_score:
            eligible.append(candidate)

    if not eligible:
        return []

    # Step 4: rank by final_score descending
    eligible.sort(key=lambda c: c.final_score, reverse=True)
    top = eligible[:max_candidates]

    # Step 5: normalize relative to best
    best = top[0].final_score
    if best <= 0:
        return []

    results: List[PredictionCandidate] = []
    for rank, raw in enumerate(top, start=1):
        normalized = raw.final_score / best
        confidence = _confidence_label(normalized)

        results.append(
            PredictionCandidate(
                hs_node_id=raw.hs_node_id,
                hs_code=raw.hs_code,
                hs_description=raw.hs_description,
                rank=rank,
                raw_score=round(raw.final_score, 4),
                normalized_score=round(normalized, 4),
                confidence_label=confidence,
                method="keyword_match",
                engine_version=ENGINE_VERSION,
                explanation="",
                matched_evidence={},
                is_llm_assisted=False,
            )
        )

    return results


def _confidence_label(normalized_score: float) -> str:
    """
    Confidence thresholds — deliberately conservative.
    high   >= 0.75 : multiple primary keywords fired, strong field match
    medium >= 0.45 : some relevant keywords matched
    low    >= 0.0  : weak match, operator should verify
    """
    if normalized_score >= 0.75:
        return "high"
    elif normalized_score >= 0.45:
        return "medium"
    else:
        return "low"

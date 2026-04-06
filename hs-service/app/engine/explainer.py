"""
Explanation generator — with field breakdown and score decomposition.

Pure functions — no I/O, no DB, no state.

Builds:
  1. Human-readable explanation string (shown in nopCommerce UI)
  2. Structured matched_evidence dict (stored as JSONB, used by audit/admin)

The explanation now includes:
  - Which field(s) the match was found in (product name vs description)
  - Per-keyword score contribution
  - Why hard/soft exclusions applied
  - Why this candidate ranked above/below others (via rank_context)
"""

from typing import Any, Dict, List, Optional

from app.engine.models import KeywordMatch, PredictionCandidate, RawCandidate


# ---------------------------------------------------------------
# Human-readable explanation
# ---------------------------------------------------------------

_FIELD_LABELS: Dict[str, str] = {
    "product_name":      "product name",
    "short_description": "short description",
    "long_description":  "long description",
    "category":          "category",
    "attributes":        "product attributes",
}


def _field_label(field_name: str) -> str:
    return _FIELD_LABELS.get(field_name, field_name)


def build_explanation(
    raw_candidate: RawCandidate,
    product_name: str,
    rank: int = 1,
    rank_reason: Optional[str] = None,
) -> str:
    """
    Build a plain-English explanation for one candidate.

    Includes:
      - Which primary terms matched and in which field
      - Synonym matches
      - Exclusion penalties (soft) or why the candidate survived exclusions
      - Match quality (exact phrase vs token set vs partial)
      - Rank context when provided
    """
    positive = [m for m in raw_candidate.matched_keywords if m.keyword_type != "exclusion"]
    primary = [m for m in positive if m.keyword_type == "primary"]
    synonyms = [m for m in positive if m.keyword_type == "synonym"]
    exclusions = [m for m in raw_candidate.matched_keywords if m.keyword_type == "exclusion"]

    parts: List[str] = []

    # Primary keyword matches with field attribution
    if primary:
        by_field: Dict[str, List[str]] = {}
        for m in primary:
            by_field.setdefault(m.field_source, []).append(f'"{m.keyword}"')
        field_parts = [
            f"{', '.join(kws)} (in {_field_label(fn)})"
            for fn, kws in by_field.items()
        ]
        parts.append(f"Matched primary terms: {'; '.join(field_parts)}.")

    # Synonym matches
    if synonyms:
        by_field = {}
        for m in synonyms:
            by_field.setdefault(m.field_source, []).append(f'"{m.keyword}"')
        field_parts = [
            f"{', '.join(kws)} (in {_field_label(fn)})"
            for fn, kws in by_field.items()
        ]
        parts.append(f"Also matched synonyms: {'; '.join(field_parts)}.")

    if not positive:
        parts.append("No primary or synonym keywords matched directly.")

    # Best match quality
    if positive:
        best = max(positive, key=lambda m: m.match_score)
        if best.match_type == "exact_phrase":
            parts.append(f'Best match: exact phrase "{best.keyword}" found in {_field_label(best.field_source)}.')
        elif best.match_type == "token_set":
            parts.append(f'Best match: all tokens of "{best.keyword}" present in {_field_label(best.field_source)}.')
        else:
            parts.append(f'Best match: partial token overlap for "{best.keyword}" in {_field_label(best.field_source)}.')

    # Diversity: note if multiple distinct keywords contributed
    distinct_count = raw_candidate.distinct_positive_keyword_count()
    if distinct_count > 1:
        parts.append(f"Score boosted: {distinct_count} distinct keyword signals matched.")

    # Exclusion notes
    if exclusions:
        soft_excl = [m for m in exclusions if not m.is_hard_exclusion]
        if soft_excl:
            kw_list = ", ".join(f'"{m.keyword}"' for m in soft_excl)
            parts.append(
                f"Soft exclusion penalty applied for: {kw_list} "
                f"(−{raw_candidate.exclusion_score:.2f} score reduction). "
                f"Candidate survived because positive score was higher."
            )
    else:
        parts.append("No exclusion terms triggered.")

    # Rank context
    if rank_reason:
        parts.append(rank_reason)

    return " ".join(parts)


# ---------------------------------------------------------------
# Structured evidence (JSONB)
# ---------------------------------------------------------------

def build_matched_evidence(
    raw_candidate: RawCandidate,
    all_candidates: Optional[List[RawCandidate]] = None,
) -> Dict[str, Any]:
    """
    Build a structured matched_evidence dict for JSONB storage.

    Includes:
      - Per-keyword match detail with field source and score contribution
      - Score decomposition (positive, exclusion, diversity bonus, final)
      - Ranking context: brief summary of why this candidate ranked where it did
    """
    positive_matches = [
        {
            "keyword": m.keyword,
            "keyword_type": m.keyword_type,
            "match_type": m.match_type,
            "field_source": m.field_source,
            "field_weight": round(m.field_weight, 2),
            "matched_tokens": m.matched_tokens,
            "score_contribution": round(m.match_score, 4),
        }
        for m in raw_candidate.matched_keywords
        if m.keyword_type != "exclusion"
    ]

    exclusion_matches = [
        {
            "keyword": m.keyword,
            "match_type": m.match_type,
            "field_source": m.field_source,
            "is_hard_exclusion": m.is_hard_exclusion,
            "matched_tokens": m.matched_tokens,
            "score_penalty": round(m.match_score, 4),
        }
        for m in raw_candidate.matched_keywords
        if m.keyword_type == "exclusion"
    ]

    # Field breakdown: which fields contributed how much score
    field_contributions: Dict[str, float] = {}
    for m in raw_candidate.matched_keywords:
        if m.keyword_type != "exclusion":
            field_contributions[m.field_source] = round(
                field_contributions.get(m.field_source, 0.0) + m.match_score, 4
            )

    evidence: Dict[str, Any] = {
        "positive_matches": positive_matches,
        "exclusion_matches": exclusion_matches,
        "score_breakdown": {
            "positive_score": round(raw_candidate.positive_score, 4),
            "exclusion_score": round(raw_candidate.exclusion_score, 4),
            "net_score": round(raw_candidate.net_score, 4),
            "diversity_bonus": round(raw_candidate.diversity_bonus, 4),
            "final_score": round(raw_candidate.final_score, 4),
        },
        "field_contributions": field_contributions,
        "distinct_keywords_matched": raw_candidate.distinct_positive_keyword_count(),
        "total_positive_matches": len(positive_matches),
        "total_exclusions_triggered": len(exclusion_matches),
    }

    return evidence


# ---------------------------------------------------------------
# Rank context generation
# ---------------------------------------------------------------

def _build_rank_context(
    candidate: RawCandidate,
    rank: int,
    all_candidates_sorted: List[RawCandidate],
) -> str:
    """
    Generate a one-sentence explanation of why this candidate has this rank.
    """
    if rank == 1:
        return f"Ranked #1: highest overall score ({candidate.final_score:.2f})."

    if rank <= len(all_candidates_sorted):
        better = all_candidates_sorted[rank - 2]  # the one ranked above
        diff = better.final_score - candidate.final_score
        return (
            f"Ranked #{rank}: score {candidate.final_score:.2f} "
            f"(−{diff:.2f} vs #{rank-1} {better.hs_code})."
        )

    return f"Ranked #{rank} of returned candidates."


# ---------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------

def attach_explanations(
    candidates: List[PredictionCandidate],
    raw_candidates_by_node_id: Dict[str, RawCandidate],
    product_name: str,
) -> List[PredictionCandidate]:
    """
    Mutate each PredictionCandidate in-place to attach explanation + evidence.

    Passes the full sorted raw_candidate list so rank context can be generated.
    """
    sorted_raws: List[RawCandidate] = sorted(
        [r for r in raw_candidates_by_node_id.values() if not r.is_disqualified],
        key=lambda c: c.final_score,
        reverse=True,
    )

    for candidate in candidates:
        raw = raw_candidates_by_node_id.get(str(candidate.hs_node_id))
        if raw is None:
            candidate.explanation = "No explanation available."
            candidate.matched_evidence = {}
            continue

        rank_reason = _build_rank_context(raw, candidate.rank, sorted_raws)

        candidate.explanation = build_explanation(
            raw_candidate=raw,
            product_name=product_name,
            rank=candidate.rank,
            rank_reason=rank_reason,
        )
        candidate.matched_evidence = build_matched_evidence(
            raw_candidate=raw,
            all_candidates=sorted_raws,
        )

    return candidates

"""
Field-aware keyword matcher.

Pure functions — no I/O, no DB, no state.

Key changes from Phase 2:
  - Each keyword is matched against each product field independently
  - The BEST field match wins (highest scoring field, not first found)
  - match_score includes the field weight multiplier
  - Hard exclusions are flagged in the returned KeywordMatch

Matching strategy per field (in priority order):
  1. exact_phrase — keyword phrase is a substring of field.phrase_text
  2. token_set    — all keyword tokens are present in field.tokens
  3. partial      — >=60% of keyword tokens matched (min 2-token keywords)

A keyword is matched at most once per product (best field wins).
"""

from typing import List, Optional

from app.engine.models import (
    KEYWORD_TYPE_MULTIPLIER,
    MATCH_TYPE_MULTIPLIER,
    FieldTokens,
    KeywordMatch,
    KeywordRecord,
    NormalizedProduct,
)


def _compute_match_score(
    weight: float,
    keyword_type: str,
    match_type: str,
    field_weight: float,
) -> float:
    """
    Compute match score incorporating field weight.

    score = kw_weight × kw_type_multiplier × match_type_multiplier × field_weight
    """
    return (
        weight
        * KEYWORD_TYPE_MULTIPLIER.get(keyword_type, 1.0)
        * MATCH_TYPE_MULTIPLIER.get(match_type, 0.5)
        * field_weight
    )


def _try_match_in_field(
    kw_tokens: frozenset,
    kw_phrase: str,
    kw_token_count: int,
    field: FieldTokens,
) -> Optional[str]:
    """
    Try all three match strategies against a single product field.

    Returns the match_type string if matched, None otherwise.
    Strategy order: exact_phrase → token_set → partial.
    """
    # Strategy 1: exact phrase
    if kw_phrase in field.phrase_text:
        return "exact_phrase"

    # Strategy 2: token set (all keyword tokens in field tokens)
    if kw_token_count >= 1 and kw_tokens.issubset(field.tokens):
        return "token_set"

    # Strategy 3: partial (>=60% of tokens, only for multi-token keywords)
    if kw_token_count >= 2:
        coverage = len(kw_tokens & field.tokens) / kw_token_count
        if coverage >= 0.60:
            return "partial"

    return None


def match_single_keyword(
    product: NormalizedProduct,
    keyword: KeywordRecord,
) -> Optional[KeywordMatch]:
    """
    Match one keyword against a normalized product across all fields.

    Iterates fields in weight-descending order (already sorted by normalizer).
    Returns the highest-scoring field match, or None if unmatched.

    For a keyword matched in multiple fields:
      - The field with the highest resulting score wins
      - Other field matches are discarded (no double-counting)
    """
    kw_tokens = keyword.normalized_tokens
    kw_phrase = keyword.normalized_phrase
    kw_token_count = len(kw_tokens)

    if kw_token_count == 0:
        return None

    best_match: Optional[KeywordMatch] = None
    best_score: float = 0.0

    for field in product.fields:  # already sorted weight-desc by normalizer
        match_type = _try_match_in_field(kw_tokens, kw_phrase, kw_token_count, field)
        if match_type is None:
            continue

        score = _compute_match_score(
            keyword.weight, keyword.keyword_type, match_type, field.weight
        )

        if score > best_score:
            best_score = score
            best_match = KeywordMatch(
                keyword_id=keyword.id,
                keyword=keyword.keyword,
                keyword_type=keyword.keyword_type,
                weight=keyword.weight,
                match_type=match_type,
                matched_tokens=sorted(kw_tokens & field.tokens or kw_tokens),
                match_score=score,
                field_source=field.field_name,
                field_weight=field.weight,
                is_hard_exclusion=keyword.is_hard_exclusion,
            )

    return best_match


def match_all_keywords(
    product: NormalizedProduct,
    keywords: List[KeywordRecord],
) -> List[KeywordMatch]:
    """
    Match all keywords against a normalized product.

    Exclusion keywords are included in results — the scorer handles them.
    Hard exclusion flags are preserved on the returned KeywordMatch objects.
    """
    matches: List[KeywordMatch] = []

    for keyword in keywords:
        result = match_single_keyword(product, keyword)
        if result is not None:
            matches.append(result)

    return matches

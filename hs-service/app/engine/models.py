"""
Engine dataclasses.

Pure Python — no SQLAlchemy, no Pydantic, no I/O.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
import uuid


# ---------------------------------------------------------------
# Field weight constants
# Match score is multiplied by the field weight of whichever field
# the keyword was found in. A keyword in the product name is worth
# 3× more than the same keyword found only in attributes.
# ---------------------------------------------------------------

FIELD_WEIGHTS: Dict[str, float] = {
    "product_name":      3.0,
    "short_description": 2.0,
    "long_description":  1.5,
    "category":          1.2,
    "attributes":        1.0,
}

# ---------------------------------------------------------------
# Match type multipliers
# Controls how much a match type contributes to the raw score.
# exact_phrase > token_set > partial.
# ---------------------------------------------------------------

MATCH_TYPE_MULTIPLIER: Dict[str, float] = {
    "exact_phrase": 1.0,
    "token_set":    0.85,
    "partial":      0.50,
}

# ---------------------------------------------------------------
# Keyword type multipliers
# primary keywords carry full weight; synonyms are discounted.
# exclusion uses its own score path (subtracted, not added).
# ---------------------------------------------------------------

KEYWORD_TYPE_MULTIPLIER: Dict[str, float] = {
    "primary":   1.0,
    "synonym":   0.80,
    "exclusion": 1.0,   # applied on the negative side in RawCandidate
}

# ---------------------------------------------------------------
# Hard exclusion threshold
# An exclusion keyword with weight >= this triggers IMMEDIATE
# disqualification regardless of positive score.
# Soft exclusions (weight < threshold) only reduce the net score.
# ---------------------------------------------------------------

HARD_EXCLUSION_WEIGHT_THRESHOLD: float = 1.8


# ---------------------------------------------------------------
# Input
# ---------------------------------------------------------------

@dataclass(frozen=True)
class ProductInput:
    """
    Raw product fields received from nopCommerce.
    Passed into the engine once per request; never mutated.

    short_description: maps to the product's ShortDescription in nopCommerce.
    long_description:  maps to the product's FullDescription (HTML stripped).
    """
    product_name: str
    short_description: Optional[str] = None
    long_description: Optional[str] = None
    product_category: Optional[str] = None
    product_attributes: Optional[Dict[str, Any]] = None


# ---------------------------------------------------------------
# Per-field normalization output
# ---------------------------------------------------------------

@dataclass(frozen=True)
class FieldTokens:
    """
    Normalized representation of a single product field.

    field_name:  which field this came from (product_name, short_description, …)
    tokens:      frozenset of individual tokens after stopword removal
    phrase_text: cleaned string used for substring phrase matching
    weight:      field weight from FIELD_WEIGHTS
    """
    field_name: str
    tokens: frozenset   # frozenset[str]
    phrase_text: str
    weight: float


@dataclass(frozen=True)
class NormalizedProduct:
    """
    Output of the normalizer step.

    fields:         one FieldTokens per non-empty product field, ordered by weight desc
    all_tokens:     union of all field token sets (for cross-field token lookups)
    all_phrase_text: concatenated phrase text from all fields
    """
    original_name: str
    fields: tuple           # tuple[FieldTokens, ...]
    all_tokens: frozenset   # frozenset[str]
    all_phrase_text: str

    def get_field(self, name: str) -> Optional[FieldTokens]:
        """Return the FieldTokens for the given field name, or None."""
        for f in self.fields:
            if f.field_name == name:
                return f
        return None


# ---------------------------------------------------------------
# Keyword record (loaded from DB once per run)
# ---------------------------------------------------------------

@dataclass(frozen=True)
class KeywordRecord:
    """
    A single row from hs_keywords, with pre-normalized tokens.

    is_hard_exclusion: True means a match immediately disqualifies
    the candidate regardless of positive score. Only applies when
    keyword_type == "exclusion".
    """
    id: uuid.UUID
    hs_node_id: uuid.UUID
    hs_code: str
    hs_description: str
    keyword: str
    keyword_type: str         # primary | synonym | exclusion
    weight: float
    normalized_tokens: frozenset   # frozenset[str]
    normalized_phrase: str
    is_hard_exclusion: bool = False


# ---------------------------------------------------------------
# Match result (per keyword × product field)
# ---------------------------------------------------------------

@dataclass
class KeywordMatch:
    """
    A confirmed match between a product and one keyword.

    field_source:     which product field the keyword was found in
    field_weight:     the weight of that field (from FIELD_WEIGHTS)
    is_hard_exclusion: True if this match should immediately disqualify the candidate
    """
    keyword_id: uuid.UUID
    keyword: str
    keyword_type: str       # primary | synonym | exclusion
    weight: float
    match_type: str         # exact_phrase | token_set | partial
    matched_tokens: List[str]
    match_score: float      # weight × type × field_weight multipliers combined
    field_source: str       # "product_name" | "short_description" | …
    field_weight: float
    is_hard_exclusion: bool = False


# ---------------------------------------------------------------
# Aggregated candidate (per hs_node, across all keyword matches)
# ---------------------------------------------------------------

@dataclass
class RawCandidate:
    """
    Aggregated match state for a single hs_node.

    hard_exclusion_triggered: at least one hard exclusion matched → always disqualified
    diversity_bonus:          multiplier applied after dedup (set by scorer)
    final_score:              net_score × diversity_bonus (set by scorer)
    """
    hs_node_id: uuid.UUID
    hs_code: str
    hs_description: str
    positive_score: float = 0.0
    exclusion_score: float = 0.0
    matched_keywords: List[KeywordMatch] = field(default_factory=list)
    hard_exclusion_triggered: bool = False
    hard_exclusion_keyword: str = ""
    diversity_bonus: float = 1.0
    final_score: float = 0.0

    @property
    def net_score(self) -> float:
        return self.positive_score - self.exclusion_score

    @property
    def is_disqualified(self) -> bool:
        return self.hard_exclusion_triggered or self.net_score <= 0.0

    def add_match(self, match: KeywordMatch) -> None:
        self.matched_keywords.append(match)
        if match.keyword_type == "exclusion":
            self.exclusion_score += match.match_score
            if match.is_hard_exclusion and not self.hard_exclusion_triggered:
                self.hard_exclusion_triggered = True
                self.hard_exclusion_keyword = match.keyword
        else:
            self.positive_score += match.match_score

    def distinct_positive_keyword_count(self) -> int:
        """Number of distinct keyword texts that contributed positively."""
        return len({
            m.keyword.lower().strip()
            for m in self.matched_keywords
            if m.keyword_type != "exclusion"
        })


# ---------------------------------------------------------------
# Final prediction candidate (engine output)
# ---------------------------------------------------------------

@dataclass
class PredictionCandidate:
    """
    Final, ranked candidate returned by rule_engine.run().
    Persisted as ProductHsPrediction by classification_service.
    """
    hs_node_id: uuid.UUID
    hs_code: str
    hs_description: str
    rank: int
    raw_score: float          # final_score before normalization
    normalized_score: float   # 0.0–1.0 relative to best candidate
    confidence_label: str     # high | medium | low
    method: str               # keyword_match
    engine_version: str
    explanation: str
    matched_evidence: Dict[str, Any]
    is_llm_assisted: bool = False

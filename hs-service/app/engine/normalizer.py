"""
Text normalizer — field-aware.

Pure functions — no I/O, no DB, no state.

Each product field is normalized independently and assigned a weight.
This allows the matcher to reward keywords found in high-signal fields
(product_name) over low-signal fields (attributes).
"""

import re
import unicodedata
from typing import Dict, FrozenSet, List, Optional, Tuple

from app.engine.models import (
    FIELD_WEIGHTS,
    FieldTokens,
    NormalizedProduct,
)


# ---------------------------------------------------------------
# Stopwords
# ---------------------------------------------------------------

_STOPWORDS: FrozenSet[str] = frozenset({
    "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for",
    "of", "with", "by", "from", "is", "are", "was", "were", "be", "been",
    "being", "have", "has", "had", "do", "does", "did", "will", "would",
    "could", "should", "may", "might", "shall", "this", "that", "these",
    "those", "it", "its", "not", "no", "nor", "so", "yet", "both", "either",
    "also", "as", "if", "then", "than", "when", "which", "who", "whom",
    "each", "any", "all", "more", "most", "other", "into", "over", "after",
    "our", "your", "their", "we", "they", "he", "she",
})

_DOMAIN_STOPWORDS: FrozenSet[str] = frozenset({
    "parts", "accessories", "thereof", "whether",
    "suitable", "designed", "used", "type", "kind", "kinds",
    "including", "excluding", "except", "others",
})

ALL_STOPWORDS: FrozenSet[str] = _STOPWORDS | _DOMAIN_STOPWORDS


# ---------------------------------------------------------------
# Low-level text cleaning
# ---------------------------------------------------------------

def _unicode_normalize(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")


def _clean_text(text: str) -> str:
    """
    Lowercase, strip punctuation, keep hyphens/slashes between words.
    """
    text = text.lower()
    text = _unicode_normalize(text)
    text = re.sub(r"[^\w\s\-/]", " ", text)
    text = re.sub(r"(?<!\w)[-/]|[-/](?!\w)", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def tokenize(text: str, remove_stopwords: bool = True) -> List[str]:
    tokens = _clean_text(text).split()
    if remove_stopwords:
        tokens = [t for t in tokens if t not in ALL_STOPWORDS]
    return tokens


def _make_field(field_name: str, raw_text: str) -> FieldTokens:
    """Build a FieldTokens from a raw text string for the given field."""
    phrase = _clean_text(raw_text)
    tokens = frozenset(t for t in phrase.split() if t not in ALL_STOPWORDS)
    return FieldTokens(
        field_name=field_name,
        tokens=tokens,
        phrase_text=phrase,
        weight=FIELD_WEIGHTS[field_name],
    )


def _extract_attribute_text(product_attributes: Dict) -> Optional[str]:
    """
    Flatten attribute dict values into a single string.
    Skips booleans; converts numbers to strings.
    """
    parts = []
    for v in product_attributes.values():
        if isinstance(v, bool):
            pass
        elif isinstance(v, str) and v.strip():
            parts.append(v.strip())
        elif isinstance(v, (int, float)):
            parts.append(str(v))
    return " ".join(parts) if parts else None


# ---------------------------------------------------------------
# Public API
# ---------------------------------------------------------------

def normalize_product(
    product_name: str,
    short_description: Optional[str] = None,
    long_description: Optional[str] = None,
    product_category: Optional[str] = None,
    product_attributes: Optional[Dict] = None,
) -> NormalizedProduct:
    """
    Produce a field-weighted NormalizedProduct.

    Each non-empty field becomes a separate FieldTokens entry.
    Fields are ordered by weight descending so the matcher
    can short-circuit on the highest-signal field first.

    Rules:
      - product_name is mandatory (always present, highest weight)
      - Fields with no tokens after stopword removal are dropped silently
      - Attribute dict values are flattened into a single pseudo-field
    """
    field_defs: List[Tuple[str, str]] = [("product_name", product_name)]

    if short_description and short_description.strip():
        field_defs.append(("short_description", short_description))

    if long_description and long_description.strip():
        field_defs.append(("long_description", long_description))

    if product_category and product_category.strip():
        field_defs.append(("category", product_category))

    if product_attributes:
        attr_text = _extract_attribute_text(product_attributes)
        if attr_text:
            field_defs.append(("attributes", attr_text))

    # Build FieldTokens, skip empty ones
    fields: List[FieldTokens] = []
    for fname, ftext in field_defs:
        ft = _make_field(fname, ftext)
        if ft.tokens:  # Drop fields that reduce to nothing after cleaning
            fields.append(ft)

    # Sort by weight descending — matcher iterates in this order
    fields.sort(key=lambda f: f.weight, reverse=True)

    all_tokens = frozenset().union(*(f.tokens for f in fields)) if fields else frozenset()
    all_phrase_text = " ".join(f.phrase_text for f in fields)

    return NormalizedProduct(
        original_name=product_name,
        fields=tuple(fields),
        all_tokens=all_tokens,
        all_phrase_text=all_phrase_text,
    )


def normalize_keyword(keyword: str) -> Tuple[FrozenSet[str], str]:
    """
    Normalize a keyword string for storage in KeywordRecord.

    Stopwords are NOT removed from keywords — "not elsewhere specified"
    is semantically meaningful in HS context.
    """
    phrase = _clean_text(keyword)
    tokens = frozenset(phrase.split())
    return tokens, phrase

"""
Unit tests for the text normalizer — field-aware version.
"""

import pytest
from app.engine.normalizer import (
    _clean_text,
    normalize_keyword,
    normalize_product,
    tokenize,
    ALL_STOPWORDS,
)
from app.engine.models import FIELD_WEIGHTS, FieldTokens, NormalizedProduct


class TestCleanText:
    def test_lowercases(self):
        assert _clean_text("Stainless Steel Bottle") == "stainless steel bottle"

    def test_removes_punctuation(self):
        result = _clean_text("bottle, mug! tray.")
        assert "," not in result and "!" not in result and "." not in result

    def test_keeps_hyphens_between_words(self):
        result = _clean_text("double-walled vacuum-insulated")
        assert "double-walled" in result

    def test_keeps_numbers_with_units(self):
        result = _clean_text("500ml capacity 18k gold")
        assert "500ml" in result
        assert "18k" in result

    def test_collapses_whitespace(self):
        assert "  " not in _clean_text("steel   bottle   500ml")

    def test_empty_string(self):
        assert _clean_text("") == ""


class TestTokenize:
    def test_basic(self):
        tokens = tokenize("stainless steel water bottle")
        assert "stainless" in tokens
        assert "bottle" in tokens

    def test_removes_stopwords(self):
        tokens = tokenize("a bottle for water")
        assert "a" not in tokens
        assert "for" not in tokens

    def test_keeps_stopwords_when_disabled(self):
        tokens = tokenize("a bottle for water", remove_stopwords=False)
        assert "a" in tokens

    def test_empty_returns_empty(self):
        assert tokenize("") == []


class TestNormalizeProduct:

    # ── Field structure ────────────────────────────────────────────────────

    def test_returns_normalized_product(self):
        result = normalize_product("Stainless Steel Bottle")
        assert isinstance(result, NormalizedProduct)

    def test_product_name_field_always_present(self):
        result = normalize_product("Stainless Steel Bottle")
        name_field = result.get_field("product_name")
        assert name_field is not None
        assert "stainless" in name_field.tokens

    def test_short_description_field_added(self):
        result = normalize_product(
            "Bottle", short_description="Double-wall vacuum insulated"
        )
        assert result.get_field("short_description") is not None
        assert "vacuum" in result.get_field("short_description").tokens

    def test_long_description_field_added(self):
        result = normalize_product(
            "Bottle", long_description="Made from 304 food-grade stainless steel"
        )
        assert result.get_field("long_description") is not None

    def test_category_field_added(self):
        result = normalize_product("Bottle", product_category="Kitchen & Dining")
        assert result.get_field("category") is not None
        assert "kitchen" in result.get_field("category").tokens

    def test_attributes_field_added(self):
        result = normalize_product(
            "Bottle", product_attributes={"material": "stainless steel"}
        )
        attr = result.get_field("attributes")
        assert attr is not None
        assert "stainless" in attr.tokens

    def test_no_empty_fields(self):
        result = normalize_product("Bottle", short_description=None, product_category=None)
        field_names = {f.field_name for f in result.fields}
        assert "short_description" not in field_names
        assert "category" not in field_names

    # ── Field weights ──────────────────────────────────────────────────────

    def test_product_name_has_highest_weight(self):
        result = normalize_product("Bottle", short_description="glass jar")
        name_field = result.get_field("product_name")
        desc_field = result.get_field("short_description")
        assert name_field.weight > desc_field.weight

    def test_field_weights_match_constants(self):
        result = normalize_product(
            "Bottle",
            short_description="insulated",
            product_category="Kitchen",
            product_attributes={"material": "steel"},
        )
        for field in result.fields:
            assert field.weight == FIELD_WEIGHTS[field.field_name]

    def test_fields_sorted_by_weight_descending(self):
        result = normalize_product(
            "Bottle",
            short_description="insulated flask",
            product_category="Kitchen",
            product_attributes={"material": "steel"},
        )
        weights = [f.weight for f in result.fields]
        assert weights == sorted(weights, reverse=True)

    # ── Combined tokens ────────────────────────────────────────────────────

    def test_all_tokens_is_union_of_fields(self):
        result = normalize_product(
            "Stainless Bottle",
            short_description="vacuum insulated",
            product_category="Kitchen",
        )
        expected = frozenset()
        for f in result.fields:
            expected = expected | f.tokens
        assert result.all_tokens == expected

    def test_all_phrase_text_contains_all_fields(self):
        result = normalize_product("Bottle", product_category="Kitchen")
        assert "bottle" in result.all_phrase_text
        assert "kitchen" in result.all_phrase_text

    def test_get_field_returns_none_for_missing(self):
        result = normalize_product("Bottle")
        assert result.get_field("long_description") is None

    # ── Attribute handling ─────────────────────────────────────────────────

    def test_bool_attributes_ignored(self):
        result = normalize_product(
            "Bottle", product_attributes={"bpa_free": True, "insulated": False}
        )
        # No crash, attrs field may or may not exist (depends on string values)
        assert isinstance(result.all_tokens, frozenset)

    def test_numeric_attributes_converted(self):
        result = normalize_product(
            "Bottle", product_attributes={"capacity_ml": 500}
        )
        attr = result.get_field("attributes")
        assert attr is not None
        assert "500" in attr.tokens

    def test_empty_attributes_dict_no_crash(self):
        result = normalize_product("Bottle", product_attributes={})
        assert isinstance(result, NormalizedProduct)

    # ── Immutability ───────────────────────────────────────────────────────

    def test_all_tokens_is_frozenset(self):
        result = normalize_product("Bottle")
        assert isinstance(result.all_tokens, frozenset)

    def test_fields_is_tuple(self):
        result = normalize_product("Bottle")
        assert isinstance(result.fields, tuple)


class TestNormalizeKeyword:
    def test_basic(self):
        tokens, phrase = normalize_keyword("stainless steel")
        assert "stainless" in tokens
        assert phrase == "stainless steel"

    def test_single_token(self):
        tokens, phrase = normalize_keyword("smartphone")
        assert tokens == frozenset({"smartphone"})

    def test_lowercased(self):
        tokens, _ = normalize_keyword("Stainless Steel")
        assert "stainless" in tokens

    def test_empty(self):
        tokens, phrase = normalize_keyword("")
        assert tokens == frozenset()
        assert phrase == ""

    def test_returns_frozenset_and_str(self):
        tokens, phrase = normalize_keyword("stainless steel bottle")
        assert isinstance(tokens, frozenset)
        assert isinstance(phrase, str)

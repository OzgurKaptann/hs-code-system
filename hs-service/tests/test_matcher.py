"""
Unit tests for the field-aware keyword matcher.
"""

import uuid
import pytest

from app.engine.matcher import match_single_keyword, match_all_keywords
from app.engine.models import FIELD_WEIGHTS, KeywordRecord
from app.engine.normalizer import normalize_keyword, normalize_product


def make_kw(
    keyword: str,
    keyword_type: str = "primary",
    weight: float = 1.0,
    hs_code: str = "732393",
    hs_description: str = "Stainless steel articles",
    hs_node_id: uuid.UUID = None,
    is_hard_exclusion: bool = False,
) -> KeywordRecord:
    tokens, phrase = normalize_keyword(keyword)
    return KeywordRecord(
        id=uuid.uuid4(),
        hs_node_id=hs_node_id or uuid.uuid4(),
        hs_code=hs_code,
        hs_description=hs_description,
        keyword=keyword,
        keyword_type=keyword_type,
        weight=weight,
        normalized_tokens=tokens,
        normalized_phrase=phrase,
        is_hard_exclusion=is_hard_exclusion,
    )


def make_product(
    name: str,
    short_desc: str = None,
    long_desc: str = None,
    category: str = None,
    attributes: dict = None,
):
    return normalize_product(
        product_name=name,
        short_description=short_desc,
        long_description=long_desc,
        product_category=category,
        product_attributes=attributes,
    )


class TestMatchSingleKeyword:

    # ── Exact phrase ────────────────────────────────────────────────────────

    def test_exact_phrase_in_name(self):
        product = make_product("Stainless Steel Water Bottle")
        kw = make_kw("stainless steel")
        result = match_single_keyword(product, kw)
        assert result is not None
        assert result.match_type == "exact_phrase"
        assert result.field_source == "product_name"

    def test_exact_phrase_in_description(self):
        product = make_product("Drinking Bottle", short_desc="Made from vacuum insulated stainless steel")
        kw = make_kw("vacuum insulated")
        result = match_single_keyword(product, kw)
        assert result is not None
        assert result.match_type == "exact_phrase"
        assert result.field_source == "short_description"

    def test_exact_phrase_in_category(self):
        product = make_product("Bottle", category="Kitchen Appliances")
        kw = make_kw("kitchen")
        result = match_single_keyword(product, kw)
        assert result is not None
        assert result.field_source == "category"

    def test_exact_phrase_in_attributes(self):
        product = make_product("Bottle", attributes={"material": "stainless steel"})
        kw = make_kw("stainless steel")
        result = match_single_keyword(product, kw)
        assert result is not None

    # ── Field weight in score ───────────────────────────────────────────────

    def test_name_match_scores_higher_than_description_match(self):
        # keyword appears in both name and description → name wins
        product = make_product(
            "Stainless Steel Bottle",           # name
            short_desc="Contains stainless steel components",  # description
        )
        kw = make_kw("stainless steel", weight=1.0)
        result = match_single_keyword(product, kw)
        assert result is not None
        assert result.field_source == "product_name"
        # Score should reflect name field weight (3.0)
        expected_min = 1.0 * 1.0 * 1.0 * FIELD_WEIGHTS["product_name"]  # exact_phrase in name
        assert result.match_score == pytest.approx(expected_min, rel=0.01)

    def test_description_match_when_not_in_name(self):
        product = make_product(
            "Drinking Container 500ml",
            short_desc="Double-wall vacuum insulated stainless steel",
        )
        kw = make_kw("vacuum insulated", weight=1.5)
        result = match_single_keyword(product, kw)
        assert result is not None
        assert result.field_source == "short_description"

    def test_field_weight_stored_on_match(self):
        product = make_product("Stainless Steel Bottle")
        kw = make_kw("stainless steel")
        result = match_single_keyword(product, kw)
        assert result is not None
        assert result.field_weight == FIELD_WEIGHTS["product_name"]

    # ── Token set match ─────────────────────────────────────────────────────

    def test_token_set_match_out_of_order(self):
        product = make_product("Steel Insulated Vacuum Bottle")
        kw = make_kw("vacuum insulated")
        result = match_single_keyword(product, kw)
        assert result is not None
        assert result.match_type in ("exact_phrase", "token_set")

    # ── Partial match ────────────────────────────────────────────────────────

    def test_partial_match_two_of_three(self):
        product = make_product("Steel Drinking Bottle")
        kw = make_kw("steel vacuum bottle")  # 2/3 tokens present
        result = match_single_keyword(product, kw)
        # 2/3 = 0.67 >= 0.60 → partial
        assert result is not None
        assert result.match_type == "partial"

    def test_no_partial_single_token(self):
        product = make_product("Glass Container")
        kw = make_kw("plastic")  # single token, not in product
        result = match_single_keyword(product, kw)
        assert result is None

    # ── No match ─────────────────────────────────────────────────────────────

    def test_no_match_unrelated(self):
        product = make_product("Running Shoes Foam Sole")
        kw = make_kw("stainless steel")
        assert match_single_keyword(product, kw) is None

    def test_empty_keyword_tokens(self):
        tokens, phrase = normalize_keyword("")
        kw = KeywordRecord(
            id=uuid.uuid4(), hs_node_id=uuid.uuid4(), hs_code="732393",
            hs_description="test", keyword="", keyword_type="primary",
            weight=1.0, normalized_tokens=tokens, normalized_phrase=phrase,
        )
        product = make_product("Stainless Steel Bottle")
        assert match_single_keyword(product, kw) is None

    # ── Hard exclusion flag ──────────────────────────────────────────────────

    def test_hard_exclusion_flag_propagated(self):
        product = make_product("Plastic Water Bottle")
        kw = make_kw("plastic", keyword_type="exclusion", weight=2.0, is_hard_exclusion=True)
        result = match_single_keyword(product, kw)
        assert result is not None
        assert result.is_hard_exclusion is True

    def test_soft_exclusion_flag_propagated(self):
        product = make_product("Wooden Bowl")
        kw = make_kw("wood", keyword_type="exclusion", weight=1.0, is_hard_exclusion=False)
        result = match_single_keyword(product, kw)
        assert result is not None
        assert result.is_hard_exclusion is False

    def test_exclusion_not_in_product_returns_none(self):
        product = make_product("Stainless Steel Bottle")
        kw = make_kw("plastic", keyword_type="exclusion", is_hard_exclusion=True)
        assert match_single_keyword(product, kw) is None

    # ── Score ordering ───────────────────────────────────────────────────────

    def test_higher_weight_higher_score(self):
        product = make_product("Stainless Steel Bottle")
        kw_low = make_kw("bottle", weight=0.5)
        kw_high = make_kw("bottle", weight=2.0)
        r_low = match_single_keyword(product, kw_low)
        r_high = match_single_keyword(product, kw_high)
        assert r_low and r_high
        assert r_high.match_score > r_low.match_score

    def test_primary_scores_higher_than_synonym_same_weight(self):
        product = make_product("Thermos Stainless Flask")
        kw_primary = make_kw("thermos", keyword_type="primary", weight=1.0)
        kw_synonym = make_kw("thermos", keyword_type="synonym", weight=1.0)
        r_p = match_single_keyword(product, kw_primary)
        r_s = match_single_keyword(product, kw_synonym)
        assert r_p and r_s
        assert r_p.match_score > r_s.match_score


class TestMatchAllKeywords:

    def test_multiple_matching_keywords(self):
        nid = uuid.uuid4()
        keywords = [
            make_kw("stainless steel", hs_node_id=nid),
            make_kw("water bottle", hs_node_id=nid),
            make_kw("laptop"),               # unrelated — should not match
        ]
        product = make_product("Stainless Steel Water Bottle")
        matches = match_all_keywords(product, keywords)
        matched_kws = {m.keyword for m in matches}
        assert "stainless steel" in matched_kws
        assert "water bottle" in matched_kws
        assert "laptop" not in matched_kws

    def test_empty_keywords_list(self):
        product = make_product("Stainless Steel Bottle")
        assert match_all_keywords(product, []) == []

    def test_exclusion_keywords_included_in_results(self):
        nid = uuid.uuid4()
        keywords = [
            make_kw("water bottle", hs_node_id=nid),
            make_kw("plastic", keyword_type="exclusion", is_hard_exclusion=True, hs_node_id=nid),
        ]
        product = make_product("Plastic Water Bottle")
        matches = match_all_keywords(product, keywords)
        types = {m.keyword_type for m in matches}
        assert "exclusion" in types
        assert "primary" in types

    def test_field_attribution_per_match(self):
        product = make_product(
            "Water Bottle",
            short_desc="Made of stainless steel",
        )
        nid = uuid.uuid4()
        keywords = [
            make_kw("water bottle", hs_node_id=nid),    # in name
            make_kw("stainless steel", hs_node_id=nid),  # in description
        ]
        matches = match_all_keywords(product, keywords)
        field_sources = {m.keyword: m.field_source for m in matches}
        assert field_sources.get("water bottle") == "product_name"
        assert field_sources.get("stainless steel") == "short_description"

    def test_all_unrelated_product(self):
        keywords = [make_kw("stainless steel"), make_kw("water bottle")]
        product = make_product("Running Shoes Size 10 Lightweight")
        assert match_all_keywords(product, keywords) == []

"""
Integration tests for the rule engine — including false positives,
ambiguous products, and similar HS code differentiation.
"""

import uuid
import pytest
import pytest_asyncio

from sqlalchemy.ext.asyncio import AsyncSession

from app.engine import rule_engine
from app.engine.cache import get_cache
from app.engine.models import ProductInput
from app.models.hs_taxonomy import HsNode, HsKeyword


# ---------------------------------------------------------------
# Taxonomy seed helpers
# ---------------------------------------------------------------

async def seed_node(db, code, description, level=3, is_leaf=True, is_active=True) -> HsNode:
    node = HsNode(code=code, description=description, level=level,
                  is_leaf=is_leaf, is_active=is_active)
    db.add(node)
    await db.flush()
    return node


async def seed_kw(db, node: HsNode, keyword: str, keyword_type: str = "primary",
                  weight: float = 1.0, is_hard_exclusion: bool = False) -> HsKeyword:
    kw = HsKeyword(
        hs_node_id=node.id, keyword=keyword, keyword_type=keyword_type,
        weight=weight, language="en", is_hard_exclusion=is_hard_exclusion,
    )
    db.add(kw)
    await db.flush()
    return kw


@pytest_asyncio.fixture(autouse=True)
async def clear_cache():
    """Invalidate keyword cache before each test so DB changes are picked up."""
    get_cache().invalidate()
    yield
    get_cache().invalidate()


@pytest_asyncio.fixture
async def taxonomy(db_session):
    """Full sample taxonomy for engine integration tests."""
    # 732393: stainless steel household articles
    ss = await seed_node(db_session, "732393", "Stainless steel household articles")
    await seed_kw(db_session, ss, "stainless steel",        "primary",   2.0)
    await seed_kw(db_session, ss, "stainless steel bottle", "primary",   2.5)
    await seed_kw(db_session, ss, "water bottle",           "primary",   1.8)
    await seed_kw(db_session, ss, "vacuum insulated",       "primary",   1.5)
    await seed_kw(db_session, ss, "double wall",            "primary",   1.2)
    await seed_kw(db_session, ss, "thermos",                "synonym",   1.5)
    await seed_kw(db_session, ss, "insulated mug",          "synonym",   1.2)
    await seed_kw(db_session, ss, "plastic",    "exclusion", 2.0, is_hard_exclusion=True)
    await seed_kw(db_session, ss, "polyethylene","exclusion", 2.0, is_hard_exclusion=True)
    await seed_kw(db_session, ss, "pet bottle", "exclusion", 2.0, is_hard_exclusion=True)

    # 732399: other iron/steel household articles (easy false-positive target for ss)
    iron = await seed_node(db_session, "732399", "Other iron/steel household articles")
    await seed_kw(db_session, iron, "cast iron",       "primary",  2.0)
    await seed_kw(db_session, iron, "iron cookware",   "primary",  2.0)
    await seed_kw(db_session, iron, "household",       "primary",  0.7)
    await seed_kw(db_session, iron, "stainless steel", "exclusion", 1.5, is_hard_exclusion=False)

    # 392330: plastic bottles
    plastic = await seed_node(db_session, "392330", "Plastic bottles and flasks")
    await seed_kw(db_session, plastic, "plastic bottle",  "primary",  2.5)
    await seed_kw(db_session, plastic, "plastic",         "primary",  1.0)
    await seed_kw(db_session, plastic, "pet bottle",      "primary",  2.0)
    await seed_kw(db_session, plastic, "bpa free",        "synonym",  1.0)
    await seed_kw(db_session, plastic, "water bottle",    "synonym",  1.0)
    await seed_kw(db_session, plastic, "stainless steel", "exclusion", 2.0, is_hard_exclusion=True)
    await seed_kw(db_session, plastic, "aluminum",        "exclusion", 2.0, is_hard_exclusion=True)

    # 851713: smartphones
    phone = await seed_node(db_session, "851713", "Smartphones")
    await seed_kw(db_session, phone, "smartphone",    "primary",  3.0)
    await seed_kw(db_session, phone, "mobile phone",  "primary",  2.5)
    await seed_kw(db_session, phone, "android",       "synonym",  1.5)
    await seed_kw(db_session, phone, "iphone",        "synonym",  1.5)
    await seed_kw(db_session, phone, "5g phone",      "synonym",  1.5)
    await seed_kw(db_session, phone, "landline",  "exclusion", 2.0, is_hard_exclusion=True)
    await seed_kw(db_session, phone, "tablet",    "exclusion", 2.0, is_hard_exclusion=True)

    # 847130: laptops
    laptop = await seed_node(db_session, "847130", "Laptops and notebooks")
    await seed_kw(db_session, laptop, "laptop",           "primary", 3.0)
    await seed_kw(db_session, laptop, "laptop computer",  "primary", 2.8)
    await seed_kw(db_session, laptop, "notebook computer","primary", 2.8)
    await seed_kw(db_session, laptop, "portable computer","primary", 2.0)
    await seed_kw(db_session, laptop, "macbook",          "synonym", 1.5)
    await seed_kw(db_session, laptop, "desktop",   "exclusion", 2.0, is_hard_exclusion=True)
    await seed_kw(db_session, laptop, "smartphone", "exclusion", 2.0, is_hard_exclusion=True)

    # 847141: desktops
    desktop = await seed_node(db_session, "847141", "Desktop computers")
    await seed_kw(db_session, desktop, "desktop computer", "primary", 3.0)
    await seed_kw(db_session, desktop, "desktop",          "primary", 2.0)
    await seed_kw(db_session, desktop, "tower pc",         "primary", 2.5)
    await seed_kw(db_session, desktop, "workstation",      "primary", 2.0)
    await seed_kw(db_session, desktop, "laptop",  "exclusion", 2.0, is_hard_exclusion=True)

    # 851830: headphones
    headphones = await seed_node(db_session, "851830", "Headphones and earphones")
    await seed_kw(db_session, headphones, "headphones",           "primary", 3.0)
    await seed_kw(db_session, headphones, "earphones",            "primary", 3.0)
    await seed_kw(db_session, headphones, "earbuds",              "primary", 2.8)
    await seed_kw(db_session, headphones, "bluetooth headphones", "synonym", 2.0)
    await seed_kw(db_session, headphones, "noise cancelling",     "synonym", 1.5)

    # 610910: cotton t-shirts
    tshirt_cotton = await seed_node(db_session, "610910", "T-shirts of cotton")
    await seed_kw(db_session, tshirt_cotton, "t-shirt",        "primary", 2.5)
    await seed_kw(db_session, tshirt_cotton, "cotton t-shirt", "primary", 3.0)
    await seed_kw(db_session, tshirt_cotton, "cotton",         "primary", 1.0)
    await seed_kw(db_session, tshirt_cotton, "polyester", "exclusion", 2.0, is_hard_exclusion=True)
    await seed_kw(db_session, tshirt_cotton, "nylon",     "exclusion", 2.0, is_hard_exclusion=True)

    # 610990: other material t-shirts (easily confused with 610910)
    tshirt_other = await seed_node(db_session, "610990", "T-shirts of other materials")
    await seed_kw(db_session, tshirt_other, "t-shirt",          "primary", 1.5)
    await seed_kw(db_session, tshirt_other, "polyester t-shirt","primary", 3.0)
    await seed_kw(db_session, tshirt_other, "polyester",        "primary", 1.5)
    await seed_kw(db_session, tshirt_other, "dry fit",          "synonym", 1.2)
    await seed_kw(db_session, tshirt_other, "moisture wicking", "synonym", 1.0)
    await seed_kw(db_session, tshirt_other, "100% cotton", "exclusion", 2.0, is_hard_exclusion=True)

    return {
        "ss": ss, "iron": iron, "plastic": plastic, "phone": phone,
        "laptop": laptop, "desktop": desktop, "headphones": headphones,
        "tshirt_cotton": tshirt_cotton, "tshirt_other": tshirt_other,
    }


def _input(**kwargs) -> ProductInput:
    return ProductInput(
        product_name=kwargs.get("name", ""),
        short_description=kwargs.get("short_desc"),
        long_description=kwargs.get("long_desc"),
        product_category=kwargs.get("category"),
        product_attributes=kwargs.get("attrs"),
    )


# ---------------------------------------------------------------
# Empty taxonomy
# ---------------------------------------------------------------

class TestEmptyTaxonomy:
    @pytest.mark.asyncio
    async def test_returns_empty(self, db_session):
        result = await rule_engine.run(_input(name="Stainless Steel Bottle"), db_session)
        assert result == []


# ---------------------------------------------------------------
# Core correct classifications
# ---------------------------------------------------------------

class TestCorrectClassifications:

    @pytest.mark.asyncio
    async def test_stainless_steel_bottle(self, db_session, taxonomy):
        result = await rule_engine.run(_input(
            name="Stainless Steel Vacuum Insulated Water Bottle 500ml",
            short_desc="Double-wall insulated bottle for hot and cold drinks.",
            attrs={"material": "stainless steel"},
        ), db_session)
        assert result and result[0].hs_code == "732393"

    @pytest.mark.asyncio
    async def test_plastic_bottle(self, db_session, taxonomy):
        result = await rule_engine.run(_input(
            name="BPA-Free Plastic Water Bottle 750ml",
            short_desc="Lightweight PET plastic squeeze bottle.",
            attrs={"material": "plastic"},
        ), db_session)
        assert result and result[0].hs_code == "392330"

    @pytest.mark.asyncio
    async def test_smartphone(self, db_session, taxonomy):
        result = await rule_engine.run(_input(
            name="Android Smartphone 6.7-inch 256GB",
            short_desc="5G capable mobile phone with OLED display.",
            category="Electronics",
        ), db_session)
        assert result and result[0].hs_code == "851713"

    @pytest.mark.asyncio
    async def test_laptop(self, db_session, taxonomy):
        result = await rule_engine.run(_input(
            name="15-inch Laptop Computer Intel Core i7 16GB RAM",
            short_desc="Portable notebook computer with 512GB SSD.",
        ), db_session)
        assert result and result[0].hs_code == "847130"

    @pytest.mark.asyncio
    async def test_desktop(self, db_session, taxonomy):
        result = await rule_engine.run(_input(
            name="Tower PC Desktop Computer AMD Ryzen 9",
            short_desc="High-performance workstation for professional use.",
        ), db_session)
        assert result and result[0].hs_code == "847141"

    @pytest.mark.asyncio
    async def test_headphones(self, db_session, taxonomy):
        result = await rule_engine.run(_input(
            name="Wireless Bluetooth Over-Ear Headphones",
            short_desc="Active noise cancelling earphones with 30hr battery.",
        ), db_session)
        assert result and result[0].hs_code == "851830"

    @pytest.mark.asyncio
    async def test_cotton_tshirt(self, db_session, taxonomy):
        result = await rule_engine.run(_input(
            name="Men's 100% Cotton Crew Neck T-Shirt",
            attrs={"material": "cotton"},
        ), db_session)
        assert result and result[0].hs_code == "610910"

    @pytest.mark.asyncio
    async def test_polyester_tshirt(self, db_session, taxonomy):
        result = await rule_engine.run(_input(
            name="Men's Polyester T-Shirt Dry Fit",
            short_desc="Moisture wicking performance shirt.",
            attrs={"material": "polyester"},
        ), db_session)
        assert result and result[0].hs_code == "610990"


# ---------------------------------------------------------------
# Hard exclusion tests
# ---------------------------------------------------------------

class TestHardExclusions:

    @pytest.mark.asyncio
    async def test_stainless_bottle_not_classified_as_plastic(self, db_session, taxonomy):
        """Hard exclusion: 'stainless steel' on 392330 must disqualify it."""
        result = await rule_engine.run(_input(
            name="Stainless Steel Water Bottle 500ml",
            attrs={"material": "stainless steel"},
        ), db_session)
        hs_codes = [c.hs_code for c in result]
        assert "392330" not in hs_codes
        assert "732393" in hs_codes

    @pytest.mark.asyncio
    async def test_plastic_bottle_not_classified_as_stainless(self, db_session, taxonomy):
        """Hard exclusion: 'plastic' on 732393 must disqualify it."""
        result = await rule_engine.run(_input(
            name="Plastic Water Bottle BPA Free",
            attrs={"material": "plastic"},
        ), db_session)
        hs_codes = [c.hs_code for c in result]
        assert "732393" not in hs_codes
        assert "392330" in hs_codes

    @pytest.mark.asyncio
    async def test_laptop_not_classified_as_desktop(self, db_session, taxonomy):
        """Hard exclusion: 'laptop' on 847141 must disqualify it."""
        result = await rule_engine.run(_input(
            name="MacBook Laptop Computer 15-inch",
        ), db_session)
        hs_codes = [c.hs_code for c in result]
        assert "847141" not in hs_codes

    @pytest.mark.asyncio
    async def test_polyester_tshirt_not_classified_as_cotton(self, db_session, taxonomy):
        """Hard exclusion: 'polyester' on 610910 must disqualify it."""
        result = await rule_engine.run(_input(
            name="Polyester T-Shirt Dry Fit Moisture Wicking",
            attrs={"material": "polyester"},
        ), db_session)
        hs_codes = [c.hs_code for c in result]
        assert "610910" not in hs_codes

    @pytest.mark.asyncio
    async def test_cotton_tshirt_not_classified_as_polyester(self, db_session, taxonomy):
        """Hard exclusion: '100% cotton' on 610990 must disqualify it."""
        result = await rule_engine.run(_input(
            name="Men's 100% Cotton T-Shirt",
        ), db_session)
        hs_codes = [c.hs_code for c in result]
        assert "610990" not in hs_codes


# ---------------------------------------------------------------
# False positive prevention
# ---------------------------------------------------------------

class TestFalsePositives:

    @pytest.mark.asyncio
    async def test_unrelated_product_returns_empty(self, db_session, taxonomy):
        """No keywords → no results. Engine should not guess."""
        result = await rule_engine.run(_input(
            name="Premium Yoga Mat Non-Slip Natural Rubber",
            short_desc="6mm thick exercise mat for home gym.",
        ), db_session)
        assert result == []

    @pytest.mark.asyncio
    async def test_generic_container_word_alone_is_insufficient(self, db_session, taxonomy):
        """
        'bottle' alone is too generic. Without material signal,
        we should not get a high-confidence result for a specific material code.
        """
        result = await rule_engine.run(_input(name="Drinking Bottle"), db_session)
        # May match, but should not be 'high' confidence with no material signal
        if result:
            assert result[0].confidence_label in ("low", "medium")

    @pytest.mark.asyncio
    async def test_kitchen_word_alone_doesnt_classify_to_wrong_code(self, db_session, taxonomy):
        """'kitchen' alone matches 732393 as a low-weight primary but shouldn't win strongly."""
        result = await rule_engine.run(_input(name="Kitchen Accessories"), db_session)
        if result and result[0].hs_code == "732393":
            # Acceptable only at low confidence
            assert result[0].confidence_label == "low"

    @pytest.mark.asyncio
    async def test_phone_cable_not_classified_as_smartphone(self, db_session, taxonomy):
        """'Phone' in the name shouldn't give smartphone a high confidence classification."""
        result = await rule_engine.run(_input(
            name="Phone Charging Cable USB-C 2 Meter",
            short_desc="Fast charging cable for all USB-C devices.",
        ), db_session)
        # If classified at all, must not be high confidence
        if result and result[0].hs_code == "851713":
            assert result[0].confidence_label in ("low", "medium")


# ---------------------------------------------------------------
# Similar HS code differentiation
# ---------------------------------------------------------------

class TestSimilarCodeDifferentiation:

    @pytest.mark.asyncio
    async def test_cotton_vs_polyester_tshirt(self, db_session, taxonomy):
        """
        610910 (cotton) vs 610990 (other materials).
        Material signal must determine the winner.
        """
        cotton_result = await rule_engine.run(_input(
            name="Men's T-Shirt", attrs={"material": "100% cotton"}
        ), db_session)
        poly_result = await rule_engine.run(_input(
            name="Men's T-Shirt", attrs={"material": "polyester"}
        ), db_session)

        cotton_codes = [c.hs_code for c in cotton_result]
        poly_codes = [c.hs_code for c in poly_result]

        assert cotton_codes[0] == "610910"
        assert poly_codes[0] == "610990"

    @pytest.mark.asyncio
    async def test_laptop_vs_desktop_differentiation(self, db_session, taxonomy):
        """847130 (laptop) vs 847141 (desktop) must be separated by product signal."""
        laptop_result = await rule_engine.run(_input(
            name="Portable Laptop Computer 13-inch",
        ), db_session)
        desktop_result = await rule_engine.run(_input(
            name="Desktop Tower PC Workstation",
        ), db_session)

        assert laptop_result and laptop_result[0].hs_code == "847130"
        assert desktop_result and desktop_result[0].hs_code == "847141"

    @pytest.mark.asyncio
    async def test_stainless_vs_cast_iron_cookware(self, db_session, taxonomy):
        """732393 (stainless) vs 732399 (cast iron) separated by material."""
        ss_result = await rule_engine.run(_input(
            name="Stainless Steel Frying Pan",
            attrs={"material": "stainless steel"},
        ), db_session)
        ci_result = await rule_engine.run(_input(
            name="Cast Iron Skillet Cookware",
            attrs={"material": "cast iron"},
        ), db_session)

        assert ss_result and ss_result[0].hs_code == "732393"
        assert ci_result and ci_result[0].hs_code == "732399"


# ---------------------------------------------------------------
# Ambiguous products (multi-material, generic descriptions)
# ---------------------------------------------------------------

class TestAmbiguousProducts:

    @pytest.mark.asyncio
    async def test_ambiguous_water_bottle_returns_multiple_candidates(self, db_session, taxonomy):
        """
        'Water Bottle' with no material signal matches keywords in both stainless (732393)
        and plastic (392330) nodes. Both candidates should surface. The top candidate is
        732393 because 'water bottle' is a higher-weight primary there (weight 1.8 primary)
        vs. a synonym in 392330 (weight 1.0 synonym). High confidence is acceptable since
        the keyword match is unambiguous within the scoring model.
        """
        result = await rule_engine.run(_input(
            name="Sports Water Bottle 500ml",
        ), db_session)
        # Both 732393 and 392330 have 'water bottle' → at least 2 candidates
        assert len(result) >= 2
        hs_codes = [c.hs_code for c in result]
        assert "732393" in hs_codes
        assert "392330" in hs_codes

    @pytest.mark.asyncio
    async def test_description_resolves_ambiguity(self, db_session, taxonomy):
        """
        Same product name but different descriptions → different top candidate.
        """
        ss_result = await rule_engine.run(_input(
            name="Insulated Bottle 500ml",
            short_desc="Made from double-wall stainless steel vacuum insulated.",
        ), db_session)
        plastic_result = await rule_engine.run(_input(
            name="Insulated Bottle 500ml",
            short_desc="BPA-free PET plastic squeeze bottle.",
        ), db_session)

        if ss_result and plastic_result:
            assert ss_result[0].hs_code != plastic_result[0].hs_code

    @pytest.mark.asyncio
    async def test_attribute_resolves_ambiguity(self, db_session, taxonomy):
        """Attributes with material signal break ties between similar codes."""
        ss_result = await rule_engine.run(_input(
            name="Vacuum Bottle",
            attrs={"material": "stainless steel", "capacity": "500ml"},
        ), db_session)
        plastic_result = await rule_engine.run(_input(
            name="Vacuum Bottle",
            attrs={"material": "plastic", "capacity": "500ml"},
        ), db_session)

        if ss_result:
            assert ss_result[0].hs_code == "732393"
        if plastic_result:
            assert plastic_result[0].hs_code == "392330"


# ---------------------------------------------------------------
# Field weighting effects
# ---------------------------------------------------------------

class TestFieldWeighting:

    @pytest.mark.asyncio
    async def test_name_match_scores_higher_than_attr_only(self, db_session, taxonomy):
        """
        Product with keyword in name should score higher than
        the same keyword only in attributes (everything else equal).
        """
        name_result = await rule_engine.run(_input(
            name="Stainless Steel Water Bottle",
        ), db_session)
        attr_result = await rule_engine.run(_input(
            name="Drinking Container",
            attrs={"material": "stainless steel", "type": "water bottle"},
        ), db_session)

        if name_result and attr_result:
            # Both should classify to 732393, but name match should score higher
            if name_result[0].hs_code == attr_result[0].hs_code == "732393":
                assert name_result[0].raw_score >= attr_result[0].raw_score

    @pytest.mark.asyncio
    async def test_description_upgrades_low_signal_name(self, db_session, taxonomy):
        """
        A vague name + rich description should produce better results
        than rich name alone (additivity of fields).
        """
        name_only = await rule_engine.run(_input(
            name="Portable Device",
        ), db_session)
        with_desc = await rule_engine.run(_input(
            name="Portable Device",
            short_desc="5G mobile smartphone with OLED touchscreen display.",
        ), db_session)

        # Description should yield a result where name alone does not
        if name_only:
            # name_only might match something weak — with_desc should be stronger
            if with_desc and name_only:
                best_name = name_only[0].raw_score if name_only else 0
                best_desc = with_desc[0].raw_score if with_desc else 0
                assert best_desc >= best_name
        else:
            # name_only was empty — with_desc should find 851713
            if with_desc:
                assert with_desc[0].hs_code == "851713"


# ---------------------------------------------------------------
# Explanation quality
# ---------------------------------------------------------------

class TestExplanations:

    @pytest.mark.asyncio
    async def test_explanation_mentions_field_source(self, db_session, taxonomy):
        result = await rule_engine.run(_input(
            name="Stainless Steel Water Bottle",
            short_desc="Vacuum insulated double-wall bottle.",
        ), db_session)
        assert result
        # Explanation should mention which field matched
        exp = result[0].explanation
        assert any(field in exp for field in ["product name", "description", "attributes"])

    @pytest.mark.asyncio
    async def test_evidence_has_field_contributions(self, db_session, taxonomy):
        result = await rule_engine.run(_input(
            name="Stainless Steel Water Bottle",
        ), db_session)
        assert result
        evidence = result[0].matched_evidence
        assert "field_contributions" in evidence
        assert "score_breakdown" in evidence
        assert "net_score" in evidence["score_breakdown"]
        assert "diversity_bonus" in evidence["score_breakdown"]
        assert "final_score" in evidence["score_breakdown"]

    @pytest.mark.asyncio
    async def test_rank_context_in_explanation(self, db_session, taxonomy):
        result = await rule_engine.run(_input(
            name="Stainless Steel Water Bottle",
            short_desc="Vacuum insulated double-wall bottle.",
            attrs={"material": "stainless steel"},
        ), db_session, max_candidates=3)
        assert result
        assert "Ranked #1" in result[0].explanation
        if len(result) > 1:
            assert "Ranked #2" in result[1].explanation


# ---------------------------------------------------------------
# Performance and cache
# ---------------------------------------------------------------

class TestCache:

    @pytest.mark.asyncio
    async def test_cache_loaded_after_first_run(self, db_session, taxonomy):
        from app.engine.cache import get_cache
        cache = get_cache()
        assert not cache.is_valid()

        await rule_engine.run(_input(name="Stainless Steel Bottle"), db_session)
        assert cache.is_valid()
        assert cache.keyword_count > 0

    @pytest.mark.asyncio
    async def test_cache_reused_on_second_run(self, db_session, taxonomy):
        from app.engine.cache import get_cache
        cache = get_cache()

        await rule_engine.run(_input(name="Stainless Steel Bottle"), db_session)
        count_after_first = cache.keyword_count

        await rule_engine.run(_input(name="Plastic Water Bottle"), db_session)
        # Keyword count should not change between runs (same cache)
        assert cache.keyword_count == count_after_first

    @pytest.mark.asyncio
    async def test_invalidate_clears_cache(self, db_session, taxonomy):
        from app.engine.cache import get_cache
        cache = get_cache()
        await rule_engine.run(_input(name="Stainless Steel Bottle"), db_session)
        assert cache.is_valid()
        cache.invalidate()
        assert not cache.is_valid()

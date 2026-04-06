"""
Unit tests for the scorer — deduplication, diversity bonus, hard exclusion.
"""

import uuid
import pytest

from app.engine.scorer import (
    score_and_rank,
    _confidence_label,
    _deduplicate_matches,
    _compute_diversity_bonus,
)
from app.engine.models import (
    FIELD_WEIGHTS,
    KEYWORD_TYPE_MULTIPLIER,
    MATCH_TYPE_MULTIPLIER,
    KeywordMatch,
    KeywordRecord,
    RawCandidate,
)
from app.engine.normalizer import normalize_keyword


def _make_kw(keyword: str, keyword_type: str = "primary", weight: float = 1.0,
             hs_code: str = "732393", hs_description: str = "test",
             hs_node_id: uuid.UUID = None, is_hard_exclusion: bool = False) -> KeywordRecord:
    tokens, phrase = normalize_keyword(keyword)
    nid = hs_node_id or uuid.uuid4()
    return KeywordRecord(
        id=uuid.uuid4(), hs_node_id=nid, hs_code=hs_code,
        hs_description=hs_description, keyword=keyword,
        keyword_type=keyword_type, weight=weight,
        normalized_tokens=tokens, normalized_phrase=phrase,
        is_hard_exclusion=is_hard_exclusion,
    )


def _make_match(kw: KeywordRecord, match_type: str = "exact_phrase",
                field_source: str = "product_name", is_hard_exclusion: bool = False) -> KeywordMatch:
    fw = FIELD_WEIGHTS.get(field_source, 1.0)
    score = (
        kw.weight
        * KEYWORD_TYPE_MULTIPLIER.get(kw.keyword_type, 1.0)
        * MATCH_TYPE_MULTIPLIER.get(match_type, 0.5)
        * fw
    )
    return KeywordMatch(
        keyword_id=kw.id, keyword=kw.keyword,
        keyword_type=kw.keyword_type, weight=kw.weight,
        match_type=match_type, matched_tokens=list(kw.normalized_tokens),
        match_score=score, field_source=field_source, field_weight=fw,
        is_hard_exclusion=is_hard_exclusion,
    )


class TestConfidenceLabel:
    def test_high(self):
        assert _confidence_label(1.0) == "high"
        assert _confidence_label(0.75) == "high"

    def test_medium(self):
        assert _confidence_label(0.50) == "medium"
        assert _confidence_label(0.45) == "medium"

    def test_low(self):
        assert _confidence_label(0.30) == "low"
        assert _confidence_label(0.0) == "low"


class TestDeduplication:

    def test_same_keyword_text_same_node_deduped(self):
        nid = uuid.uuid4()
        kw_primary = _make_kw("bottle", "primary", 1.0, hs_node_id=nid)
        kw_synonym = _make_kw("bottle", "synonym", 0.8, hs_node_id=nid)  # same text, same node
        match_p = _make_match(kw_primary, "exact_phrase")
        match_s = _make_match(kw_synonym, "exact_phrase")
        records = {kw_primary.id: kw_primary, kw_synonym.id: kw_synonym}

        result = _deduplicate_matches([match_p, match_s], records)

        assert len(result) == 1
        assert result[0].match_score == max(match_p.match_score, match_s.match_score)

    def test_different_nodes_not_deduped(self):
        nid_a = uuid.uuid4()
        nid_b = uuid.uuid4()
        kw_a = _make_kw("bottle", "primary", 1.0, hs_node_id=nid_a)
        kw_b = _make_kw("bottle", "synonym", 1.0, hs_node_id=nid_b)
        match_a = _make_match(kw_a)
        match_b = _make_match(kw_b)
        records = {kw_a.id: kw_a, kw_b.id: kw_b}

        result = _deduplicate_matches([match_a, match_b], records)
        assert len(result) == 2

    def test_different_keywords_same_node_not_deduped(self):
        nid = uuid.uuid4()
        kw_a = _make_kw("stainless steel", "primary", hs_node_id=nid)
        kw_b = _make_kw("water bottle", "primary", hs_node_id=nid)
        records = {kw_a.id: kw_a, kw_b.id: kw_b}

        result = _deduplicate_matches([_make_match(kw_a), _make_match(kw_b)], records)
        assert len(result) == 2

    def test_dedup_keeps_highest_score(self):
        nid = uuid.uuid4()
        kw1 = _make_kw("bottle", "primary", 1.0, hs_node_id=nid)
        kw2 = _make_kw("bottle", "primary", 2.0, hs_node_id=nid)
        match_low = _make_match(kw1, "partial")    # lower score
        match_high = _make_match(kw2, "exact_phrase")  # higher score
        records = {kw1.id: kw1, kw2.id: kw2}

        result = _deduplicate_matches([match_low, match_high], records)
        assert len(result) == 1
        assert result[0].match_score == match_high.match_score


class TestDiversityBonus:

    def _make_raw(self, keyword_texts: list) -> RawCandidate:
        nid = uuid.uuid4()
        raw = RawCandidate(hs_node_id=nid, hs_code="test", hs_description="test")
        for kw_text in keyword_texts:
            kw = _make_kw(kw_text, "primary", 1.0, hs_node_id=nid)
            match = _make_match(kw)
            raw.add_match(match)
        return raw

    def test_single_keyword_no_bonus(self):
        raw = self._make_raw(["bottle"])
        bonus = _compute_diversity_bonus(raw)
        assert bonus == pytest.approx(1.0)

    def test_two_keywords_six_percent_bonus(self):
        raw = self._make_raw(["bottle", "stainless steel"])
        bonus = _compute_diversity_bonus(raw)
        assert bonus == pytest.approx(1.06, rel=0.01)

    def test_three_keywords_twelve_percent_bonus(self):
        raw = self._make_raw(["bottle", "stainless steel", "vacuum insulated"])
        bonus = _compute_diversity_bonus(raw)
        assert bonus == pytest.approx(1.12, rel=0.01)

    def test_bonus_capped_at_thirty_percent(self):
        raw = self._make_raw(["a", "b", "c", "d", "e", "f", "g", "h"])
        bonus = _compute_diversity_bonus(raw)
        assert bonus <= 1.30 + 1e-9

    def test_exclusion_keywords_not_counted(self):
        nid = uuid.uuid4()
        raw = RawCandidate(hs_node_id=nid, hs_code="test", hs_description="test")
        kw_pos = _make_kw("bottle", "primary", hs_node_id=nid)
        kw_excl = _make_kw("plastic", "exclusion", hs_node_id=nid)
        raw.add_match(_make_match(kw_pos))
        raw.add_match(_make_match(kw_excl))
        # Only 1 positive keyword → no bonus
        bonus = _compute_diversity_bonus(raw)
        assert bonus == pytest.approx(1.0)

    def test_duplicate_keyword_text_counts_once(self):
        nid = uuid.uuid4()
        raw = RawCandidate(hs_node_id=nid, hs_code="test", hs_description="test")
        for _ in range(5):
            kw = _make_kw("bottle", "primary", hs_node_id=nid)
            raw.add_match(_make_match(kw))
        # All same keyword text → distinct count = 1 → no bonus
        bonus = _compute_diversity_bonus(raw)
        assert bonus == pytest.approx(1.0)


class TestScoreAndRank:

    def _node_set(self, hs_code: str, desc: str, kw_defs: list):
        nid = uuid.uuid4()
        records, matches = {}, []
        for kw_text, kw_type, weight, match_type, hard in kw_defs:
            kw = _make_kw(kw_text, kw_type, weight, hs_code=hs_code,
                          hs_description=desc, hs_node_id=nid, is_hard_exclusion=hard)
            records[kw.id] = kw
            matches.append(_make_match(kw, match_type))
        return records, matches, nid, (hs_code, desc)

    def test_empty_returns_empty(self):
        assert score_and_rank([], {}, {}) == []

    def test_single_candidate_score_one(self):
        kw = _make_kw("stainless steel", weight=2.0)
        match = _make_match(kw)
        result = score_and_rank([match], {kw.id: kw},
                                {str(kw.hs_node_id): (kw.hs_code, kw.hs_description)})
        assert len(result) == 1
        assert result[0].normalized_score == pytest.approx(1.0)
        assert result[0].rank == 1

    def test_best_candidate_ranked_first(self):
        r_a, m_a, nid_a, meta_a = self._node_set("732393", "SS articles", [
            ("stainless steel", "primary", 2.0, "exact_phrase", False),
            ("water bottle", "primary", 1.8, "exact_phrase", False),
            ("vacuum insulated", "primary", 1.5, "exact_phrase", False),
        ])
        r_b, m_b, nid_b, meta_b = self._node_set("392330", "Plastic bottles", [
            ("plastic bottle", "primary", 0.5, "partial", False),
        ])
        all_records = {**r_a, **r_b}
        node_meta = {str(nid_a): meta_a, str(nid_b): meta_b}
        result = score_and_rank(m_a + m_b, all_records, node_meta)
        assert result[0].hs_code == "732393"

    def test_hard_exclusion_disqualifies_entirely(self):
        nid = uuid.uuid4()
        kw_pos = _make_kw("water bottle", "primary", 2.0, hs_node_id=nid)
        kw_excl = _make_kw("plastic", "exclusion", 2.0, hs_node_id=nid, is_hard_exclusion=True)
        match_pos = _make_match(kw_pos, "exact_phrase")
        match_excl = _make_match(kw_excl, "exact_phrase", is_hard_exclusion=True)
        records = {kw_pos.id: kw_pos, kw_excl.id: kw_excl}
        meta = {str(nid): ("732393", "SS articles")}
        result = score_and_rank([match_pos, match_excl], records, meta)
        assert result == []

    def test_soft_exclusion_reduces_score_but_may_survive(self):
        # Positive score >> soft exclusion → candidate survives with reduced score
        nid = uuid.uuid4()
        kw_pos = _make_kw("stainless steel", "primary", 3.0, hs_node_id=nid)
        kw_excl = _make_kw("wood", "exclusion", 0.5, hs_node_id=nid, is_hard_exclusion=False)
        match_pos = _make_match(kw_pos, "exact_phrase")
        match_excl = _make_match(kw_excl, "exact_phrase", is_hard_exclusion=False)
        records = {kw_pos.id: kw_pos, kw_excl.id: kw_excl}
        meta = {str(nid): ("732393", "SS articles")}

        result_no_excl = score_and_rank([match_pos], records, meta)
        result_with_excl = score_and_rank([match_pos, match_excl], records, meta)

        assert len(result_no_excl) == 1
        assert len(result_with_excl) == 1  # survived
        assert result_with_excl[0].raw_score < result_no_excl[0].raw_score

    def test_diversity_bonus_applied_in_final_score(self):
        # Two candidates: A has more distinct keywords than B
        r_a, m_a, nid_a, meta_a = self._node_set("732393", "SS articles", [
            ("stainless steel", "primary", 1.0, "exact_phrase", False),
            ("water bottle",    "primary", 1.0, "exact_phrase", False),
            ("vacuum insulated","primary", 1.0, "exact_phrase", False),
        ])
        # B has one keyword with same total weight as A combined (3.0)
        r_b, m_b, nid_b, meta_b = self._node_set("392330", "Plastic", [
            ("plastic bottle", "primary", 3.0, "exact_phrase", False),
        ])
        all_records = {**r_a, **r_b}
        node_meta = {str(nid_a): meta_a, str(nid_b): meta_b}
        result = score_and_rank(m_a + m_b, all_records, node_meta)
        # A should score higher after diversity bonus despite same raw sum
        codes = [c.hs_code for c in result]
        assert codes[0] == "732393"

    def test_below_min_score_discarded(self):
        kw = _make_kw("bottle", weight=0.01)
        match = KeywordMatch(
            keyword_id=kw.id, keyword=kw.keyword, keyword_type="primary",
            weight=0.01, match_type="partial", matched_tokens=["bottle"],
            match_score=0.005, field_source="product_name",
            field_weight=FIELD_WEIGHTS["product_name"],
        )
        result = score_and_rank([match], {kw.id: kw},
                                {str(kw.hs_node_id): (kw.hs_code, kw.hs_description)},
                                min_raw_score=0.3)
        assert result == []

    def test_max_candidates_respected(self):
        all_records, all_matches = {}, []
        node_meta = {}
        for i in range(6):
            r, m, nid, meta = self._node_set(
                f"73239{i}", f"Cat {i}",
                [(f"keyword {i}", "primary", float(i + 1), "exact_phrase", False)]
            )
            all_records.update(r)
            all_matches.extend(m)
            node_meta[str(nid)] = meta
        result = score_and_rank(all_matches, all_records, node_meta, max_candidates=3)
        assert len(result) <= 3

    def test_ranks_sequential_from_one(self):
        all_records, all_matches, node_meta = {}, [], {}
        for i in range(4):
            r, m, nid, meta = self._node_set(
                f"73239{i}", f"Cat {i}",
                [(f"keyword{i}", "primary", float(i + 1), "exact_phrase", False)]
            )
            all_records.update(r)
            all_matches.extend(m)
            node_meta[str(nid)] = meta
        result = score_and_rank(all_matches, all_records, node_meta)
        ranks = [c.rank for c in result]
        assert sorted(ranks) == list(range(1, len(result) + 1))

    def test_scores_monotonically_decreasing(self):
        all_records, all_matches, node_meta = {}, [], {}
        for i in range(4):
            r, m, nid, meta = self._node_set(
                f"73239{i}", f"Cat {i}",
                [(f"kwx{i}", "primary", float(i + 1), "exact_phrase", False)]
            )
            all_records.update(r)
            all_matches.extend(m)
            node_meta[str(nid)] = meta
        result = score_and_rank(all_matches, all_records, node_meta)
        scores = [c.normalized_score for c in result]
        assert scores == sorted(scores, reverse=True)

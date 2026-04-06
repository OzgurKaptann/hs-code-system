"""
Chapter-level pre-filter.

Pure functions — no I/O, no DB, no state.

Purpose:
  Before running full keyword matching against all nodes, narrow the
  search space to the chapters most likely to contain the right answer.

  A taxonomy with 5,000 leaf nodes and 50,000 keywords can still run
  in milliseconds locally, but the pre-filter makes the engine more
  precise by discarding irrelevant chapters before detailed matching.

Strategy:
  1. Group all keywords by their HS chapter code (first 2 digits)
  2. Build a vocabulary per chapter: union of all keyword tokens in that chapter
  3. Score each chapter by token overlap with the product
  4. Select top-K chapters that meet minimum signal threshold
  5. Return only keywords belonging to those chapters

Safety valves (never filter when uncertain):
  - If no chapter clears the min_signal threshold → return all keywords unfiltered
  - If filter would remove >80% of keywords → return all keywords unfiltered
  - Chapter count after filter must be >= 1

The pre-filter does NOT change the final result — it only changes
which keywords participate in detailed matching. If the filter is
wrong, the safety valves ensure the engine falls back to full search.
"""

from collections import defaultdict
from typing import Dict, List, Set

from app.engine.models import KeywordRecord, NormalizedProduct


def _chapter_code(hs_code: str) -> str:
    """
    Extract 2-digit chapter from an HS code.

    Examples:
      "732393" → "73"
      "392330" → "39"
      "851713" → "85"
      "610910" → "61"
    """
    return hs_code[:2]


def prefilter_by_chapter(
    product: NormalizedProduct,
    keywords: List[KeywordRecord],
    top_k: int = 5,
    min_signal: float = 0.02,
) -> List[KeywordRecord]:
    """
    Return the subset of keywords from the top-K most relevant chapters.

    Parameters:
      top_k       — max chapters to include in the filtered set
      min_signal  — minimum chapter score (overlap / vocab_size) to be eligible

    Returns full keyword list unchanged if pre-filter is uncertain.
    """
    if not keywords or not product.all_tokens:
        return keywords

    # Build per-chapter token vocabulary
    chapter_vocab: Dict[str, Set[str]] = defaultdict(set)
    for kw in keywords:
        ch = _chapter_code(kw.hs_code)
        chapter_vocab[ch].update(kw.normalized_tokens)

    if not chapter_vocab:
        return keywords

    # Score each chapter: fraction of chapter vocab matched by product tokens
    chapter_scores: Dict[str, float] = {}
    for ch, vocab in chapter_vocab.items():
        overlap = len(product.all_tokens & vocab)
        if overlap > 0:
            chapter_scores[ch] = overlap / max(len(vocab), 1)

    # No chapter found any signal — cannot filter safely
    if not chapter_scores:
        return keywords

    # Select top-K chapters above minimum signal
    top_chapters: Set[str] = {
        ch
        for ch, score in sorted(chapter_scores.items(), key=lambda x: x[1], reverse=True)[:top_k]
        if score >= min_signal
    }

    # No eligible chapters — return all
    if not top_chapters:
        return keywords

    # Filter keywords to top chapters
    filtered = [kw for kw in keywords if _chapter_code(kw.hs_code) in top_chapters]

    # Safety valve: if we're removing more than 80% of keywords,
    # the chapter signal is probably unreliable — don't filter
    if len(filtered) < len(keywords) * 0.20:
        return keywords

    return filtered


def chapter_scores_for_product(
    product: NormalizedProduct,
    keywords: List[KeywordRecord],
) -> Dict[str, float]:
    """
    Return scored chapters sorted descending — useful for debugging
    and for exposing pre-filter decisions in matched_evidence.
    """
    chapter_vocab: Dict[str, Set[str]] = defaultdict(set)
    for kw in keywords:
        chapter_vocab[_chapter_code(kw.hs_code)].update(kw.normalized_tokens)

    return dict(
        sorted(
            {
                ch: round(len(product.all_tokens & vocab) / max(len(vocab), 1), 4)
                for ch, vocab in chapter_vocab.items()
                if len(product.all_tokens & vocab) > 0
            }.items(),
            key=lambda x: x[1],
            reverse=True,
        )
    )

"""Dependency-free fuzzy matching for history search (PA01 FR-10, PA04 TC-06).

* Case and accent insensitive in both directions: ``tim thu muc`` finds
  ``Tìm thư mục`` and ``dia`` finds ``đĩa``.
* Every query word must match (AND). A word matches when it is a substring of the
  text, or, for words of 4+ characters, when it is within 1-2 typos of a word of the
  text (transpositions count as one typo).
* Scores rank results: a word-start hit beats a mid-word hit, which beats a typo.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

_WORD_RE: Final = re.compile(r"[a-z0-9]+")

SCORE_WORD_START: Final = 1.0
SCORE_SUBSTRING: Final = 0.9
SCORE_ONE_TYPO: Final = 0.6
SCORE_TWO_TYPOS: Final = 0.5

MIN_TYPO_TOKEN_LENGTH: Final = 4
TWO_TYPOS_FROM_LENGTH: Final = 8


def fold(text: str) -> str:
    """Lower-case, strip accents (including ``đ``) and collapse whitespace."""
    decomposed = unicodedata.normalize("NFD", text.casefold().replace("đ", "d"))
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return " ".join(stripped.split())


def query_tokens(query: str) -> tuple[str, ...]:
    """Folded, whitespace-separated query words; empty for a blank query."""
    return tuple(fold(query).split())


@dataclass(frozen=True)
class Haystack:
    """Pre-folded searchable text of one history entry."""

    text: str
    words: tuple[str, ...]


def make_haystack(*parts: str) -> Haystack:
    folded = fold(" ".join(parts))
    return Haystack(text=folded, words=tuple(_WORD_RE.findall(folded)))


def edit_distance_within(a: str, b: str, limit: int) -> int | None:
    """Optimal-string-alignment distance when it is <= ``limit``, else ``None``."""
    if abs(len(a) - len(b)) > limit:
        return None
    previous2: list[int] = []
    previous = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        current = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            current[j] = min(
                previous[j] + 1, current[j - 1] + 1, previous[j - 1] + cost
            )
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                current[j] = min(current[j], previous2[j - 2] + 1)
        if min(current) > limit:
            return None
        previous2, previous = previous, current
    distance = previous[len(b)]
    return distance if distance <= limit else None


def _typo_limit(token: str) -> int:
    if len(token) < MIN_TYPO_TOKEN_LENGTH:
        return 0
    return 2 if len(token) >= TWO_TYPOS_FROM_LENGTH else 1


def score_token(token: str, hay: Haystack) -> float:
    """0.0 when ``token`` does not match, otherwise a score in (0, 1]."""
    position = hay.text.find(token)
    if position >= 0:
        # Score the strongest occurrence: ``docker`` in ``nodocker docker`` starts a
        # word at its second hit, so it must not be ranked as a mid-word match.
        while position >= 0:
            if position == 0 or not hay.text[position - 1].isalnum():
                return SCORE_WORD_START
            position = hay.text.find(token, position + 1)
        return SCORE_SUBSTRING
    limit = _typo_limit(token)
    if limit == 0:
        return 0.0
    best = 0.0
    for word in hay.words:
        distance = edit_distance_within(token, word, limit)
        if distance is not None:
            best = max(best, SCORE_ONE_TYPO if distance <= 1 else SCORE_TWO_TYPOS)
            if best == SCORE_ONE_TYPO:
                break
    return best


def score(tokens: Sequence[str], hay: Haystack) -> float:
    """Mean token score, or 0.0 unless *every* token matches."""
    if not tokens:
        return 0.0
    total = 0.0
    for token in tokens:
        value = score_token(token, hay)
        if value == 0.0:
            return 0.0
        total += value
    return total / len(tokens)

"""Name matching for parties, accounts and categories (docs/07 §7.2 step 5).

The LLM returns raw `party_text` / `account_text` / `category_text` as they
appear in the user's command. This module resolves them to concrete UUIDs by
matching against the user's stored reference data:

  1. exact (case- and whitespace-insensitive) match → resolved
  2. similarity ≥ MATCH_THRESHOLD → resolved to the single best
  3. several candidates within the candidate band → needs_clarification with a list
  4. no candidate at all:
     - parties: suggest creating a new party (the preview offers it)
     - accounts/categories: needs_clarification asking the user to pick

Similarity uses `difflib.SequenceMatcher` on the normalised name; the threshold
is configurable (default 0.78, decided in docs/07 §7.6.1).
"""

from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Generic, TypeVar

from app.assistant.normalizer import normalize_persian

MATCH_THRESHOLD = 0.78
CANDIDATE_BAND = 0.60  # names at/above this but below MATCH_THRESHOLD are "close"

T = TypeVar("T")


@dataclass(frozen=True)
class NameOption:
    id: str
    name: str
    similarity: float


@dataclass(frozen=True)
class MatchResult(Generic[T]):
    resolved_id: T | None = None
    needs_clarification: bool = False
    options: tuple[NameOption, ...] = ()
    not_found: bool = False
    suggest_create: bool = False  # parties only
    question: str = ""


def _similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, normalize_persian(a), normalize_persian(b)).ratio()


def match_name(query: str, candidates: list[tuple[str, str]], *, suggest_create: bool = False) -> MatchResult:
    """Resolve `query` to one of the `candidates` (list of (id, name) pairs).

    Returns a MatchResult describing what to do next.
    """
    if not query:
        return MatchResult(not_found=True, question="نام را مشخص نکردید.")

    norm_query = normalize_persian(query)

    # 1. exact match (normalized)
    for cid, cname in candidates:
        if normalize_persian(cname) == norm_query:
            return MatchResult(resolved_id=cid)

    # 2+3. similarity-ranked candidates
    scored = sorted(
        (NameOption(id=cid, name=cname, similarity=_similarity(query, cname))
         for cid, cname in candidates),
        key=lambda o: o.similarity,
        reverse=True,
    )

    if not scored:
        # no candidates at all
        if suggest_create:
            return MatchResult(not_found=True, suggest_create=True, question=f"«{query}» پیدا نشد. شخص جدید با این نام بسازم؟")
        return MatchResult(not_found=True, question=f"«{query}» پیدا نشد.")

    best = scored[0]
    if best.similarity >= MATCH_THRESHOLD:
        return MatchResult(resolved_id=best.id)

    # close candidates within the band → clarify
    close = tuple(o for o in scored if o.similarity >= CANDIDATE_BAND)
    if len(close) >= 1:
        if suggest_create:
            # for parties, include "new party" as a clarification option
            options_str = " یا ".join(f"«{o.name}»" for o in close[:5])
            question = f"کدام منظورتان بود؟ {options_str} یا شخص جدید «{query}»؟"
        else:
            options_str = " یا ".join(f"«{o.name}»" for o in close[:5])
            question = f"کدام منظورتان بود؟ {options_str}"
        return MatchResult(needs_clarification=True, options=close[:5], suggest_create=suggest_create, question=question)

    # nothing close
    if suggest_create:
        return MatchResult(not_found=True, suggest_create=True, question=f"«{query}» پیدا نشد. شخص جدید با این نام بسازم؟")
    return MatchResult(not_found=True, question=f"«{query}» پیدا نشد.")

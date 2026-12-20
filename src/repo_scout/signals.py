"""Deterministic screening and scoring. Runs before any model is asked, and needs no judgment calls."""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable, Sequence
from datetime import datetime

from .models import Candidate

# SPDX ids of licences that allow redistributing a copy when their terms are kept (licence text,
# copyright notices, and a note of changes). A study copy keeps all three. Repositories with no
# licence, a custom licence ("NOASSERTION") or a source-available licence are left out.
REDISTRIBUTABLE_LICENSES = frozenset(
    {
        "MIT", "MIT-0", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "BSD-3-Clause-Clear", "ISC", "0BSD",
        "Unlicense", "CC0-1.0", "Zlib", "BSL-1.0", "PostgreSQL", "UPL-1.0", "Artistic-2.0",
        "MPL-2.0", "EPL-2.0", "EUPL-1.2",
        "LGPL-2.1", "LGPL-2.1-only", "LGPL-2.1-or-later", "LGPL-3.0", "LGPL-3.0-only", "LGPL-3.0-or-later",
        "GPL-2.0", "GPL-2.0-only", "GPL-2.0-or-later", "GPL-3.0", "GPL-3.0-only", "GPL-3.0-or-later",
        "AGPL-3.0", "AGPL-3.0-only", "AGPL-3.0-or-later",
    }
)

LIST_TOPICS = frozenset(
    {
        "awesome", "awesome-list", "awesome-lists", "curated-list", "list", "lists", "resources",
        "papers", "paper-list", "roadmap", "interview-questions", "cheatsheet", "cheat-sheet",
    }
)
_LIST_NAME = re.compile(r"(^|[-_.])awesome([-_.]|$)", re.IGNORECASE)
_LIST_DESCRIPTION = re.compile(
    r"\b(curated|comprehensive)\s+(list|collection)\b|\ba\s+(list|collection)\s+of\b", re.IGNORECASE
)

# GitHub counts notebook JSON, including stored outputs, as code. That is not code to read.
_NOT_CODE = frozenset({"Jupyter Notebook", "HTML", "CSS", "SCSS", "TeX", "Roff"})


def looks_like_list(candidate: Candidate) -> bool:
    return bool(
        _LIST_NAME.search(candidate.name)
        or LIST_TOPICS.intersection(candidate.topics)
        or _LIST_DESCRIPTION.search(candidate.description)
    )


def reject_reason(
    candidate: Candidate,
    *,
    max_repo_mb: int,
    seen_ids: Iterable[int] = (),
    seen_names: Iterable[str] = (),
) -> str | None:
    """Why this repository is not worth a closer look, or None if it passes."""
    if candidate.id in set(seen_ids) or candidate.full_name.lower() in {name.lower() for name in seen_names}:
        return "already studied"
    if candidate.fork:
        return "fork"
    if candidate.archived:
        return "archived"
    if candidate.is_template:
        return "template repository"
    if candidate.license not in REDISTRIBUTABLE_LICENSES:
        return "no licence that clearly allows a copy"
    if looks_like_list(candidate):
        return "link or resource list"
    if candidate.size_kb > max_repo_mb * 1024:
        return "too large to copy"
    return None


def pre_score(candidate: Candidate, now: datetime) -> float:
    """0 to 1, from public signals only. The weights are a judgment call, kept here in one place:
    momentum (stars per day) 45%, popularity (total stars) 25%, freshness (last push) 30%."""
    momentum = min(1.0, math.log10(1 + candidate.velocity(now)) / math.log10(51))  # 50 stars a day scores 1
    popularity = min(1.0, math.log10(max(candidate.stars, 1)) / 5)  # 100,000 stars scores 1
    idle = candidate.days_since_push(now)
    freshness = 1.0 if idle <= 30 else max(0.0, 1 - (idle - 30) / 335)  # reaches 0 after a year
    return round(0.45 * momentum + 0.25 * popularity + 0.30 * freshness, 4)


def code_bytes(languages: dict[str, int]) -> int:
    """Bytes of source code, leaving out notebooks, markup and styles."""
    return sum(size for name, size in languages.items() if name not in _NOT_CODE)


def size_fit(code: int) -> float:
    """How well the amount of code suits one person studying it. 1.0 between 20 KB and 4 MB.
    Below that it is a snippet; above it the score falls with size and stops at 0.35."""
    if code <= 0:
        return 0.4
    if code < 20_000:
        return 0.4
    if code <= 4_000_000:
        return 1.0
    return round(max(0.35, 1 - 0.5 * math.log10(code / 4_000_000)), 4)


def build_shortlist(
    candidates: Sequence[Candidate],
    score: Callable[[Candidate], float],
    skill_order: Sequence[str],
    size: int,
) -> list[Candidate]:
    """Pick `size` candidates by taking turns across skills, so no single area fills the list.

    Each skill in `skill_order` contributes its best remaining candidate per round. Candidates
    found only by the trend radar share one extra turn.
    """
    def ranked(group: Iterable[Candidate]) -> list[Candidate]:
        return sorted(group, key=lambda c: (-score(c), c.full_name))

    wanted = set(skill_order)
    buckets = [ranked(c for c in candidates if skill in c.skill_hints) for skill in skill_order]
    buckets.append(ranked(c for c in candidates if not (c.skill_hints & wanted)))
    buckets = [bucket for bucket in buckets if bucket]

    chosen: list[Candidate] = []
    taken: set[int] = set()
    cursor = [0] * len(buckets)
    while len(chosen) < size:
        advanced = False
        for index, bucket in enumerate(buckets):
            while cursor[index] < len(bucket) and bucket[cursor[index]].id in taken:
                cursor[index] += 1
            if cursor[index] < len(bucket):
                candidate = bucket[cursor[index]]
                cursor[index] += 1
                chosen.append(candidate)
                taken.add(candidate.id)
                advanced = True
                if len(chosen) == size:
                    break
        if not advanced:
            break
    return chosen

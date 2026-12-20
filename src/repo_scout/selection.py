"""Choosing what to study next. Deterministic: given the judgments, the same inputs give the same picks.

Each pick must teach something the learner has not covered, and the value of a pick is
quality x new learning, where new learning is weighted by job demand.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .config import Settings
from .judge import Assessed
from .ledger import PRIMARY_UNITS, SECONDARY_UNITS, units

EXCLUDED_KINDS = {"curated-list": "a link or resource list", "educational": "a course or tutorial, not a project"}
EXTRA_LABEL_WEIGHT = 1.0


@dataclass
class Pick:
    assessed: Assessed
    new_skills: list[str]
    gain: float
    value: float


def base_quality(assessed: Assessed) -> float:
    """0 to 1: three quarters Claude's four ratings, one quarter the public signals."""
    return round(0.75 * assessed.judgment.judged + 0.25 * assessed.pre_score, 4)


def gate(assessed: Assessed, settings: Settings) -> str | None:
    """Why this repository is not eligible, or None."""
    judgment = assessed.judgment
    if judgment.kind in EXCLUDED_KINDS:
        return EXCLUDED_KINDS[judgment.kind]
    if judgment.solves_real_problem < settings.min_real_problem:
        return f"does not solve a clear real problem ({judgment.solves_real_problem}/5)"
    if judgment.learnability < settings.min_learnability:
        return f"too hard to learn from alone ({judgment.learnability}/5)"
    return None


def learning_gain(
    assessed: Assessed, weights: Mapping[str, float], coverage: Mapping[str, float], max_per_skill: float
) -> tuple[float, list[str]]:
    """New learning this repository offers, given what is already covered.

    A skill counts in full while it has room left under `max_per_skill`, and not at all once
    full. The most central skill counts double the others.
    """
    judgment = assessed.judgment
    gain = 0.0
    new: list[str] = []
    for position, skill in enumerate(judgment.skills):
        room = min(1.0, max(0.0, max_per_skill - coverage.get(skill, 0.0)))
        if room <= 0:
            continue
        gain += (PRIMARY_UNITS if position == 0 else SECONDARY_UNITS) * weights.get(skill, 1.0) * room
        new.append(skill)
    for label in judgment.extra_skills:
        room = min(1.0, max(0.0, max_per_skill - coverage.get(label, 0.0)))
        if room <= 0:
            continue
        gain += SECONDARY_UNITS * EXTRA_LABEL_WEIGHT * room
        new.append(label)
    return round(gain, 4), new


def select(
    pool: Sequence[Assessed],
    *,
    weights: Mapping[str, float],
    coverage: Mapping[str, float],
    count: int,
    settings: Settings,
) -> tuple[list[Pick], list[tuple[Assessed, str]]]:
    """Greedy weighted coverage. Returns (picks in order, the rest with the reason each was passed over)."""
    covered = dict(coverage)
    passed: list[tuple[Assessed, str]] = []
    remaining: list[Assessed] = []
    for assessed in pool:
        reason = gate(assessed, settings)
        if reason:
            passed.append((assessed, reason))
        else:
            remaining.append(assessed)

    picks: list[Pick] = []
    while remaining and len(picks) < count:
        best: Pick | None = None
        for assessed in remaining:
            gain, new = learning_gain(assessed, weights, covered, settings.max_per_skill)
            if gain <= 0:
                continue
            pick = Pick(assessed, new, gain, round(base_quality(assessed) * gain, 4))
            if best is None or (-pick.value, assessed.candidate.full_name) < (
                -best.value,
                best.assessed.candidate.full_name,
            ):
                best = pick
        if best is None:
            break
        picks.append(best)
        remaining.remove(best.assessed)
        for skill, amount in units(best.assessed.judgment.skills, best.assessed.judgment.extra_skills).items():
            covered[skill] = covered.get(skill, 0.0) + amount

    for assessed in remaining:
        gain, _new = learning_gain(assessed, weights, covered, settings.max_per_skill)
        passed.append(
            (assessed, "ranked below the picks" if gain > 0 else "teaches nothing new; its skills are already covered")
        )
    return picks, passed

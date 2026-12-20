"""The scouting run: measure demand, search, screen, judge, select. Also saving and loading runs."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import httpx

from . import discover, jobs, signals
from .config import Settings
from .discover import TopicTrend
from .github import GitHub, RateLimited
from .jobs import Demand
from .judge import Assessed, JudgeInput, judge_all
from .ledger import Ledger
from .llm import LLM
from .models import Candidate
from .selection import Pick, select
from .taxonomy import Taxonomy


@dataclass
class ScoutResult:
    demand: Demand
    weights: dict[str, float]
    trends: list[TopicTrend]
    skipped_skills: list[str]
    found: int
    rejected: Counter[str]
    shortlist: list[Candidate]
    scores: dict[int, float]
    languages: dict[int, dict[str, int]]
    trends_searched: bool = True
    judged: bool = False
    assessed: list[Assessed] = field(default_factory=list)
    failures: list[tuple[Candidate, str]] = field(default_factory=list)
    picks: list[Pick] = field(default_factory=list)
    passed: list[tuple[Assessed, str]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def scout(
    *,
    settings: Settings,
    taxonomy: Taxonomy,
    ledger: Ledger,
    gh: GitHub,
    http: httpx.Client,
    llm: LLM | None,
    count: int,
    now: datetime,
    only_skills: Sequence[str] | None = None,
    progress: Callable[[str], None] = lambda _msg: None,
) -> ScoutResult:
    """Find the next repositories to study. With `llm=None` the run stops after the shortlist."""
    coverage = ledger.coverage()
    notes: list[str] = []

    progress("Reading job posts to measure demand per skill")
    demand = jobs.measure(http, taxonomy, settings.hn_threads)
    weights = jobs.skill_weights(demand, taxonomy)
    if not demand.available:
        notes.append(f"Job demand was not available ({demand.note}); every skill was weighted equally.")

    # Skills already covered are not searched again: that is where repeats would come from.
    skipped = [skill for skill in taxonomy.ids() if coverage.get(skill, 0.0) >= settings.max_per_skill]
    if only_skills:
        skipped += [skill for skill in taxonomy.ids() if skill not in only_skills and skill not in skipped]
    open_skills = sorted((s for s in taxonomy.ids() if s not in skipped), key=lambda s: (-weights[s], s))

    progress("Scanning young repositories for momentum")
    pool = discover.collect(gh, discover.radar_queries(taxonomy, settings, now), 50, progress=progress)
    trends = discover.emerging_topics(pool.values(), taxonomy, now, settings.emerging_topics)
    if only_skills:
        pool = {}  # a focused run uses the radar for the trend table only

    queries = discover.skill_queries(taxonomy, settings, now, skip=skipped)
    if not only_skills:
        queries += discover.emerging_queries(trends, settings, now)
    progress(f"Searching {len(open_skills)} skill areas ({len(queries)} searches)")
    discover.collect(gh, queries, settings.per_query, pool, progress)

    rejected: Counter[str] = Counter()
    kept: list[Candidate] = []
    seen_ids, seen_names = ledger.seen_ids(), ledger.seen_names()
    for candidate in pool.values():
        reason = signals.reject_reason(
            candidate, max_repo_mb=settings.max_repo_mb, seen_ids=seen_ids, seen_names=seen_names
        )
        if reason:
            rejected[reason] += 1
        else:
            kept.append(candidate)

    # Two passes: rank on public signals, then measure code size for the front of the list only
    # and rank again, so very large frameworks do not crowd out projects one person can study.
    scores = {candidate.id: signals.pre_score(candidate, now) for candidate in kept}
    long_list = signals.build_shortlist(kept, lambda c: scores[c.id], open_skills, 2 * settings.shortlist_size)
    progress(f"Measuring code size of {len(long_list)} repositories")
    languages: dict[int, dict[str, int]] = {}
    try:
        for candidate in long_list:
            languages[candidate.id] = gh.languages(candidate.full_name)
    except RateLimited as exc:
        notes.append(f"Code size is known for {len(languages)} of {len(long_list)} repositories only: {exc}")
    for candidate in long_list:
        if candidate.id in languages:
            fit = signals.size_fit(signals.code_bytes(languages[candidate.id]))
            scores[candidate.id] = round(scores[candidate.id] * fit, 4)
    shortlist = signals.build_shortlist(long_list, lambda c: scores[c.id], open_skills, settings.shortlist_size)

    result = ScoutResult(
        demand=demand,
        weights=weights,
        trends=trends,
        skipped_skills=[s for s in skipped if coverage.get(s, 0.0) >= settings.max_per_skill],
        found=len(pool),
        rejected=rejected,
        shortlist=shortlist,
        scores=scores,
        languages=languages,
        trends_searched=not only_skills,
        notes=notes,
    )
    if llm is None or not shortlist:
        return result

    progress(f"Reading the READMEs of {len(shortlist)} repositories")
    inputs = [
        JudgeInput(c, gh.readme(c.full_name), languages.get(c.id, {}), scores[c.id]) for c in shortlist
    ]
    progress(f"Judging {len(inputs)} repositories with {settings.judge_model}")
    result.assessed, result.failures = judge_all(llm, settings, taxonomy, inputs, ledger.labels(), now, progress)
    result.picks, result.passed = select(
        result.assessed, weights=weights, coverage=coverage, count=count, settings=settings
    )
    result.judged = True
    return result


def save_run(settings: Settings, now: datetime, report: str, picks: Sequence[Pick]) -> Path:
    """Write the report and the picks to runs/<timestamp>/ and mark that run as the latest."""
    run_dir = settings.runs_dir / now.strftime("%Y%m%d-%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "report.md").write_text(report, encoding="utf-8", newline="\n")
    payload = {
        "created": now.isoformat(),
        "picks": [
            {"assessed": p.assessed.to_dict(), "new_skills": p.new_skills, "gain": p.gain, "value": p.value}
            for p in picks
        ],
    }
    (run_dir / "selection.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    (settings.runs_dir / "latest.txt").write_text(run_dir.name, encoding="utf-8")
    return run_dir


def load_picks(settings: Settings, run: str | None = None) -> tuple[Path, list[Pick]]:
    """Read the picks of a saved run (the latest by default)."""
    if run is None:
        marker = settings.runs_dir / "latest.txt"
        if not marker.is_file():
            raise FileNotFoundError("no saved run found. Run `repo-scout scout` first.")
        run = marker.read_text(encoding="utf-8").strip()
    run_dir = settings.runs_dir / run
    selection = run_dir / "selection.json"
    if not selection.is_file():
        raise FileNotFoundError(f"{selection} does not exist")
    data = json.loads(selection.read_text(encoding="utf-8"))
    picks = [
        Pick(Assessed.from_dict(raw["assessed"]), list(raw["new_skills"]), float(raw["gain"]), float(raw["value"]))
        for raw in data.get("picks", [])
    ]
    return run_dir, picks

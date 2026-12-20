"""The Markdown report of a scouting run: what was picked, why, and what the evidence was."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from .config import Settings
from .judge import Assessed, describe_languages, format_bytes
from .ledger import Ledger
from .models import Candidate
from .selection import Pick, base_quality
from .signals import code_bytes
from .taxonomy import Taxonomy

if TYPE_CHECKING:
    from .pipeline import ScoutResult


def _cell(text: str) -> str:
    return " ".join(str(text).replace("|", "\\|").split())


def _link(candidate: Candidate) -> str:
    return f"[{candidate.full_name}]({candidate.html_url})"


def _pick_section(index: int, pick: Pick, result: ScoutResult, taxonomy: Taxonomy, now: datetime) -> str:
    assessed: Assessed = pick.assessed
    c, j = assessed.candidate, assessed.judgment
    new = []
    for skill in pick.new_skills:
        share = result.demand.share(skill)
        demand = f" (named in {share:.0%} of job posts)" if result.demand.available and taxonomy.get(skill) else ""
        new.append(f"{taxonomy.name(skill)}{demand}")
    lines = [
        f"### {index}. {_link(c)}\n",
        f"{c.description or '(no description)'}\n",
        f"- Stars: {c.stars:,}, about {c.velocity(now):.1f} per day since {c.created_at.date().isoformat()}. "
        f"Last push {c.days_since_push(now):.0f} days ago.",
        f"- Licence: {c.license}. Code: {format_bytes(code_bytes(assessed.languages))} "
        f"({describe_languages(assessed.languages)}).",
        f"- Kind: {j.kind}. Roles it prepares for: {', '.join(j.roles) or 'not stated'}.",
        f"- Ratings: real problem {j.solves_real_problem}/5, learnability {j.learnability}/5, "
        f"job relevance {j.job_relevance}/5, showability {j.showability}/5.",
        f"- Score: quality {base_quality(assessed):.2f} x new learning {pick.gain:.2f} = {pick.value:.2f}.\n",
        f"**Problem it solves.** {j.problem.strip()}\n",
        f"**New for you.** {'; '.join(new)}.\n",
        "**What you would learn.**\n",
        "\n".join(f"- {lesson}" for lesson in j.lessons) + "\n",
        f"**Claude's reasoning.** {j.reasoning.strip()}\n",
    ]
    if j.red_flags:
        lines.append("**Cautions.** " + " ".join(flag.rstrip(".") + "." for flag in j.red_flags) + "\n")
    return "\n".join(lines)


def render_report(
    result: ScoutResult, *, settings: Settings, taxonomy: Taxonomy, ledger: Ledger, now: datetime, usage: str
) -> str:
    coverage = ledger.coverage()
    parts: list[str] = [f"# repo-scout report, {now.date().isoformat()}\n"]

    if result.judged:
        parts.append(
            f"{len(result.picks)} picked from {len(result.assessed)} judged, out of {result.found:,} repositories found. "
            f"Judge model: {settings.judge_model}.\n"
        )
        parts.append("## Picks\n")
        if result.picks:
            parts.extend(_pick_section(i, pick, result, taxonomy, now) for i, pick in enumerate(result.picks, 1))
        else:
            parts.append(
                "Nothing was picked. Either no judged repository passed the quality bar, or none teaches a skill "
                "that is still open. See \"Passed over\" below.\n"
            )
    else:
        parts.append(
            f"Shortlist only: {len(result.shortlist)} of {result.found:,} repositories found. "
            "No model was asked, so nothing is rated or picked.\n"
        )

    parts.append("## Job demand\n")
    if result.demand.available:
        parts.append(
            f"Share of {result.demand.posts:,} job posts that name each skill, from "
            f"{', '.join(result.demand.threads)} on Hacker News. The sample leans towards US and remote startup "
            "roles. Weight runs from 1.0 to 2.0 and scales how much a new skill counts in selection. "
            "Covered is how much of the skill your studied projects already hold (1.0 is one full project).\n"
        )
    else:
        parts.append(f"Not available for this run ({result.demand.note}). Every skill was weighted 1.0.\n")
    rows = sorted(taxonomy.skills, key=lambda s: (-result.demand.share(s.id), s.id))
    table = "\n".join(
        f"| {_cell(s.name)} | {result.demand.counts.get(s.id, 0)} | {result.demand.share(s.id):.1%} | "
        f"{result.weights.get(s.id, 1.0):.2f} | {coverage.get(s.id, 0.0):.1f} |"
        for s in rows
    )
    parts.append(f"| Skill | Posts | Share | Weight | Covered |\n| --- | ---: | ---: | ---: | ---: |\n{table}\n")

    parts.append("## Topics gaining momentum\n")
    if result.trends:
        searched = (
            "They were searched as well."
            if result.trends_searched
            else "They were not searched, because this run was limited to chosen skills."
        )
        parts.append(
            "Topics shared by fast-growing repositories from at least three owners, created in the last "
            f"{settings.rising_window_days} days, and not yet in the skill map. {searched}\n"
        )
        table = "\n".join(
            f"| {t.topic} | {t.repos} | {t.momentum:,.0f} | {_cell(', '.join(t.examples))} |" for t in result.trends
        )
        parts.append(f"| Topic | Young repos | Stars per day, summed | Examples |\n| --- | ---: | ---: | --- |\n{table}\n")
    else:
        parts.append("None found beyond the skill map.\n")

    parts.append("## How the list was narrowed\n")
    funnel = [f"- Found by search: {result.found:,}"]
    if result.rejected:
        reasons = "; ".join(f"{reason}: {n}" for reason, n in result.rejected.most_common())
        funnel.append(f"- Screened out: {sum(result.rejected.values()):,} ({reasons})")
    funnel.append(f"- Shortlisted for a closer look: {len(result.shortlist)}")
    if result.judged:
        funnel.append(f"- Judged by Claude: {len(result.assessed)}" + (f" ({len(result.failures)} failed)" if result.failures else ""))
        funnel.append(f"- Picked: {len(result.picks)}")
    if result.skipped_skills:
        names = ", ".join(taxonomy.name(skill) for skill in result.skipped_skills)
        funnel.append(f"- Skills not searched because you already covered them: {names}")
    parts.append("\n".join(funnel) + "\n")

    if result.judged and result.passed:
        ranked = sorted(result.passed, key=lambda item: (-base_quality(item[0]), item[0].candidate.full_name))[:15]
        table = "\n".join(
            f"| {_link(a.candidate)} | {base_quality(a):.2f} | {_cell(reason)} |" for a, reason in ranked
        )
        parts.append(f"## Passed over\n\n| Repository | Quality | Reason |\n| --- | ---: | --- |\n{table}\n")
    if not result.judged and result.shortlist:
        table = "\n".join(
            f"| {_link(c)} | {c.stars:,} | {c.velocity(now):.1f} | {result.scores.get(c.id, 0.0):.2f} | "
            f"{_cell(', '.join(sorted(c.sources)))} |"
            for c in result.shortlist
        )
        parts.append(
            "## Shortlist\n\n| Repository | Stars | Per day | Signal score | Found through |\n"
            f"| --- | ---: | ---: | ---: | --- |\n{table}\n"
        )
    if result.failures:
        rows_ = "\n".join(f"- {c.full_name}: {reason}" for c, reason in result.failures)
        parts.append(f"## Could not be judged\n\n{rows_}\n")
    if result.notes:
        parts.append("## Notes\n\n" + "\n".join(f"- {note}" for note in result.notes) + "\n")
    parts.append(f"## Model usage\n\n{usage}\n")
    return "\n".join(parts).rstrip() + "\n"

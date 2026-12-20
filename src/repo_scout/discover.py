"""Discovery: turn the skill map into GitHub searches, and spot topics that are gaining momentum."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from .config import Settings
from .github import GitHub, GitHubError, RateLimited
from .models import Candidate
from .taxonomy import Taxonomy


@dataclass(frozen=True)
class Query:
    q: str
    source: str
    skill: str | None = None


@dataclass(frozen=True)
class TopicTrend:
    topic: str
    repos: int
    momentum: float  # summed stars per day of the young repositories that carry the topic
    examples: tuple[str, ...]


def _since(now: datetime, days: int) -> str:
    return (now - timedelta(days=days)).date().isoformat()


def radar_queries(taxonomy: Taxonomy, settings: Settings, now: datetime) -> list[Query]:
    """Young repositories with many stars, across broad AI topics."""
    since = _since(now, settings.rising_window_days)
    return [
        Query(f"topic:{topic} created:>={since} stars:>={settings.min_stars_rising} archived:false", f"radar:{topic}")
        for topic in taxonomy.radar_topics
    ]


def skill_queries(taxonomy: Taxonomy, settings: Settings, now: datetime, skip: Iterable[str] = ()) -> list[Query]:
    """Per skill: active established repositories, plus young ones. Skills in `skip` are left out."""
    skipped = set(skip)
    active = _since(now, settings.pushed_within_days)
    young = _since(now, settings.rising_window_days)
    queries: list[Query] = []
    for skill in taxonomy.skills:
        if skill.id in skipped:
            continue
        for topic in skill.topics[: settings.topics_per_skill]:
            queries.append(
                Query(
                    f"topic:{topic} stars:>={settings.min_stars} pushed:>={active} archived:false",
                    f"skill:{skill.id}",
                    skill.id,
                )
            )
        queries.append(
            Query(
                f"topic:{skill.topics[0]} created:>={young} stars:>={settings.min_stars_rising} archived:false",
                f"rising:{skill.id}",
                skill.id,
            )
        )
    return queries


def emerging_queries(trends: Iterable[TopicTrend], settings: Settings, now: datetime) -> list[Query]:
    active = _since(now, settings.pushed_within_days)
    return [
        Query(f"topic:{trend.topic} stars:>={settings.min_stars} pushed:>={active} archived:false", f"emerging:{trend.topic}")
        for trend in trends
    ]


def collect(
    gh: GitHub,
    queries: Iterable[Query],
    per_page: int,
    pool: dict[int, Candidate] | None = None,
    progress: Callable[[str], None] = lambda _msg: None,
) -> dict[int, Candidate]:
    """Run the searches and merge results by repository id. A query that GitHub rejects is skipped;
    a rate limit that cannot be waited out stops the run."""
    pool = {} if pool is None else pool
    queries = list(queries)
    for index, query in enumerate(queries, start=1):
        try:
            items = gh.search_repos(query.q, per_page=per_page)
        except RateLimited:
            raise
        except GitHubError as exc:
            progress(f"  search skipped ({query.source}): {exc}")
            continue
        for item in items:
            candidate = Candidate.from_api(item)
            if candidate is None:
                continue
            candidate = pool.setdefault(candidate.id, candidate)
            candidate.sources.add(query.source)
            if query.skill:
                candidate.skill_hints.add(query.skill)
        if index % 10 == 0 or index == len(queries):
            progress(f"  {index}/{len(queries)} searches done, {len(pool)} repositories so far")
    return pool


def emerging_topics(
    rising: Iterable[Candidate], taxonomy: Taxonomy, now: datetime, top_n: int, min_repos: int = 3
) -> list[TopicTrend]:
    """Topics that many fast-growing young repositories share and that the skill map does not list yet.

    A topic needs repositories from at least `min_repos` different owners.
    """
    def stem(topic: str) -> str:
        return topic[:-1] if topic.endswith("s") else topic  # "ai-agent" is not news next to "ai-agents"

    ignored = {stem(t) for t in taxonomy.known_topics() | taxonomy.generic_topics | set(taxonomy.radar_topics)}
    by_topic: dict[str, list[Candidate]] = {}
    for candidate in rising:
        for topic in set(candidate.topics):
            if stem(topic) not in ignored:
                by_topic.setdefault(topic, []).append(candidate)
    trends = [
        TopicTrend(
            topic=topic,
            repos=len(repos),
            momentum=round(sum(repo.velocity(now) for repo in repos), 2),
            examples=tuple(
                repo.full_name for repo in sorted(repos, key=lambda r: (-r.velocity(now), r.full_name))[:3]
            ),
        )
        for topic, repos in by_topic.items()
        # Distinct owners, so one organisation tagging its own projects does not make a trend.
        if len({repo.owner.lower() for repo in repos}) >= min_repos
    ]
    trends.sort(key=lambda trend: (-trend.momentum, trend.topic))
    return trends[:top_n]

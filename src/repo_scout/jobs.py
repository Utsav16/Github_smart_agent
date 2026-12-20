"""Job-demand signal: how often each skill is named in Hacker News "Who is hiring?" job posts.

The source is the public HN Algolia API. Each monthly thread holds a few hundred job posts as
top-level comments. A skill's demand is the share of posts that match one of its patterns.
This sample leans towards US and remote startup roles; treat it as a proxy, not a census.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field

import httpx

from .taxonomy import Taxonomy

HN_API = "https://hn.algolia.com/api/v1"
THREAD_TITLE = "Ask HN: Who is hiring?"
_TAG = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class Demand:
    posts: int = 0
    threads: tuple[str, ...] = ()
    counts: dict[str, int] = field(default_factory=dict)
    available: bool = True
    note: str = ""

    def share(self, skill_id: str) -> float:
        return self.counts.get(skill_id, 0) / self.posts if self.posts else 0.0


def clean_html(text: str) -> str:
    """HN stores comments as HTML. Return plain text."""
    return html.unescape(_TAG.sub(" ", text))


def fetch_job_posts(client: httpx.Client, threads: int) -> tuple[list[str], list[str]]:
    """Return (job post texts, thread titles) for the most recent `threads` hiring threads."""
    response = client.get(
        f"{HN_API}/search_by_date", params={"tags": "story,author_whoishiring", "hitsPerPage": 40}
    )
    response.raise_for_status()
    stories = [
        hit for hit in response.json().get("hits", []) if str(hit.get("title", "")).startswith(THREAD_TITLE)
    ][:threads]
    posts: list[str] = []
    titles: list[str] = []
    for story in stories:
        item = client.get(f"{HN_API}/items/{story['objectID']}")
        item.raise_for_status()
        titles.append(story["title"])
        for child in item.json().get("children") or []:
            text = child.get("text")
            if text:
                posts.append(clean_html(text))
    return posts, titles


def count_demand(posts: list[str], taxonomy: Taxonomy) -> dict[str, int]:
    """Number of posts that mention each skill at least once."""
    counts: dict[str, int] = {}
    for skill in taxonomy.skills:
        if not skill.job_patterns:
            counts[skill.id] = 0
            continue
        pattern = re.compile("|".join(f"(?:{p})" for p in skill.job_patterns), re.IGNORECASE)
        counts[skill.id] = sum(1 for post in posts if pattern.search(post))
    return counts


def measure(client: httpx.Client, taxonomy: Taxonomy, threads: int) -> Demand:
    """Fetch and count. A network or format problem yields `available=False` instead of an error,
    because the rest of the pipeline works without this signal."""
    try:
        posts, titles = fetch_job_posts(client, threads)
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        return Demand(available=False, note=f"job posts could not be read ({type(exc).__name__})")
    if not posts:
        return Demand(available=False, note="no hiring threads were found")
    return Demand(posts=len(posts), threads=tuple(titles), counts=count_demand(posts, taxonomy))


def skill_weights(demand: Demand, taxonomy: Taxonomy) -> dict[str, float]:
    """Weight per skill, from 1.0 (never mentioned) to 2.0 (the most mentioned skill).
    Every skill keeps a weight of at least 1 so that rarely advertised areas can still be chosen."""
    top = max((demand.share(skill_id) for skill_id in taxonomy.ids()), default=0.0)
    if not demand.available or top <= 0:
        return {skill_id: 1.0 for skill_id in taxonomy.ids()}
    return {skill_id: round(1.0 + demand.share(skill_id) / top, 4) for skill_id in taxonomy.ids()}

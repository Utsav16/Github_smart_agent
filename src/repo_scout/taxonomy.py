"""The skill map: what the AI field is made of, for search, job-demand weighting and de-duplication."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

_ID = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


class TaxonomyError(ValueError):
    """The taxonomy file is malformed."""


@dataclass(frozen=True)
class Skill:
    id: str
    name: str
    area: str
    about: str
    topics: tuple[str, ...]
    job_patterns: tuple[str, ...]


@dataclass(frozen=True)
class Taxonomy:
    skills: tuple[Skill, ...]
    radar_topics: tuple[str, ...]
    generic_topics: frozenset[str]

    def ids(self) -> list[str]:
        return [skill.id for skill in self.skills]

    def get(self, skill_id: str) -> Skill | None:
        return next((skill for skill in self.skills if skill.id == skill_id), None)

    def name(self, skill_id: str) -> str:
        skill = self.get(skill_id)
        return skill.name if skill else skill_id

    def known_topics(self) -> set[str]:
        return {topic for skill in self.skills for topic in skill.topics}


def parse_taxonomy(data: dict) -> Taxonomy:
    skills: list[Skill] = []
    seen: set[str] = set()
    for raw in data.get("skills", []):
        skill_id = raw.get("id", "")
        if not _ID.match(skill_id):
            raise TaxonomyError(f"skill id {skill_id!r} must be lowercase words joined by hyphens")
        if skill_id in seen:
            raise TaxonomyError(f"duplicate skill id {skill_id!r}")
        seen.add(skill_id)
        topics = tuple(raw.get("topics", []))
        if not topics:
            raise TaxonomyError(f"skill {skill_id!r} needs at least one GitHub topic")
        patterns = tuple(raw.get("job_patterns", []))
        for pattern in patterns:
            try:
                re.compile(pattern)
            except re.error as exc:
                raise TaxonomyError(f"skill {skill_id!r} has an invalid job pattern {pattern!r}: {exc}") from exc
        skills.append(
            Skill(
                id=skill_id,
                name=raw.get("name") or skill_id,
                area=raw.get("area") or "Other",
                about=raw.get("about") or "",
                topics=topics,
                job_patterns=patterns,
            )
        )
    if not skills:
        raise TaxonomyError("the taxonomy has no skills")
    return Taxonomy(
        skills=tuple(skills),
        radar_topics=tuple(data.get("radar_topics", [])),
        generic_topics=frozenset(data.get("generic_topics", [])),
    )


def load_taxonomy(root: Path | None = None) -> Taxonomy:
    """Load `<root>/taxonomy.json` if it exists, else the copy shipped with the package."""
    override = root / "taxonomy.json" if root else None
    if override and override.is_file():
        text = override.read_text(encoding="utf-8")
    else:
        text = resources.files("repo_scout").joinpath("taxonomy.json").read_text(encoding="utf-8")
    try:
        return parse_taxonomy(json.loads(text))
    except json.JSONDecodeError as exc:
        raise TaxonomyError(f"taxonomy.json is not valid JSON: {exc}") from exc

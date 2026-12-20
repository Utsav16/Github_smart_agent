"""Plain data types shared across the pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


def parse_time(value: Any) -> datetime | None:
    """Parse a GitHub timestamp such as 2026-04-03T15:49:07Z into an aware datetime."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


@dataclass
class Candidate:
    """One repository found on GitHub."""

    id: int
    full_name: str
    html_url: str
    clone_url: str
    description: str
    stars: int
    forks: int
    size_kb: int
    language: str | None
    topics: list[str]
    license: str | None
    created_at: datetime
    pushed_at: datetime
    default_branch: str
    fork: bool = False
    archived: bool = False
    is_template: bool = False
    sources: set[str] = field(default_factory=set)
    skill_hints: set[str] = field(default_factory=set)

    @property
    def owner(self) -> str:
        return self.full_name.split("/", 1)[0]

    @property
    def name(self) -> str:
        return self.full_name.split("/", 1)[-1]

    def age_days(self, now: datetime) -> float:
        return max(0.0, (now - self.created_at).total_seconds() / 86400)

    def days_since_push(self, now: datetime) -> float:
        return max(0.0, (now - self.pushed_at).total_seconds() / 86400)

    def velocity(self, now: datetime) -> float:
        """Stars per day since creation. A repo younger than 30 days counts as 30 days old,
        so a one-week spike cannot outrank sustained interest."""
        return self.stars / max(self.age_days(now), 30.0)

    @classmethod
    def from_api(cls, item: dict[str, Any]) -> Candidate | None:
        """Build from a GitHub REST repository object. Returns None if required fields are missing."""
        created = parse_time(item.get("created_at"))
        pushed = parse_time(item.get("pushed_at"))
        full_name = item.get("full_name")
        if not isinstance(item.get("id"), int) or not isinstance(full_name, str) or "/" not in full_name:
            return None
        if created is None or pushed is None:
            return None
        license_info = item.get("license")
        return cls(
            id=item["id"],
            full_name=full_name,
            html_url=item.get("html_url") or f"https://github.com/{full_name}",
            clone_url=item.get("clone_url") or f"https://github.com/{full_name}.git",
            description=(item.get("description") or "").strip(),
            stars=int(item.get("stargazers_count") or 0),
            forks=int(item.get("forks_count") or 0),
            size_kb=int(item.get("size") or 0),
            language=item.get("language"),
            topics=[topic for topic in (item.get("topics") or []) if isinstance(topic, str)],
            license=license_info.get("spdx_id") if isinstance(license_info, dict) else None,
            created_at=created,
            pushed_at=pushed,
            default_branch=item.get("default_branch") or "main",
            fork=bool(item.get("fork")),
            archived=bool(item.get("archived") or item.get("disabled")),
            is_template=bool(item.get("is_template")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "full_name": self.full_name,
            "html_url": self.html_url,
            "clone_url": self.clone_url,
            "description": self.description,
            "stars": self.stars,
            "forks": self.forks,
            "size_kb": self.size_kb,
            "language": self.language,
            "topics": list(self.topics),
            "license": self.license,
            "created_at": self.created_at.isoformat(),
            "pushed_at": self.pushed_at.isoformat(),
            "default_branch": self.default_branch,
            "sources": sorted(self.sources),
            "skill_hints": sorted(self.skill_hints),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Candidate:
        created = parse_time(data["created_at"])
        pushed = parse_time(data["pushed_at"])
        if created is None or pushed is None:
            raise ValueError(f"bad timestamps for {data.get('full_name')}")
        return cls(
            id=data["id"],
            full_name=data["full_name"],
            html_url=data["html_url"],
            clone_url=data["clone_url"],
            description=data.get("description", ""),
            stars=data.get("stars", 0),
            forks=data.get("forks", 0),
            size_kb=data.get("size_kb", 0),
            language=data.get("language"),
            topics=list(data.get("topics", [])),
            license=data.get("license"),
            created_at=created,
            pushed_at=pushed,
            default_branch=data.get("default_branch", "main"),
            sources=set(data.get("sources", [])),
            skill_hints=set(data.get("skill_hints", [])),
        )

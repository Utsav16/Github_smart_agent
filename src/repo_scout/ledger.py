"""The agent's memory: which repositories were studied and which skills and lessons they covered.
Selection reads it so that neither a project nor a lesson is repeated."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

VERSION = 1
PRIMARY_UNITS = 1.0  # a repository's most central skill counts as one full study of that skill
SECONDARY_UNITS = 0.5  # its other skills count as half, so a focused project on them stays possible


class LedgerError(RuntimeError):
    pass


@dataclass
class Entry:
    repo: str
    repo_id: int
    url: str
    sha: str
    studied_at: str
    skills: list[str]
    study_repo: str
    local_path: str
    extra_skills: list[str] = field(default_factory=list)
    lessons: list[str] = field(default_factory=list)
    published_url: str | None = None


def units(skills: list[str], extra_skills: list[str]) -> dict[str, float]:
    """How much one repository adds to the coverage of each skill it teaches."""
    added: dict[str, float] = {}
    for position, skill in enumerate(skills):
        added[skill] = added.get(skill, 0.0) + (PRIMARY_UNITS if position == 0 else SECONDARY_UNITS)
    for label in extra_skills:
        added[label] = added.get(label, 0.0) + PRIMARY_UNITS
    return added


class Ledger:
    def __init__(self, path: Path, entries: list[Entry] | None = None):
        self.path = path
        self.entries: list[Entry] = entries or []

    @classmethod
    def load(cls, path: Path) -> Ledger:
        if not path.is_file():
            return cls(path)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("version") != VERSION:
                raise LedgerError(f"{path} has version {data.get('version')!r}; this build reads version {VERSION}")
            return cls(path, [Entry(**raw) for raw in data.get("entries", [])])
        except (json.JSONDecodeError, TypeError, AttributeError) as exc:
            raise LedgerError(f"{path} could not be read ({exc}). Fix or move the file; it is not overwritten.") from exc

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": VERSION, "entries": [asdict(entry) for entry in self.entries]}
        temp = self.path.with_suffix(".json.tmp")
        temp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(temp, self.path)

    def add(self, entry: Entry) -> None:
        if entry.repo_id in self.seen_ids() or entry.repo.lower() in self.seen_names():
            raise LedgerError(f"{entry.repo} is already in the ledger")
        self.entries.append(entry)

    def seen_ids(self) -> set[int]:
        return {entry.repo_id for entry in self.entries}

    def seen_names(self) -> set[str]:
        return {entry.repo.lower() for entry in self.entries}

    def study_repo_names(self) -> set[str]:
        return {entry.study_repo.lower() for entry in self.entries}

    def coverage(self) -> dict[str, float]:
        """Study units per skill or label across everything studied so far."""
        total: dict[str, float] = {}
        for entry in self.entries:
            for skill, amount in units(entry.skills, entry.extra_skills).items():
                total[skill] = total.get(skill, 0.0) + amount
        return total

    def labels(self) -> list[str]:
        return sorted({label for entry in self.entries for label in entry.extra_skills})

    def lessons(self) -> list[tuple[str, list[str]]]:
        return [(entry.repo, list(entry.lessons)) for entry in self.entries if entry.lessons]

    def find(self, name: str) -> Entry | None:
        """Look up by upstream name (owner/name) or by study repository name."""
        wanted = name.lower()
        for entry in self.entries:
            if wanted in (entry.repo.lower(), entry.study_repo.lower()):
                return entry
        return None

    def mark_published(self, study_repo: str, url: str) -> None:
        entry = self.find(study_repo)
        if entry is None:
            raise LedgerError(f"{study_repo} is not in the ledger")
        entry.published_url = url

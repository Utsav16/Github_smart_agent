"""Settings. Values come from environment variables first, then a `.env` file in the project root."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

# Model IDs from https://platform.claude.com/docs/en/about-claude/models/overview (read 2026-12-19).
# That page recommends Opus 5.5 for most work and Fable 5.2 for demanding reasoning.
DEFAULT_JUDGE_MODEL = "claude-opus-5-5"
DEFAULT_STUDY_MODEL = "claude-fable-5-2"
EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")


class ConfigError(ValueError):
    """A setting has an invalid value."""


def load_dotenv(path: Path) -> dict[str, str]:
    """Parse KEY=VALUE lines. Blank lines and lines starting with # are ignored."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip().removeprefix("export ").strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            values[key] = value
    return values


@dataclass(frozen=True)
class Settings:
    root: Path
    github_token: str | None = None
    anthropic_api_key: str | None = None
    judge_model: str = DEFAULT_JUDGE_MODEL
    study_model: str = DEFAULT_STUDY_MODEL
    effort: str = "high"
    git_name: str | None = None
    git_email: str | None = None

    # Discovery
    min_stars: int = 200
    min_stars_rising: int = 100
    pushed_within_days: int = 180
    rising_window_days: int = 365
    per_query: int = 30
    topics_per_skill: int = 2
    max_repo_mb: int = 1500
    emerging_topics: int = 8

    # Shortlist and selection
    shortlist_size: int = 40
    max_per_skill: int = 1
    min_real_problem: int = 3
    min_learnability: int = 3
    judge_workers: int = 4

    # Job demand
    hn_threads: int = 3

    # Study
    max_files_to_read: int = 25
    per_file_chars: int = 24_000
    total_file_chars: int = 320_000
    readme_chars: int = 12_000

    # Output token limits. These include the model's thinking, so they are generous.
    judge_max_tokens: int = 16_000
    plan_max_tokens: int = 16_000
    study_max_tokens: int = 64_000

    @property
    def state_dir(self) -> Path:
        return self.root / "state"

    @property
    def ledger_path(self) -> Path:
        return self.state_dir / "ledger.json"

    @property
    def runs_dir(self) -> Path:
        return self.root / "runs"

    @property
    def workspace_dir(self) -> Path:
        return self.root / "workspace"


def load_settings(root: Path | None = None, env: Mapping[str, str] | None = None, **overrides: object) -> Settings:
    """Build settings for the project at `root` (default: REPO_SCOUT_HOME, else the current folder)."""
    environ = os.environ if env is None else env
    root = Path(root or environ.get("REPO_SCOUT_HOME") or Path.cwd()).resolve()
    merged = load_dotenv(root / ".env")
    merged.update({key: value for key, value in environ.items() if value})

    def get(key: str) -> str | None:
        return (merged.get(key) or "").strip() or None

    effort = get("REPO_SCOUT_EFFORT") or "high"
    if effort not in EFFORT_LEVELS:
        raise ConfigError(f"REPO_SCOUT_EFFORT must be one of {', '.join(EFFORT_LEVELS)}; got {effort!r}")

    values: dict[str, object] = {
        "root": root,
        "github_token": get("GITHUB_TOKEN") or get("GH_TOKEN"),
        "anthropic_api_key": get("ANTHROPIC_API_KEY"),
        "judge_model": get("REPO_SCOUT_JUDGE_MODEL") or DEFAULT_JUDGE_MODEL,
        "study_model": get("REPO_SCOUT_STUDY_MODEL") or DEFAULT_STUDY_MODEL,
        "effort": effort,
        "git_name": get("REPO_SCOUT_GIT_NAME"),
        "git_email": get("REPO_SCOUT_GIT_EMAIL"),
    }
    values.update({key: value for key, value in overrides.items() if value is not None})
    return Settings(**values)  # type: ignore[arg-type]

"""Shared test helpers. No test here touches the network."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from repo_scout.config import Settings
from repo_scout.judge import Assessed, Judgment
from repo_scout.llm import Reply
from repo_scout.models import Candidate
from repo_scout.taxonomy import load_taxonomy

NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def now() -> datetime:
    return NOW


@pytest.fixture(scope="session")
def taxonomy():
    return load_taxonomy()


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(root=tmp_path, github_token="ghp_testtoken", anthropic_api_key="sk-test")


def make_candidate(repo_id: int = 1, full_name: str = "acme/widget", **overrides: Any) -> Candidate:
    values: dict[str, Any] = {
        "id": repo_id,
        "full_name": full_name,
        "html_url": f"https://github.com/{full_name}",
        "clone_url": f"https://github.com/{full_name}.git",
        "description": "A useful thing",
        "stars": 5000,
        "forks": 300,
        "size_kb": 20_000,
        "language": "Python",
        "topics": ["rag"],
        "license": "MIT",
        "created_at": NOW - timedelta(days=400),
        "pushed_at": NOW - timedelta(days=3),
        "default_branch": "main",
    }
    values.update(overrides)
    return Candidate(**values)


def api_item(repo_id: int, full_name: str, **overrides: Any) -> dict[str, Any]:
    """A repository object shaped like the GitHub REST API returns it."""
    item: dict[str, Any] = {
        "id": repo_id,
        "full_name": full_name,
        "html_url": f"https://github.com/{full_name}",
        "clone_url": f"https://github.com/{full_name}.git",
        "description": "A useful thing",
        "stargazers_count": 5000,
        "forks_count": 300,
        "size": 20_000,
        "language": "Python",
        "topics": [],
        "license": {"spdx_id": "MIT"},
        "created_at": (NOW - timedelta(days=400)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "pushed_at": (NOW - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "default_branch": "main",
        "fork": False,
        "archived": False,
        "disabled": False,
        "is_template": False,
    }
    item.update(overrides)
    return item


def make_judgment(**overrides: Any) -> Judgment:
    values: dict[str, Any] = {
        "reasoning": "Clear evidence of real use.",
        "kind": "application",
        "problem": "Teams cannot ground answers in their documents.",
        "solves_real_problem": 4,
        "learnability": 4,
        "job_relevance": 4,
        "showability": 4,
        "roles": ["ai-engineer"],
        "skills": ["rag"],
        "extra_skills": [],
        "lessons": ["How retrieval is wired to generation"],
        "red_flags": [],
    }
    values.update(overrides)
    return Judgment(**values)


def make_assessed(repo_id: int = 1, full_name: str = "acme/widget", pre_score: float = 0.6, **judgment: Any) -> Assessed:
    return Assessed(make_candidate(repo_id, full_name), make_judgment(**judgment), pre_score, {"Python": 800_000})


class FakeLLM:
    """Stands in for Claude. `replies` maps a schema title ("Judgment", "FilePlan", "Analysis") to
    a function of the user prompt that returns reply text, a dict to serialise, or a Reply."""

    def __init__(self, replies: dict[str, Any]):
        self.replies = replies
        self.calls: list[dict[str, Any]] = []

    def ask(self, *, model: str, system: str, user: str, schema: dict[str, Any], max_tokens: int) -> Reply:
        title = schema.get("title", "")
        self.calls.append({"model": model, "system": system, "user": user, "schema": schema, "title": title})
        produced = self.replies[title](user)
        if isinstance(produced, Reply):
            return produced
        if not isinstance(produced, str):
            produced = json.dumps(produced)
        return Reply(text=produced, stop_reason="end_turn", input_tokens=100, output_tokens=50)

    def prompts(self, title: str) -> list[str]:
        return [call["user"] for call in self.calls if call["title"] == title]

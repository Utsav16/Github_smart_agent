"""A small GitHub REST client: only the calls repo-scout needs, with rate-limit handling."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from . import __version__

# Supported versions: https://docs.github.com/en/rest/about-the-rest-api/api-versions
API_VERSION = "2026-03-10"

_FULL_NAME = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class GitHubError(RuntimeError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class RateLimited(GitHubError):
    """GitHub asked for a longer wait than this client accepts."""


@dataclass(frozen=True)
class GitHubUser:
    login: str
    id: int
    name: str | None
    scopes: tuple[str, ...] | None  # None when the token type does not report its scopes

    @property
    def noreply_email(self) -> str:
        """The address GitHub attributes to this account without exposing a real email."""
        return f"{self.id}+{self.login}@users.noreply.github.com"


def _repo_path(full_name: str) -> str:
    """The API path of a repository. Names come from API results and saved files, so they are
    checked before being placed in a URL."""
    if not _FULL_NAME.match(full_name) or any(part in (".", "..") for part in full_name.split("/")):
        raise ValueError(f"not a valid owner/name: {full_name!r}")
    return f"/repos/{full_name}"


class GitHub:
    def __init__(
        self,
        token: str | None = None,
        *,
        base_url: str = "https://api.github.com",
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.time,
        max_wait: float = 90.0,
        max_attempts: int = 4,
        timeout: float = 30.0,
    ):
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": f"repo-scout/{__version__}",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self.authenticated = bool(token)
        self._client = httpx.Client(
            base_url=base_url, headers=headers, timeout=timeout, transport=transport, follow_redirects=True
        )
        self._sleep = sleep
        self._clock = clock
        self._max_wait = max_wait
        self._max_attempts = max_attempts

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> GitHub:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    # ----- transport -----

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        accept: str | None = None,
        ok: tuple[int, ...] = (200,),
        missing_ok: bool = False,
    ) -> httpx.Response | None:
        headers = {"Accept": accept} if accept else None
        for attempt in range(1, self._max_attempts + 1):
            last = attempt == self._max_attempts
            try:
                response = self._client.request(method, path, params=params, json=json, headers=headers)
            except httpx.TransportError as exc:
                if last:
                    raise GitHubError(f"could not reach GitHub for {method} {path} ({type(exc).__name__})") from exc
                self._sleep(min(2.0**attempt, 10.0))
                continue
            if response.status_code in ok:
                return response
            if missing_ok and response.status_code == 404:
                return None
            wait = self._rate_limit_wait(response)
            if wait is not None:
                if wait > self._max_wait or last:
                    hint = "" if self.authenticated else " Set GITHUB_TOKEN to raise the limit."
                    raise RateLimited(
                        f"GitHub rate limit reached on {method} {path}; it resets in about {int(wait)} s.{hint}",
                        response.status_code,
                    )
                self._sleep(wait)
                continue
            if response.status_code >= 500 and not last:
                self._sleep(min(2.0**attempt, 10.0))
                continue
            raise GitHubError(self._describe(method, path, response), response.status_code)
        raise AssertionError("unreachable")

    def _rate_limit_wait(self, response: httpx.Response) -> float | None:
        """Seconds to wait if this response is a rate-limit refusal, else None."""
        if response.status_code not in (403, 429):
            return None
        retry_after = response.headers.get("retry-after")
        if retry_after:
            try:
                return max(1.0, float(retry_after))
            except ValueError:
                pass
        if response.headers.get("x-ratelimit-remaining") == "0":
            try:
                return max(1.0, float(response.headers["x-ratelimit-reset"]) - self._clock() + 1.0)
            except (KeyError, ValueError):
                return 60.0
        return None

    @staticmethod
    def _describe(method: str, path: str, response: httpx.Response) -> str:
        detail = ""
        try:
            body = response.json()
        except ValueError:
            body = None
        if isinstance(body, dict):
            detail = str(body.get("message") or "")
            errors = body.get("errors")
            if isinstance(errors, list) and errors:
                parts = [e.get("message") or e.get("code") or "" if isinstance(e, dict) else str(e) for e in errors]
                detail += " (" + "; ".join(part for part in parts if part) + ")"
        return f"GitHub {method} {path} returned {response.status_code}: {detail or 'no detail'}"

    # ----- read -----

    def search_repos(self, query: str, *, sort: str = "stars", per_page: int = 30) -> list[dict[str, Any]]:
        response = self._request(
            "GET", "/search/repositories", params={"q": query, "sort": sort, "order": "desc", "per_page": per_page}
        )
        items = response.json().get("items")
        return items if isinstance(items, list) else []

    def repo(self, full_name: str) -> dict[str, Any] | None:
        response = self._request("GET", _repo_path(full_name), missing_ok=True)
        return response.json() if response is not None else None

    def readme(self, full_name: str) -> str | None:
        response = self._request(
            "GET", _repo_path(full_name) + "/readme", accept="application/vnd.github.raw+json", missing_ok=True
        )
        return response.text if response is not None else None

    def languages(self, full_name: str) -> dict[str, int]:
        """Bytes of code per language, as GitHub counts them."""
        response = self._request("GET", _repo_path(full_name) + "/languages", missing_ok=True)
        data = response.json() if response is not None else {}
        if not isinstance(data, dict):
            return {}
        return {name: int(size) for name, size in data.items() if isinstance(size, (int, float))}

    def is_empty(self, full_name: str) -> bool:
        """True when the repository exists and has no commits (GitHub answers 409 for those)."""
        response = self._request("GET", _repo_path(full_name) + "/commits", params={"per_page": 1}, ok=(200, 409))
        return response.status_code == 409

    def user(self) -> GitHubUser:
        response = self._request("GET", "/user")
        data = response.json()
        header = response.headers.get("x-oauth-scopes")
        scopes = tuple(part.strip() for part in header.split(",") if part.strip()) if header is not None else None
        return GitHubUser(login=data["login"], id=int(data["id"]), name=data.get("name"), scopes=scopes)

    def rate_limit(self) -> dict[str, Any]:
        return self._request("GET", "/rate_limit").json().get("resources", {})

    # ----- write -----

    def create_repo(
        self, name: str, *, description: str, homepage: str | None = None, private: bool = False
    ) -> dict[str, Any]:
        """Create a repository owned by the token's user. Needs the `public_repo` scope (or `repo` if private)."""
        payload: dict[str, Any] = {
            "name": name,
            "description": description[:350],
            "private": private,
            "has_issues": False,
            "has_projects": False,
            "has_wiki": False,
            "auto_init": False,
        }
        if homepage:
            payload["homepage"] = homepage
        return self._request("POST", "/user/repos", json=payload, ok=(201,)).json()

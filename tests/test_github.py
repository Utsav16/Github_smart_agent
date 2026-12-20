import json

import httpx
import pytest

from repo_scout.github import API_VERSION, GitHub, GitHubError, RateLimited

TOKEN = "ghp_secret_value"


def client(handler, **kwargs) -> tuple[GitHub, list[float]]:
    sleeps: list[float] = []
    gh = GitHub(TOKEN, transport=httpx.MockTransport(handler), sleep=sleeps.append, clock=lambda: 1000.0, **kwargs)
    return gh, sleeps


def test_search_sends_auth_version_and_query():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["headers"] = request.headers
        seen["params"] = dict(request.url.params)
        return httpx.Response(200, json={"items": [{"id": 1}]})

    gh, _ = client(handler)
    assert gh.search_repos("topic:rag stars:>=200", per_page=30) == [{"id": 1}]
    assert seen["headers"]["authorization"] == f"Bearer {TOKEN}"
    assert seen["headers"]["x-github-api-version"] == API_VERSION
    assert seen["params"] == {"q": "topic:rag stars:>=200", "sort": "stars", "order": "desc", "per_page": "30"}


def test_no_token_means_no_authorization_header():
    def handler(request: httpx.Request) -> httpx.Response:
        assert "authorization" not in request.headers
        return httpx.Response(200, json={"items": []})

    gh = GitHub(None, transport=httpx.MockTransport(handler))
    assert gh.search_repos("x") == [] and gh.authenticated is False


def test_rate_limit_waits_until_reset_then_retries():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(403, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1030"}, json={})
        return httpx.Response(200, json={"items": []})

    gh, sleeps = client(handler)
    gh.search_repos("x")
    assert sleeps == [31.0] and len(calls) == 2  # reset (1030) - now (1000) + 1


def test_retry_after_header_is_honoured():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(429, headers={"retry-after": "7"}) if len(calls) == 1 else httpx.Response(200, json={})

    gh, sleeps = client(handler)
    gh.languages("a/b")
    assert sleeps == [7.0]


def test_a_wait_longer_than_allowed_raises_instead_of_sleeping():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "4600"}, json={})

    gh, sleeps = client(handler, max_wait=90)
    with pytest.raises(RateLimited, match="resets in about 3601 s"):
        gh.languages("a/b")
    assert sleeps == []


def test_plain_403_is_an_error_not_a_wait():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"message": "Resource not accessible by personal access token"})

    gh, sleeps = client(handler)
    with pytest.raises(GitHubError, match="403: Resource not accessible") as caught:
        gh.user()
    assert not isinstance(caught.value, RateLimited) and sleeps == []
    assert TOKEN not in str(caught.value)


def test_server_errors_are_retried():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(502) if len(calls) < 3 else httpx.Response(200, json={"Python": 10})

    gh, sleeps = client(handler)
    assert gh.languages("a/b") == {"Python": 10}
    assert len(sleeps) == 2


def test_readme_languages_and_repo_handle_missing():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/readme"):
            assert request.headers["accept"] == "application/vnd.github.raw+json"
        return httpx.Response(404, json={"message": "Not Found"})

    gh, _ = client(handler)
    assert gh.readme("a/b") is None
    assert gh.languages("a/b") == {}
    assert gh.repo("a/b") is None


def test_invalid_repository_names_never_reach_the_network():
    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("no request expected")

    gh, _ = client(handler)
    for bad in ("../../user", "../user", "a/b/c", "a b/c", "nameonly"):
        with pytest.raises(ValueError):
            gh.readme(bad)


def test_user_reports_scopes_and_noreply_address():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={"x-oauth-scopes": "public_repo, read:user"}, json={"login": "utsav", "id": 42, "name": None}
        )

    gh, _ = client(handler)
    user = gh.user()
    assert user.login == "utsav" and user.scopes == ("public_repo", "read:user")
    assert user.noreply_email == "42+utsav@users.noreply.github.com"


def test_fine_grained_token_has_unknown_scopes():
    gh, _ = client(lambda request: httpx.Response(200, json={"login": "u", "id": 1}))
    assert gh.user().scopes is None


def test_create_repo_payload_and_empty_check():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            seen["path"] = request.url.path
            seen["body"] = json.loads(request.content)
            return httpx.Response(201, json={"clone_url": "https://github.com/u/x-study.git", "html_url": "https://github.com/u/x-study"})
        return httpx.Response(409, json={"message": "Git Repository is empty."})

    gh, _ = client(handler)
    created = gh.create_repo("x-study", description="d" * 500, homepage="https://github.com/a/x")
    assert created["html_url"] == "https://github.com/u/x-study"
    assert seen["path"] == "/user/repos"
    assert seen["body"]["name"] == "x-study" and seen["body"]["private"] is False
    assert seen["body"]["auto_init"] is False and len(seen["body"]["description"]) == 350
    assert seen["body"]["homepage"] == "https://github.com/a/x"
    assert gh.is_empty("u/x-study") is True


def test_name_conflict_on_create_is_reported():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(422, json={"message": "Repository creation failed.", "errors": [{"message": "name already exists on this account"}]})

    gh, _ = client(handler)
    with pytest.raises(GitHubError, match="name already exists"):
        gh.create_repo("x", description="d")

"""Publishing study copies to GitHub. Nothing is ever force-pushed, and a repository that
already has commits is never written to."""

from __future__ import annotations

from .config import Settings
from .github import GitHub, GitHubUser
from .gitutil import is_repo, push
from .ledger import Entry, Ledger


class PublishError(RuntimeError):
    pass


def _empty_target(
    gh: GitHub, user: GitHubUser, name: str, *, description: str, homepage: str | None, private: bool
) -> tuple[str, str]:
    """(clone URL, page URL) of a repository with no commits: a new one, or an existing empty one
    left behind by an earlier attempt."""
    full_name = f"{user.login}/{name}"
    existing = gh.repo(full_name)
    if existing is None:
        created = gh.create_repo(name, description=description, homepage=homepage, private=private)
        return created["clone_url"], created["html_url"]
    if gh.is_empty(full_name):
        return existing["clone_url"], existing["html_url"]
    raise PublishError(
        f"github.com/{full_name} already exists and has commits, so nothing was pushed. "
        "Rename or delete it on GitHub, then publish again."
    )


def publish_study(
    entry: Entry,
    *,
    settings: Settings,
    ledger: Ledger,
    gh: GitHub,
    user: GitHubUser,
    token: str,
    private: bool = False,
) -> str:
    """Create the GitHub repository for one study copy and push it. Returns its URL."""
    if entry.published_url:
        return entry.published_url
    path = settings.root / entry.local_path
    if not is_repo(path):
        raise PublishError(f"{path} is missing. Study {entry.repo} again before publishing.")
    clone_url, page_url = _empty_target(
        gh,
        user,
        entry.study_repo,
        description=f"Study copy of {entry.repo} with my learning notes. Original: {entry.url}",
        homepage=entry.url,
        private=private,
    )
    push(path, clone_url, token)
    ledger.mark_published(entry.study_repo, page_url)
    ledger.save()
    return page_url

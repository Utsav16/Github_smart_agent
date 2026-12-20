"""Thin wrappers around the git command line.

Secrets never appear in command arguments or in git config files: the GitHub token is passed
to the child process through environment variables that git reads as one-off configuration.
"""

from __future__ import annotations

import base64
import os
import shutil
import stat
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

SNAPSHOT_BRANCH = "repo-scout-snapshot"

# Applied to every call: never consult a credential helper (it could open a login window and
# hang), no background housekeeping (it keeps files locked on Windows), allow long paths.
_FLAGS = ["-c", "credential.helper=", "-c", "gc.auto=0", "-c", "maintenance.auto=false", "-c", "core.longpaths=true"]


class GitError(RuntimeError):
    pass


@dataclass(frozen=True)
class Identity:
    name: str
    email: str


def _environment(identity: Identity | None, token: str | None) -> dict[str, str]:
    env = dict(os.environ)
    env.update({"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GIT_LFS_SKIP_SMUDGE": "1"})
    if identity:
        env.update(
            {
                "GIT_AUTHOR_NAME": identity.name,
                "GIT_AUTHOR_EMAIL": identity.email,
                "GIT_COMMITTER_NAME": identity.name,
                "GIT_COMMITTER_EMAIL": identity.email,
            }
        )
    if token:
        basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        env.update(
            {
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
                "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {basic}",
            }
        )
    return env


def _scrub(text: str, token: str | None) -> str:
    if token:
        text = text.replace(token, "***")
        text = text.replace(base64.b64encode(f"x-access-token:{token}".encode()).decode(), "***")
    return text


def _run(
    args: tuple[str, ...], cwd: Path, identity: Identity | None, token: str | None, timeout: float
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["git", *_FLAGS, *args],
            cwd=str(cwd),
            env=_environment(identity, token),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise GitError("git is not installed or not on PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise GitError(f"git {args[0]} timed out after {int(timeout)} s") from exc


def git(
    *args: str,
    cwd: Path,
    identity: Identity | None = None,
    token: str | None = None,
    check: bool = True,
    timeout: float = 900,
) -> str:
    """Run git and return its standard output. Raises GitError on failure when `check` is set."""
    result = _run(args, cwd, identity, token, timeout)
    if check and result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()[-700:]
        raise GitError(f"git {args[0]} failed: {_scrub(detail, token)}")
    return result.stdout.strip()


def version() -> str | None:
    try:
        return git("--version", cwd=Path.cwd())
    except GitError:
        return None


def is_repo(path: Path) -> bool:
    return (path / ".git").exists()


def configured_identity(cwd: Path) -> Identity | None:
    """The name and email git itself would use here, if both are set."""
    name = git("config", "--get", "user.name", cwd=cwd, check=False)
    email = git("config", "--get", "user.email", cwd=cwd, check=False)
    return Identity(name, email) if name and email else None


def clone_snapshot(url: str, dest: Path, timeout: float = 1800) -> tuple[str, str]:
    """Shallow-clone the default branch into `dest`. Returns (commit sha, commit date in ISO form).
    File contents are checked out byte for byte (no line-ending conversion)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    git(
        "clone", "--quiet", "--depth", "1", "--single-branch", "--no-tags",
        "-c", "core.autocrlf=false", "--", url, str(dest),  # "--": a URL can never be read as an option
        cwd=dest.parent, timeout=timeout,
    )  # fmt: skip
    return git("rev-parse", "HEAD", cwd=dest), git("log", "-1", "--format=%cI", cwd=dest)


def start_snapshot_history(
    repo: Path, identity: Identity, message_for: Callable[[list[str]], str], remove: tuple[str, ...] = ()
) -> list[str]:
    """Replace the cloned history with one root commit that holds the upstream tree.

    The commit is built from the index of the clone, so file modes and symlinks stay exactly
    as upstream has them. Paths in `remove` are left out; `message_for` gets the list of paths
    that were really removed and returns the commit message. Returns that list.
    The result is a branch named `main` with no remote.
    """
    upstream_branch = git("rev-parse", "--abbrev-ref", "HEAD", cwd=repo)
    git("checkout", "--quiet", "--orphan", SNAPSHOT_BRANCH, cwd=repo)
    removed: list[str] = []
    for path in remove:
        if git("ls-files", "--", path, cwd=repo):
            git("rm", "-r", "--quiet", "-f", "--", path, cwd=repo)
            removed.append(path)
    git("commit", "--quiet", "-m", message_for(removed), cwd=repo, identity=identity)
    git("branch", "-D", upstream_branch, cwd=repo, check=False)
    git("branch", "-M", "main", cwd=repo)
    git("remote", "remove", "origin", cwd=repo, check=False)
    return removed


def commit_paths(repo: Path, paths: list[str], message: str, identity: Identity) -> None:
    # -f: the upstream .gitignore must not be able to keep the added notes out of the commit.
    git("add", "-f", "--", *paths, cwd=repo)
    git("commit", "--quiet", "-m", message, cwd=repo, identity=identity)


def push(repo: Path, url: str, token: str | None, timeout: float = 1800) -> None:
    """Push `main` to `url` and record it as `origin`. Never forces.

    The pre-push hook is skipped: when Git LFS is installed, its hook tries to upload large
    files that a study copy deliberately does not download.
    """
    if "origin" in git("remote", cwd=repo).split():
        git("remote", "set-url", "origin", url, cwd=repo)
    else:
        git("remote", "add", "origin", url, cwd=repo)
    git("push", "--quiet", "-u", "--no-verify", "origin", "main:main", cwd=repo, token=token, timeout=timeout)


def remove_tree(path: Path, attempts: int = 6) -> bool:
    """Delete a folder, including git's read-only object files. Returns False if it could not
    be removed. On Windows a virus scanner or indexer can hold new files open for a moment,
    so a locked folder is retried for a few seconds before giving up."""

    def _make_writable(func, target, _info):  # noqa: ANN001
        os.chmod(target, stat.S_IWRITE)
        func(target)

    for attempt in range(attempts):
        try:
            if sys.version_info >= (3, 12):
                shutil.rmtree(path, onexc=_make_writable)
            else:
                shutil.rmtree(path, onerror=_make_writable)
        except OSError:
            time.sleep(0.2 * 2**attempt)
        if not path.exists():
            return True
    return False

"""Command line for repo-scout."""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import httpx

from . import __version__, gitutil
from .config import ConfigError, Settings, load_settings
from .github import GitHub, GitHubError, GitHubUser
from .gitutil import GitError, Identity
from .ledger import Ledger, LedgerError
from .llm import ClaudeLLM, LLMError, LLMFatal
from .pipeline import ScoutResult, load_picks, save_run, scout
from .publish import PublishError, publish_study
from .report import render_report
from .selection import Pick
from .study import StudyError, study
from .taxonomy import Taxonomy, TaxonomyError, load_taxonomy

KEY_HELP = "Put it in the .env file in the project folder (see .env.example)."


def say(message: str = "") -> None:
    print(message, flush=True)


def _open(args: argparse.Namespace) -> tuple[Settings, Taxonomy, Ledger]:
    settings = load_settings(Path(args.home) if args.home else None)
    return settings, load_taxonomy(settings.root), Ledger.load(settings.ledger_path)


def _github(settings: Settings) -> GitHub:
    return GitHub(settings.github_token)


def _llm(settings: Settings) -> ClaudeLLM:
    if not settings.anthropic_api_key:
        raise ConfigError(f"ANTHROPIC_API_KEY is not set. {KEY_HELP}")
    return ClaudeLLM(settings.anthropic_api_key, effort=settings.effort)


def _token(settings: Settings) -> str:
    if not settings.github_token:
        raise ConfigError(f"GITHUB_TOKEN is not set. {KEY_HELP}")
    return settings.github_token


def resolve_identity(settings: Settings, user: GitHubUser | None) -> Identity:
    """Who commits are made as: explicit settings, else the GitHub account (with its private
    noreply address), else whatever git is configured with."""
    if settings.git_name and settings.git_email:
        return Identity(settings.git_name, settings.git_email)
    if user is not None:
        return Identity(settings.git_name or user.name or user.login, settings.git_email or user.noreply_email)
    configured = gitutil.configured_identity(settings.root)
    if configured:
        return configured
    raise ConfigError(
        "No name and email for commits. Set GITHUB_TOKEN, or REPO_SCOUT_GIT_NAME and REPO_SCOUT_GIT_EMAIL."
    )


def _identity(settings: Settings) -> Identity:
    if settings.github_token and not (settings.git_name and settings.git_email):
        with _github(settings) as gh:
            return resolve_identity(settings, gh.user())
    return resolve_identity(settings, None)


def _parse_skills(text: str | None, taxonomy: Taxonomy) -> list[str] | None:
    if not text:
        return None
    wanted = [part.strip().lower() for part in text.split(",") if part.strip()]
    unknown = [skill for skill in wanted if skill not in taxonomy.ids()]
    if unknown:
        raise ConfigError(f"unknown skill id(s): {', '.join(unknown)}. Valid ids: {', '.join(taxonomy.ids())}")
    return wanted


# ----- commands -----


def _scout(args: argparse.Namespace, settings: Settings, taxonomy: Taxonomy, ledger: Ledger, llm: ClaudeLLM | None):
    if args.shortlist:
        settings = replace(settings, shortlist_size=args.shortlist)
    if args.depth:
        settings = replace(settings, max_per_skill=args.depth)
    only = _parse_skills(args.skills, taxonomy)
    if not settings.github_token:
        say("Note: GITHUB_TOKEN is not set. GitHub allows 10 searches a minute without it, so this will be slow.")
    now = datetime.now(timezone.utc)
    headers = {"User-Agent": f"repo-scout/{__version__}"}
    with _github(settings) as gh, httpx.Client(timeout=60, headers=headers, follow_redirects=True) as http:
        result = scout(
            settings=settings, taxonomy=taxonomy, ledger=ledger, gh=gh, http=http, llm=llm,
            count=args.count, now=now, only_skills=only, progress=say,
        )  # fmt: skip
    usage = llm.usage.describe() if llm else "no model calls"
    report = render_report(result, settings=settings, taxonomy=taxonomy, ledger=ledger, now=now, usage=usage)
    run_dir = save_run(settings, now, report, result.picks)
    _summarise(result, taxonomy, run_dir)
    return result, run_dir


def _summarise(result: ScoutResult, taxonomy: Taxonomy, run_dir: Path) -> None:
    say()
    if not result.judged:
        say(f"Shortlisted {len(result.shortlist)} of {result.found:,} repositories. No model was asked.")
    elif not result.picks:
        say("Nothing was picked. The report explains why each judged repository was passed over.")
    else:
        say(f"Picked {len(result.picks)}:")
        for index, pick in enumerate(result.picks, 1):
            c = pick.assessed.candidate
            new = ", ".join(taxonomy.name(skill) for skill in pick.new_skills)
            say(f"  {index}. {c.full_name} ({c.stars:,} stars). New for you: {new}")
    say(f"Report: {run_dir / 'report.md'}")


def cmd_scout(args: argparse.Namespace) -> int:
    settings, taxonomy, ledger = _open(args)
    llm = None if args.no_judge else _llm(settings)
    _scout(args, settings, taxonomy, ledger, llm)
    if llm:
        say(f"Model usage: {llm.usage.describe()}")
        say("Next: `repo-scout study` to build the study copies.")
    return 0


def _study_picks(
    picks: list[Pick], settings: Settings, taxonomy: Taxonomy, ledger: Ledger, llm: ClaudeLLM
) -> tuple[list[str], int]:
    """Study each pick. Returns (names of study repos made, number of failures)."""
    identity = _identity(settings)
    say(f"Commits will be made as {identity.name} <{identity.email}>")
    made: list[str] = []
    failures = 0
    for pick in picks:
        name = pick.assessed.candidate.full_name
        say(f"Studying {name}")
        try:
            result = study(
                pick, settings=settings, taxonomy=taxonomy, ledger=ledger, llm=llm, identity=identity,
                now=datetime.now(timezone.utc), progress=say,
            )  # fmt: skip
        except (GitError, LLMError, StudyError, OSError) as exc:
            failures += 1
            say(f"  failed: {exc}")
            if isinstance(exc, LLMFatal):
                break
            continue
        made.append(result.entry.study_repo)
        say(f"  done: {result.path} ({result.files_read} files read)")
    return made, failures


def cmd_study(args: argparse.Namespace) -> int:
    settings, taxonomy, ledger = _open(args)
    try:
        run_dir, picks = load_picks(settings, args.run)
    except FileNotFoundError as exc:
        raise ConfigError(str(exc)) from exc
    picks = [pick for pick in picks if pick.assessed.candidate.id not in ledger.seen_ids()]
    if args.top:
        picks = picks[: args.top]
    if not picks:
        say(f"Nothing left to study in {run_dir.name}. Run `repo-scout scout` for new picks.")
        return 0
    llm = _llm(settings)
    made, failures = _study_picks(picks, settings, taxonomy, ledger, llm)
    say(f"Model usage: {llm.usage.describe()}")
    if made:
        say("Review the notes in workspace/, then publish with: repo-scout publish " + " ".join(made))
    return 1 if failures else 0


def _publish(names: list[str], settings: Settings, ledger: Ledger, private: bool) -> int:
    token = _token(settings)
    failures = 0
    with _github(settings) as gh:
        user = gh.user()
        for name in names:
            entry = ledger.find(name)
            if entry is None:
                failures += 1
                say(f"{name}: not in the ledger. `repo-scout status` lists what has been studied.")
                continue
            try:
                url = publish_study(entry, settings=settings, ledger=ledger, gh=gh, user=user, token=token, private=private)
            except (PublishError, GitHubError, GitError) as exc:
                failures += 1
                say(f"{entry.study_repo}: failed: {exc}")
                continue
            say(f"{entry.study_repo}: {url}")
    return failures


def cmd_publish(args: argparse.Namespace) -> int:
    settings, _taxonomy, ledger = _open(args)
    names = list(args.names)
    if args.all:
        names = [entry.study_repo for entry in ledger.entries if not entry.published_url]
        if not names:
            say("Everything studied is already published.")
            return 0
    if not names:
        raise ConfigError("name the study repositories to publish, or pass --all")
    return 1 if _publish(names, settings, ledger, args.private) else 0


def cmd_run(args: argparse.Namespace) -> int:
    settings, taxonomy, ledger = _open(args)
    llm = _llm(settings)
    if args.publish:
        _token(settings)
    args.no_judge = False
    result, _run_dir = _scout(args, settings, taxonomy, ledger, llm)
    if not result.picks:
        return 0
    made, failures = _study_picks(result.picks, settings, taxonomy, ledger, llm)
    say(f"Model usage: {llm.usage.describe()}")
    if made and args.publish:
        failures += _publish(made, settings, ledger, args.private)
    elif made:
        say("Review the notes in workspace/, then publish with: repo-scout publish " + " ".join(made))
    return 1 if failures else 0


def cmd_status(args: argparse.Namespace) -> int:
    settings, taxonomy, ledger = _open(args)
    if not ledger.entries:
        say("Nothing studied yet.")
    for entry in ledger.entries:
        where = entry.published_url or f"{entry.local_path} (not published)"
        skills = ", ".join(taxonomy.name(skill) for skill in entry.skills + entry.extra_skills)
        say(f"{entry.studied_at}  {entry.repo} -> {where}")
        say(f"            {skills}")
    coverage = ledger.coverage()
    open_skills = [s.name for s in taxonomy.skills if coverage.get(s.id, 0.0) < settings.max_per_skill]
    say()
    say(f"Skills covered: {len(taxonomy.skills) - len(open_skills)} of {len(taxonomy.skills)}")
    if open_skills:
        say("Still open: " + ", ".join(open_skills))
    else:
        say("Every skill has a project. Use `--depth 2` on scout or run to allow a second project per skill.")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    settings, taxonomy, ledger = _open(args)
    problems = 0

    def check(ok: bool, text: str) -> None:
        nonlocal problems
        problems += 0 if ok else 1
        say(f"[{'ok' if ok else 'MISSING'}] {text}")

    say(f"Project folder: {settings.root}")
    git_version = gitutil.version()
    check(git_version is not None, git_version or "git is not installed or not on PATH")

    user: GitHubUser | None = None
    if not settings.github_token:
        check(False, f"GITHUB_TOKEN is not set. {KEY_HELP}")
    else:
        try:
            with _github(settings) as gh:
                user = gh.user()
                core = gh.rate_limit().get("core", {})
        except GitHubError as exc:
            check(False, f"GitHub token was rejected: {exc}")
        else:
            check(True, f"GitHub: signed in as {user.login} ({core.get('remaining', '?')} of {core.get('limit', '?')} requests left this hour)")
            if user.scopes is None:
                say("       This token does not report its scopes. Publishing needs permission to create repositories and to write contents.")
            else:
                can_publish = bool({"public_repo", "repo"} & set(user.scopes))
                check(can_publish, f"Token scopes: {', '.join(user.scopes) or 'none'}" + ("" if can_publish else ". Publishing needs public_repo."))

    if not settings.anthropic_api_key:
        check(False, f"ANTHROPIC_API_KEY is not set. {KEY_HELP}")
    else:
        llm = ClaudeLLM(settings.anthropic_api_key, effort=settings.effort)
        for model in dict.fromkeys([settings.judge_model, settings.study_model]):
            ok, detail = llm.can_use(model)
            check(ok, f"Claude model {model}: {detail}")

    try:
        identity = resolve_identity(settings, user)
        check(True, f"Commits will be made as {identity.name} <{identity.email}>")
    except ConfigError as exc:
        check(False, str(exc))

    say(f"Skill map: {len(taxonomy.skills)} skills. Studied so far: {len(ledger.entries)} repositories.")
    say("Everything needed is in place." if not problems else f"{problems} item(s) need attention.")
    return 1 if problems else 0


# ----- parser -----


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="repo-scout",
        description="Finds AI repositories worth studying and turns them into credited study copies with learning notes.",
    )
    parser.add_argument("--version", action="version", version=f"repo-scout {__version__}")
    parser.add_argument("--home", help="project folder (default: REPO_SCOUT_HOME, else the current folder)")
    commands = parser.add_subparsers(dest="command", required=True)

    def add_scout_options(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("--count", type=int, default=3, help="how many repositories to pick (default 3)")
        sub.add_argument("--skills", help="comma-separated skill ids to focus on (default: every open skill)")
        sub.add_argument("--shortlist", type=int, help="how many repositories Claude judges (default 40)")
        sub.add_argument("--depth", type=int, help="projects allowed per skill before it counts as covered (default 1)")

    sub = commands.add_parser("doctor", help="check keys, access and setup")
    sub.set_defaults(handler=cmd_doctor)

    sub = commands.add_parser("scout", help="search GitHub, judge candidates and pick what to study next")
    add_scout_options(sub)
    sub.add_argument("--no-judge", action="store_true", help="stop after the shortlist; needs no Claude key")
    sub.set_defaults(handler=cmd_scout)

    sub = commands.add_parser("study", help="build study copies for the picks of the latest scout run")
    sub.add_argument("--run", help="name of a folder under runs/ (default: the latest)")
    sub.add_argument("--top", type=int, help="study only the first N picks")
    sub.set_defaults(handler=cmd_study)

    sub = commands.add_parser("publish", help="create GitHub repositories for study copies and push them")
    sub.add_argument("names", nargs="*", help="study repository names, as shown by `status`")
    sub.add_argument("--all", action="store_true", help="publish everything not yet published")
    sub.add_argument("--private", action="store_true", help="create private repositories (token needs the repo scope)")
    sub.set_defaults(handler=cmd_publish)

    sub = commands.add_parser("run", help="scout, then study the picks; with --publish also push them")
    add_scout_options(sub)
    sub.add_argument("--publish", action="store_true", help="push the study copies to GitHub without a review step")
    sub.add_argument("--private", action="store_true", help="with --publish: create private repositories")
    sub.set_defaults(handler=cmd_run)

    sub = commands.add_parser("status", help="show what has been studied and which skills are still open")
    sub.set_defaults(handler=cmd_status)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # a Windows console may not be able to print every character
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except (ConfigError, TaxonomyError, LedgerError, GitHubError, LLMError, GitError, StudyError, PublishError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("stopped", file=sys.stderr)
        return 130

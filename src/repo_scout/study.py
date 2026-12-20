"""Turn one selected repository into a study copy in the workspace.

A study copy is a new git history with two commits: the upstream files as they were at one
commit, then the learning notes and a credit notice. Nothing is pushed here.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import gitutil
from .analysis import analyse, plan_files
from .codebase import inventory, read_files, uses_lfs
from .config import Settings
from .ledger import Entry, Ledger
from .llm import LLM
from .models import Candidate
from .render import (
    Provenance,
    apply_banner,
    choose_name,
    find_licence_file,
    find_readme,
    render_learning,
    render_notes,
)
from .selection import Pick
from .taxonomy import Taxonomy

REMOVED_FROM_COPY = (".github/workflows",)  # upstream CI must not start running in the learner's account


class StudyError(RuntimeError):
    pass


@dataclass
class StudyResult:
    entry: Entry
    path: Path
    files_read: int
    dropped_references: int


def _safe(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", text).strip("-.") or "repo"


def study_repo_name(candidate: Candidate, taken: set[str]) -> str:
    """`<name>-study`, or `<owner>-<name>-study` when that is taken. `taken` holds lowercase names."""
    name = f"{_safe(candidate.name)[:90]}-study"
    if name.lower() in taken:
        name = f"{_safe(candidate.owner)[:40]}-{_safe(candidate.name)[:50]}-study"
    return name


def _import_message(candidate: Candidate, sha: str, commit_date: str, removed: list[str]) -> str:
    changed = f", except that {', '.join(removed)} was removed" if removed else ""
    return (
        f"Import snapshot of {candidate.full_name}@{sha[:7]}\n\n"
        f"Source: {candidate.html_url}\n"
        f"Commit: {sha} ({commit_date})\n"
        f"Licence: {candidate.license}\n\n"
        f"This commit holds the upstream files as they are{changed}.\n"
        "All code is the work of the original authors.\n"
    )


def study(
    pick: Pick,
    *,
    settings: Settings,
    taxonomy: Taxonomy,
    ledger: Ledger,
    llm: LLM,
    identity: gitutil.Identity,
    now: datetime,
    progress: Callable[[str], None] = lambda _msg: None,
) -> StudyResult:
    assessed = pick.assessed
    candidate = assessed.candidate
    if candidate.id in ledger.seen_ids() or candidate.full_name.lower() in ledger.seen_names():
        raise StudyError(f"{candidate.full_name} was already studied")

    workspace = settings.workspace_dir
    workspace.mkdir(parents=True, exist_ok=True)
    taken = ledger.study_repo_names() | {entry.name.lower() for entry in workspace.iterdir()}
    name = study_repo_name(candidate, taken)
    dest = workspace / name
    if dest.exists():
        raise StudyError(f"{dest} already exists. Remove it to study {candidate.full_name} again.")

    try:
        progress(f"  cloning {candidate.full_name}")
        sha, commit_iso = gitutil.clone_snapshot(candidate.clone_url, dest)
        commit_date = commit_iso[:10]
        removed = gitutil.start_snapshot_history(
            dest,
            identity,
            lambda gone: _import_message(candidate, sha, commit_date, gone),
            REMOVED_FROM_COPY,
        )

        files = inventory(dest)
        readme_path = find_readme(dest)
        readme = readme_path.read_text(encoding="utf-8", errors="replace") if readme_path else None

        progress("  choosing which files to read")
        paths = plan_files(llm, settings, assessed, files, readme)
        contents = read_files(dest, paths, settings.per_file_chars, settings.total_file_chars)
        progress(f"  analysing {len(contents)} files")
        analysis, dropped = analyse(
            llm, settings, taxonomy, assessed, sha, files, readme, contents, ledger.lessons()
        )

        provenance = Provenance(
            full_name=candidate.full_name,
            url=candidate.html_url,
            sha=sha,
            commit_date=commit_date,
            licence=candidate.license or "unknown",
            licence_file=find_licence_file(dest),
            workflows_removed=bool(removed),
            learning_file=choose_name(dest, "LEARNING.md", "STUDY_LEARNING.md"),
            notes_file=choose_name(dest, "NOTES.md", "STUDY_NOTES.md"),
            lfs_skipped=uses_lfs(dest, files),
        )
        (dest / provenance.learning_file).write_text(
            render_learning(analysis, assessed, provenance, taxonomy), encoding="utf-8", newline="\n"
        )
        (dest / provenance.notes_file).write_text(
            render_notes(
                analysis,
                assessed,
                provenance,
                files_read=len(contents),
                files_total=len(files),
                dropped_references=dropped,
                model=settings.study_model,
                generated_on=now.date().isoformat(),
            ),
            encoding="utf-8",
            newline="\n",
        )
        readme_file = apply_banner(dest, provenance)
        gitutil.commit_paths(
            dest,
            [provenance.learning_file, provenance.notes_file, readme_file],
            "Add learning notes and study-copy notice",
            identity,
        )
    except BaseException:
        if not gitutil.remove_tree(dest):  # only the folder this call created
            progress(f"  could not remove the unfinished copy at {dest}; delete it by hand")
        raise

    entry = Entry(
        repo=candidate.full_name,
        repo_id=candidate.id,
        url=candidate.html_url,
        sha=sha,
        studied_at=now.date().isoformat(),
        skills=list(assessed.judgment.skills),
        extra_skills=list(assessed.judgment.extra_skills),
        lessons=analysis.lessons or list(assessed.judgment.lessons),
        study_repo=name,
        local_path=f"workspace/{name}",
    )
    ledger.add(entry)
    ledger.save()
    return StudyResult(entry, dest, len(contents), dropped)

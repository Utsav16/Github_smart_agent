"""Turning an analysis into the files added to a study copy: the credit notice, LEARNING.md and NOTES.md."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .analysis import Analysis
from .judge import Assessed, describe_languages
from .taxonomy import Taxonomy

README_FOLDERS = (".github", "", "docs")  # the order in which GitHub looks for a README to display
_MARKDOWN = (".md", ".markdown")
_LICENCE_STEMS = ("license", "licence", "copying", "unlicense")


@dataclass(frozen=True)
class Provenance:
    """Where a study copy came from."""

    full_name: str
    url: str
    sha: str
    commit_date: str  # YYYY-MM-DD
    licence: str
    licence_file: str | None
    workflows_removed: bool
    learning_file: str
    notes_file: str
    lfs_skipped: bool = False  # upstream keeps large files in Git LFS; the copy holds only their pointers


def choose_name(root: Path, preferred: str, fallback: str) -> str:
    """`preferred`, unless the repository already has a file of that name (compared without case,
    as Windows and macOS do). Upstream files are never overwritten."""
    existing = {entry.name.lower() for entry in root.iterdir()}
    for name in (preferred, fallback):
        if name.lower() not in existing:
            return name
    raise FileExistsError(f"both {preferred} and {fallback} already exist in the repository")


def find_licence_file(root: Path) -> str | None:
    for entry in sorted(root.iterdir(), key=lambda item: item.name.lower()):
        if entry.is_file() and entry.name.lower().split(".")[0] in _LICENCE_STEMS:
            return entry.name
    return None


def find_readme(root: Path) -> Path | None:
    """The README GitHub would show on the repository page, preferring Markdown within a folder."""
    for folder_name in README_FOLDERS:
        folder = root / folder_name if folder_name else root
        if not folder.is_dir():
            continue
        matches = sorted(
            (entry for entry in folder.iterdir() if entry.is_file() and entry.name.lower().split(".")[0] == "readme"),
            key=lambda entry: entry.name.lower(),
        )
        if matches:
            markdown = [entry for entry in matches if entry.suffix.lower() in _MARKDOWN]
            return (markdown or matches)[0]
    return None


def _licence_phrase(p: Provenance, code: bool) -> str:
    if p.licence_file:
        name = f"`{p.licence_file}`" if code else p.licence_file
        return f"{p.licence}, see {name}"
    return f"{p.licence}, see the original repository"


def _differences(p: Provenance) -> str:
    """Sentences on how the copy differs from upstream, each with a leading space."""
    text = " The upstream CI workflows were removed from this copy." if p.workflows_removed else ""
    if p.lfs_skipped:
        text += " Files that upstream stores with Git LFS are not included; only their pointers are."
    return text


def banner_markdown(p: Provenance, link_prefix: str = "") -> str:
    workflows = _differences(p)
    return (
        f"> **Study copy.** This repository is a snapshot of [{p.full_name}]({p.url}) at commit "
        f"[`{p.sha[:7]}`]({p.url}/commit/{p.sha}) from {p.commit_date}, kept for learning.\n"
        f"> The code is the work of its original authors and remains under its original licence "
        f"({_licence_phrase(p, code=True)}).\n"
        f"> My additions are [`{p.learning_file}`]({link_prefix}{p.learning_file}), "
        f"[`{p.notes_file}`]({link_prefix}{p.notes_file}) and this notice, which was added to the top of "
        f"this README.{workflows}\n"
        f"> For the maintained project, its full history and its issues, go to the "
        f"[original repository]({p.url}).\n\n---\n\n"
    )


def banner_plain(p: Provenance) -> str:
    workflows = _differences(p)
    return (
        f"STUDY COPY. This repository is a snapshot of {p.full_name} ({p.url}) at commit {p.sha} "
        f"from {p.commit_date}, kept for learning.\n"
        f"The code is the work of its original authors and remains under its original licence "
        f"({_licence_phrase(p, code=False)}).\n"
        f"My additions are {p.learning_file}, {p.notes_file} and this notice, which was added to the top "
        f"of this README.{workflows}\n"
        f"For the maintained project, its full history and its issues, go to {p.url}\n\n----\n\n"
    )


def apply_banner(root: Path, provenance: Provenance) -> str:
    """Put the credit notice at the top of the README that GitHub displays, leaving the original
    bytes after it untouched. Creates README.md if there is none. Returns the README's relative path."""
    readme = find_readme(root)
    if readme is None:
        (root / "README.md").write_text(banner_markdown(provenance), encoding="utf-8", newline="\n")
        return "README.md"
    relative = readme.relative_to(root)
    prefix = "../" * (len(relative.parts) - 1)
    is_markdown = readme.suffix.lower() in _MARKDOWN
    text = banner_markdown(provenance, prefix) if is_markdown else banner_plain(provenance)
    original = readme.read_bytes()
    bom = b""
    if original.startswith(b"\xef\xbb\xbf"):
        bom, original = original[:3], original[3:]
    if b"\r\n" in original[:4000]:
        text = text.replace("\n", "\r\n")
    readme.write_bytes(bom + text.encode("utf-8") + original)
    return relative.as_posix()


def _cell(text: str) -> str:
    return " ".join(text.replace("|", "\\|").split())


def _code_list(paths: list[str]) -> str:
    return ", ".join(f"`{path}`" for path in paths)


def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {item.strip()}" for item in items if item.strip())


def _numbered(items: list[str]) -> str:
    return "\n".join(f"{index}. {item.strip()}" for index, item in enumerate(items, start=1) if item.strip())


def render_learning(analysis: Analysis, assessed: Assessed, p: Provenance, taxonomy: Taxonomy) -> str:
    judgment = assessed.judgment
    skills = ", ".join(taxonomy.name(skill) for skill in judgment.skills + judgment.extra_skills)
    parts: list[str] = [
        f"# Learning notes: {assessed.candidate.name}\n",
        f"{analysis.one_liner.strip()}\n",
        f"Source: [{p.full_name}]({p.url}) at commit `{p.sha[:7]}` ({p.commit_date}). "
        f"Licence: {p.licence}. Skills practised here: {skills}.\n",
        f"Reading order, key files and setup steps are in [{p.notes_file}]({p.notes_file}).\n",
        "## The problem\n",
        f"{analysis.problem.strip()}\n",
        "## How it works\n",
        f"{analysis.how_it_works.strip()}\n",
    ]
    if analysis.architecture:
        rows = "\n".join(
            f"| {_cell(c.name)} | {_cell(c.responsibility)} | {_code_list(c.paths) or 'not located'} |"
            for c in analysis.architecture
        )
        parts.append(f"## Architecture\n\n| Component | What it does | Where |\n| --- | --- | --- |\n{rows}\n")
    if analysis.data_flow:
        parts.append(f"## Data flow\n\n{_numbered(analysis.data_flow)}\n")
    if analysis.concepts:
        blocks = []
        for concept in analysis.concepts:
            where = f" See `{concept.where}`." if concept.where else ""
            blocks.append(f"### {concept.name.strip()}\n\n{concept.explanation.strip()}{where}\n")
        parts.append("## What this project teaches\n\n" + "\n".join(blocks))
    if analysis.already_known:
        parts.append(
            "## What you already know from earlier projects\n\n"
            "These came up before and are not explained again here.\n\n"
            f"{_bullets(analysis.already_known)}\n"
        )
    if analysis.design_decisions:
        blocks = [
            f"- **{d.decision.strip()}** Why: {d.reason.strip()} Cost: {d.cost.strip()}"
            for d in analysis.design_decisions
        ]
        parts.append("## Design decisions and their cost\n\n" + "\n".join(blocks) + "\n")
    if analysis.extensions:
        blocks = []
        for index, ext in enumerate(analysis.extensions, start=1):
            start = f"\n\nStart in: {_code_list(ext.start_in)}." if ext.start_in else ""
            blocks.append(
                f"### {index}. {ext.title.strip()} ({ext.difficulty})\n\n{ext.what.strip()}\n\n"
                f"Why it matters: {ext.why_it_matters.strip()}{start}\n"
            )
        parts.append(
            "## Make it yours\n\n"
            "Reading the code is the first half. Building one of these on top is what you show and explain "
            "as your own work.\n\n" + "\n".join(blocks)
        )
    interview = [f"## Explain it in an interview\n\n### Two-minute pitch\n\n{analysis.pitch.strip()}\n"]
    if analysis.interview:
        qa = "\n\n".join(f"**{item.question.strip()}**\n\n{item.answer.strip()}" for item in analysis.interview)
        interview.append(f"### Questions to expect\n\n{qa}\n")
    parts.append("\n".join(interview))
    if analysis.limitations:
        parts.append(f"## Limitations\n\n{_bullets(analysis.limitations)}\n")
    return "\n".join(parts).rstrip() + "\n"


def render_notes(
    analysis: Analysis,
    assessed: Assessed,
    p: Provenance,
    *,
    files_read: int,
    files_total: int,
    dropped_references: int,
    model: str,
    generated_on: str,
) -> str:
    c = assessed.candidate
    facts = [
        ("Original repository", f"[{p.full_name}]({p.url})"),
        ("Snapshot commit", f"`{p.sha}` ({p.commit_date})"),
        ("Licence", p.licence + (f" (`{p.licence_file}`)" if p.licence_file else "")),
        ("Stars when studied", f"{c.stars:,}"),
        ("Languages", describe_languages(assessed.languages)),
        ("Files in snapshot", f"{files_total:,}"),
    ]
    parts: list[str] = [
        f"# Study notes: {c.name}\n",
        f"Working notes for reading the code. The explanation is in [{p.learning_file}]({p.learning_file}).\n",
        "## Facts\n\n| | |\n| --- | --- |\n" + "\n".join(f"| {key} | {_cell(value)} |" for key, value in facts) + "\n",
    ]
    if analysis.reading_order:
        steps = "\n".join(
            f"{index}. `{step.path}`: {step.look_for.strip()}" for index, step in enumerate(analysis.reading_order, 1)
        )
        parts.append(f"## Reading order\n\n{steps}\n")
    if analysis.key_files:
        rows = "\n".join(f"| `{item.path}` | {_cell(item.role)} |" for item in analysis.key_files)
        parts.append(f"## Key files\n\n| File | Role |\n| --- | --- |\n{rows}\n")
    run: list[str] = [
        "## Run it locally\n\nThese steps come from the project's own instructions. They were not executed "
        "while writing these notes.\n"
    ]
    if analysis.run_prerequisites:
        run.append(f"Prerequisites:\n\n{_bullets(analysis.run_prerequisites)}\n")
    if analysis.run_steps:
        run.append(f"Steps:\n\n{_numbered(analysis.run_steps)}\n")
    parts.append("\n".join(run))
    if analysis.self_check:
        parts.append(
            "## Check yourself\n\nYou should be able to answer these after studying the code.\n\n"
            f"{_numbered(analysis.self_check)}\n"
        )
    if analysis.glossary:
        terms = "\n".join(f"- **{item.term.strip()}**: {item.meaning.strip()}" for item in analysis.glossary)
        parts.append(f"## Glossary\n\n{terms}\n")
    if analysis.lessons:
        parts.append(f"## Lessons recorded\n\n{_bullets(analysis.lessons)}\n")
    checked = (
        f" {dropped_references} file reference(s) in the draft pointed at nothing in the repository and were removed."
        if dropped_references
        else " Every file path cited was checked against the repository."
    )
    parts.append(
        "## How these notes were made\n\n"
        f"Drafted on {generated_on} with repo-scout, using Claude ({model}), from a reading of {files_read} "
        f"of the {files_total:,} files at the snapshot commit.{checked} The draft can still be wrong about "
        "what the code does. Correct it as you study.\n"
    )
    return "\n".join(parts).rstrip() + "\n"

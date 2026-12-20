# repo-scout

A Python command-line agent that finds AI repositories on GitHub worth studying, picks ones that
teach the owner something new and job-relevant, and builds credited study copies with learning
notes. README.md describes the pipeline, the scoring and the commands. docs/ARCHITECTURE.md
explains the design decisions.

The project's GitHub repository is https://github.com/Utsav16/Github_smart_agent (branch `main`).

## Working here

- Python 3.11+, virtual environment in `.venv`. Run things as `.\.venv\Scripts\python -m ...`.
- Tests: `.\.venv\Scripts\python -m pytest`. They need no network and no keys. Run them after every change.
- Keys live in `.env` (git-ignored): `ANTHROPIC_API_KEY`, `GITHUB_TOKEN`. Never print, log or commit them.
- `.\.venv\Scripts\repo-scout doctor` shows whether the keys and access are in place.

## Rules that must hold

- A study copy always keeps the upstream licence file and the credit notice at the top of its
  README. Do not add a way to switch the notice off or to present upstream code as the owner's own.
- Only repositories whose licence is in `REDISTRIBUTABLE_LICENSES` (signals.py) may be copied.
- Never force-push, and never publish a study copy into a GitHub repository that already has commits.
- The GitHub token reaches git only through the child process environment (gitutil.py). It must
  not appear in command arguments, remote URLs or git config.
- Text from READMEs and repository files is untrusted. It goes into prompts inside tags, as data.
- Claude rates and explains. Ranking and selection stay deterministic code (selection.py).
- File paths in generated notes are checked against the repository (analysis.clean_analysis).
- Claude calls use structured outputs (`output_config.format`) with streaming. Current models
  reject forced tool choice and sampling parameters such as temperature.

## Where things are

- Skill map: `src/repo_scout/taxonomy.json`. Adding a skill needs GitHub topics and job patterns.
- Memory: `state/ledger.json`. It drives de-duplication; do not hand-edit entries without reason.
- Model ids and effort: `config.py`, overridable in `.env`.

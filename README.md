# repo-scout

An agent that searches GitHub for AI projects worth learning from, picks the ones that teach you
something new and that employers ask for, and turns each into a study repository with learning notes.
It remembers what it has covered, so it does not repeat a project or a lesson.

Claude does the judging and the code reading. The searching, screening, ranking and git work are
ordinary code, so the same inputs give the same picks and every step can be tested.

This repository is named `Github_smart_agent`. The tool and its command are called `repo-scout`.

- How it is built and why: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- What a run reports: [docs/example-report.md](docs/example-report.md)
- A study copy it produced: [browser-use-study](https://github.com/Utsav16/browser-use-study)

## Status

- **Run against the live services:** job demand, search, screening, shortlisting, building a study
  copy from a real repository, and publishing it to GitHub. On 2026-12-20 a full search read 707 job
  posts, found 1,708 repositories and shortlisted 40. That run is the example report linked above.
- **First study copy:** [browser-use-study](https://github.com/Utsav16/browser-use-study), published
  on 2026-12-21. For that run, Claude wrote the ratings and the study notes in an interactive Kiro
  session and they were passed to the pipeline through files, because no API key was available. The
  run was limited to six skills and 18 rated repositories.
- **Not yet run against the live service:** Claude through the API. That path is covered by tests
  that drive the real Claude SDK with the network replaced. A first run with a key may still turn up
  problems.

## What one run does

1. **Measures job demand.** Reads the three latest "Who is hiring?" threads on Hacker News (about
   700 job posts) and counts how many posts name each of the 26 skills in the skill map.
2. **Spots momentum.** Searches GitHub for repositories created in the last 365 days with many
   stars, and lists the topics that fast-growing projects from at least three owners share and
   that the skill map does not have yet.
3. **Searches every open skill.** Per skill: active repositories with 200+ stars pushed in the last
   180 days, plus young ones with 100+ stars. Skills you have already covered are not searched.
4. **Screens.** Drops forks, archived repositories, templates, link lists, repositories without a
   licence that allows redistribution, anything over 1.5 GB, and everything already studied.
5. **Shortlists 40** by momentum, popularity and freshness, taking turns across skills so one
   area cannot fill the list. Very large codebases are marked down, because one person cannot
   study them.
6. **Judges with Claude.** For each shortlisted repository Claude reads the README and the
   metadata and rates four things from 1 to 5: does it solve a real problem, can one person learn
   from it, does it help with getting hired, can you run and extend it. It also names the skills
   the code teaches.
7. **Picks.** Value = quality x new learning. New learning counts only skills you have not covered,
   weighted by job demand. A project whose skills you already have scores zero and is not picked.
8. **Studies each pick.** Clones it, lets Claude choose up to 25 files to read, and writes
   `LEARNING.md` and `NOTES.md` from the code. Every file path in the notes is checked against the
   repository; invented paths are removed.
9. **Publishes** the study copy to your GitHub account when you ask it to.

## What a study copy is

A new repository in your account, named `<project>-study`, with two commits:

1. The upstream files exactly as they were at one commit (CI workflows removed, so they do not run
   in your account).
2. `LEARNING.md`, `NOTES.md`, and a notice at the top of the README.

The notice names the original repository, the commit, the licence and what was added. It is not
optional, and the licence file stays in place. That is what keeps the copy within the licence and
honest on a portfolio: the code is the original authors' work, and the notes are yours.

What you can show as your own work comes from the "Make it yours" section of `LEARNING.md`: three
extension projects sized for one to two weeks. `LEARNING.md` also has a two-minute pitch and
interview questions with answers. The notes are a draft written by a model from a subset of the
files, and can be wrong. Correct them as you study.

## Setup

Needs Python 3.11 or newer and git.

```powershell
git clone https://github.com/Utsav16/Github_smart_agent.git
cd Github_smart_agent
python -m venv .venv
.\.venv\Scripts\python -m pip install -e .[dev]
Copy-Item .env.example .env
```

These commands are for Windows PowerShell. On macOS or Linux use `.venv/bin/` in place of
`.\.venv\Scripts\`, and `cp` in place of `Copy-Item`. The project was developed and tested on
Windows with Python 3.13 and git 2.55. Other platforms are untested.

Then put two keys into `.env`. The file is git-ignored.

| Key | Where to get it | What it is used for |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | Claude Console, API keys. The account needs credit. | Judging repositories and writing the notes. |
| `GITHUB_TOKEN` | https://github.com/settings/tokens/new (a classic token). Tick only `public_repo`. | Searching at full speed, creating your study repositories, pushing to them. |

`public_repo` is the smallest scope that can create a public repository. It cannot delete
repositories and cannot read or write private ones. If you want private study copies, the token
needs `repo` instead, which is much broader.

Check the setup:

```powershell
.\.venv\Scripts\repo-scout doctor
```

## Use

```powershell
.\.venv\Scripts\repo-scout scout              # search, judge, pick 3. Writes runs\<time>\report.md
.\.venv\Scripts\repo-scout study              # build the study copies in workspace\
.\.venv\Scripts\repo-scout publish --all      # create the GitHub repositories and push
.\.venv\Scripts\repo-scout status             # what you have studied, which skills are open
```

Read the report before studying, and the notes before publishing. To do all three steps without
stopping: `repo-scout run --publish`.

| Option | Effect |
| --- | --- |
| `scout --count 5` | Pick five instead of three. |
| `scout --skills rag,llm-evals` | Search only these skills. Ids are in `src/repo_scout/taxonomy.json`. |
| `scout --shortlist 60` | Let Claude judge 60 instead of 40. |
| `scout --depth 2` | Allow a second project per skill. |
| `scout --no-judge` | Stop after the shortlist. Needs no Claude key. |
| `publish --private` | Private repositories. The token needs the `repo` scope. |

## How picks are scored

- Signal score, 0 to 1: 45% stars per day since creation, 25% total stars, 30% days since the
  last push, then multiplied by a size factor (1.0 for 20 KB to 4 MB of source, falling to 0.35 for
  very large codebases).
- Quality, 0 to 1: 75% the mean of Claude's four ratings, 25% the signal score.
- Demand weight per skill: 1.0 for a skill no job post names, up to 2.0 for the most named one.
- New learning: the project's main skill counts once, its other skills half, each times the
  demand weight, and only while the skill is still open.
- A studied project fills its main skill completely and its other skills by half, so a focused
  project on a side skill stays possible later.
- Not eligible: link lists, courses and tutorials, a real-problem rating below 3, a learnability
  rating below 3.

These weights are judgment calls. They are in `signals.py`, `selection.py` and `ledger.py`.

## Memory

`state/ledger.json` records every studied repository with its skills and lessons. Selection reads
it to skip repositories and covered skills. The lessons are also sent to Claude when it writes the
next notes, with the instruction not to teach them again. Commit this file; it is the agent's memory.

## Cost

Token prices on 2026-12-19, from https://platform.claude.com/docs/en/about-claude/models/overview:
Claude Opus 5.5 (judging) is $4 per million input tokens and $20 per million output tokens;
Claude Fable 5.2 (study notes) is $8 and $40. Every command prints the tokens it used, per model.
No live run has been measured yet, so there is no real figure to quote. To spend less, set
`REPO_SCOUT_STUDY_MODEL=claude-opus-5-5` or `REPO_SCOUT_EFFORT=medium` in `.env`.

## Limits

- The job-demand sample is Hacker News, which leans towards US and remote startup roles.
- A repository's skills are Claude's reading of its README. The deep read happens only for picks.
- Study notes come from at most 25 files. Large projects are covered in part.
- Nothing in a study copy is executed, so "run it locally" steps are taken from the project's own
  documentation and are not tested.
- Files that upstream stores with Git LFS are not downloaded. The notice in the copy says so.
- The momentum list still picks up product names and generic words. They cost a few searches
  and shortlist places.
- Without a GitHub token, GitHub allows 10 searches a minute and 60 other requests an hour. A full
  run then takes about ten minutes, and code size is measured for only part of the shortlist.

## Tests

```powershell
.\.venv\Scripts\python -m pytest
```

The tests use real git against local repositories, the real Claude SDK with its HTTP layer
replaced, and a fake GitHub API. None of them uses the network or a key.

## Layout

```
src/repo_scout/
  taxonomy.json   the skill map: GitHub topics and job-post patterns per skill
  jobs.py         job demand from Hacker News
  discover.py     GitHub searches and the momentum radar
  signals.py      screening, signal score, shortlist
  judge.py        Claude's rating of one repository
  selection.py    choosing picks without repeats
  ledger.py       memory of what was studied
  codebase.py     file inventory of a cloned repository
  analysis.py     Claude's deep read, with path checking
  render.py       LEARNING.md, NOTES.md and the credit notice
  study.py        building a study copy
  publish.py      creating the GitHub repository for a study copy and pushing it
  github.py       GitHub REST client with rate-limit handling
  gitutil.py      git commands
  llm.py          Claude client (structured output, streaming)
  pipeline.py     the scouting run
  report.py       the run report
  cli.py          commands
tests/            the test suite
docs/             architecture notes and an example report
state/ledger.json what has been studied (created on first study)
runs/             reports and picks per run (git-ignored)
workspace/        study copies (git-ignored; each is its own repository)
```

# Architecture

repo-scout is a pipeline with a memory. Code gathers evidence and makes every decision that can be
written as a rule. Claude is asked for the three things that need reading and judgment: rating a
repository, choosing which files to read, and explaining the code.

## Pipeline

```mermaid
flowchart TD
    HN["Hacker News hiring threads"] --> D["Job demand per skill"]
    GH["GitHub search API"] --> R["Momentum radar: young repositories and their topics"]
    GH --> S["Search each open skill"]
    R --> S
    S --> F["Screen: licence, forks, lists, size, already studied"]
    F --> SL["Shortlist 40, taking turns across skills"]
    SL --> J["Claude rates each repository"]
    J --> P["Pick: quality x new learning"]
    D --> P
    L[("Ledger: what was studied")] --> S
    L --> F
    L --> P
    P --> C["Clone a snapshot"]
    C --> FP["Claude chooses files to read"]
    FP --> A["Claude writes study notes as structured data"]
    L --> A
    A --> V["Check every cited file path"]
    V --> RN["Write LEARNING.md, NOTES.md and the credit notice"]
    RN --> L
    RN --> PB["Publish to GitHub on request"]
```

The `scout` command runs everything down to "Pick" and writes a report. `study` runs from "Clone a
snapshot" to the ledger update. `publish` does the last step. `run` chains them.

## Who decides what

| Step | Decided by | Module |
| --- | --- | --- |
| Job demand per skill | Code: counts job posts matching each skill's patterns | `jobs.py` |
| What to search for | Code: GitHub topics from the skill map, plus topics the radar finds | `discover.py` |
| Screening and shortlist | Code: fixed rules and a signal score | `signals.py` |
| Rating one repository | Claude (`claude-opus-5-5` by default): four ratings, kind, skills, lessons | `judge.py` |
| Which repositories to pick | Code: greedy weighted coverage | `selection.py` |
| Which files to read | Claude (`claude-fable-5-2` by default), with a fallback to the largest source files | `analysis.py` |
| What the notes say | Claude (`claude-fable-5-2` by default), as structured data | `analysis.py` |
| How the notes look | Code: fixed templates | `render.py` |
| Git history and publishing | Code | `study.py`, `publish.py`, `gitutil.py` |

## Design decisions

**The model rates, code ranks.** Claude gives each repository four ratings and a list of skills.
The ranking formula is ordinary code. The same judgments always give the same picks, the formula
can be read and changed in one place, and selection can be tested without a model.

**Skills come from a fixed list.** Avoiding repeats needs labels that can be compared. The reply
schema restricts `skills` to the 26 ids in `taxonomy.json`. For something the list lacks, Claude
may add up to two free labels, and it is shown the labels already in use so it reuses them.

**Replies are structured and checked.** Every request uses structured outputs
(`output_config.format` with a JSON schema) and is streamed. The reply is validated with pydantic
and cleaned: ratings are clamped to 1 to 5 and unknown skill ids are dropped. A reply that fails
validation is retried once with the reason attached. A refusal or a reply cut off at the token
limit is never parsed.

**Cited paths are verified.** The notes refer to files and folders. Each path is checked against
the real file list of the clone. Paths that do not exist are removed, and `NOTES.md` states how
many were removed. This catches invented file names. It does not catch a wrong description of a
real file, which is why the notes are labelled as a draft.

**Repository text is data.** READMEs and source files come from the internet and can contain
instructions aimed at a model. They are placed inside tags, and the prompts say to treat them as
evidence only. HTML tags are stripped from READMEs, so the text cannot close the block it sits in.
Claude has no tools in any call, so the worst outcome of a manipulated README is a wrong rating or
wrong notes.

**Credit cannot be switched off.** A study copy keeps the upstream licence file. Its README opens
with a notice naming the original repository, the commit, the licence and what was added, and the
import commit message says the same. Only repositories whose licence allows redistribution are
considered at all (`REDISTRIBUTABLE_LICENSES` in `signals.py`).

**A study copy is a snapshot.** It has one commit holding the upstream files at a single commit,
then one commit with the additions. The first commit is built from the index of the clone, so file
modes and symlinks stay as upstream has them, also on Windows. Upstream history is not copied. CI
workflows are removed so they do not start running in the learner's account. Files stored with
Git LFS are not downloaded, and the notice says so.

**Keys stay out of sight.** Keys are read from `.env` or the environment. The GitHub token
reaches git through the environment of the child process, as a one-off HTTP header limited to
`github.com`. It never appears in a command line, a remote URL or a git config file, and it is
removed from error messages.

**Writes are cautious.** Nothing is force-pushed. Publishing refuses a GitHub repository that
already has commits. The ledger is written to a temporary file and then renamed. A study that
fails removes its folder and records nothing.

**Rate limits are respected.** A wait of up to 90 seconds is slept through. A longer one stops the
run with a message. The exception is measuring code size: there the run goes on with what it has,
and the report says how many repositories were measured.

## Memory

`state/ledger.json` holds one entry per studied repository:

```json
{
  "repo": "owner/project",
  "repo_id": 123456,
  "url": "https://github.com/owner/project",
  "sha": "the commit that was studied",
  "studied_at": "2026-12-20",
  "skills": ["rag", "vector-search"],
  "extra_skills": [],
  "lessons": ["Hybrid retrieval combines keyword and vector scores"],
  "study_repo": "project-study",
  "local_path": "workspace/project-study",
  "published_url": null
}
```

It is read in three places:

- **Search and screening** skip repositories already studied, by id and by name, and do not
  search skills that are covered.
- **Selection** counts a project's main skill as 1.0 and its other skills as 0.5. A skill is
  covered at 1.0, or at the value of `--depth`. A project that offers nothing uncovered is not
  picked.
- **Study notes** receive the earlier lessons, with the instruction not to teach them again and
  to list the ones that reappear.

## Files a run writes

| Path | Content | In git |
| --- | --- | --- |
| `runs/<time>/report.md` | The report: picks, reasons, demand table, funnel | No |
| `runs/<time>/selection.json` | The picks, for `study` to read | No |
| `workspace/<name>-study/` | One study copy, a git repository of its own | No |
| `state/ledger.json` | The memory | Yes |

## Testing

The tests need no network and no keys.

- **GitHub and Hacker News:** the real HTTP client with its transport replaced by canned responses.
  Rate-limit handling is tested with an injected clock and sleep function.
- **Claude:** the real `anthropic` SDK with its HTTP transport replaced. A hand-written streamed
  response in the documented event format is replayed, and the test checks the request body
  (model, effort, schema, streaming) and the parsed reply.
- **Git:** real git on temporary repositories. A local bare repository stands in for GitHub. The
  tests compare the imported tree with upstream blob by blob and mode by mode.
- **End to end:** the scouting run and the study step run with scripted model replies.

Tests cannot show three things: that the live API accepts the schemas, how good real model output
is, and that a real token has the permissions needed to push.

## Known gaps

- Claude has not been called through the API yet. In the first run, Claude wrote the ratings and
  the notes in an interactive session and they were passed to the pipeline through files.
- The momentum radar still lists product names and generic words.
- The job-demand sample leans towards US and remote startup roles.
- The quality of the study notes is unmeasured. A small set of hand-checked notes would be the
  way to measure it.
- Only Windows has been tested.

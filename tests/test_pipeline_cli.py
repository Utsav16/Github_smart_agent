"""The scouting run end to end with fake GitHub, fake job posts and a scripted model; plus the CLI."""

from datetime import timedelta

import httpx
import pytest

from conftest import NOW, FakeLLM, api_item, make_judgment
from repo_scout import cli
from repo_scout.config import ConfigError, Settings
from repo_scout.github import GitHub, GitHubUser
from repo_scout.gitutil import Identity
from repo_scout.ledger import Entry, Ledger
from repo_scout.pipeline import load_picks, save_run, scout
from repo_scout.report import render_report

YOUNG = (NOW - timedelta(days=100)).strftime("%Y-%m-%dT%H:%M:%SZ")


def github_handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/search/repositories":
        query = request.url.params["q"]
        topic = query.split()[0].removeprefix("topic:")
        if "created:>=" in query and topic == "llm":  # the trend radar
            items = [
                api_item(100 + i, f"owner{i}/skills{i}", topics=["agent-skills", "llm"], created_at=YOUNG, stargazers_count=10_000)
                for i in range(1, 4)
            ]
        elif "created:>=" in query:
            items = []
        elif topic == "rag":
            items = [api_item(2, "acme/rag-new", topics=["rag"])]
        elif topic == "ai-agents":
            items = [api_item(1, "acme/studied", topics=["ai-agents"]), api_item(3, "acme/agent-app", topics=["ai-agents"])]
        elif topic == "llm-evaluation":
            items = [
                api_item(4, "acme/evals"),
                api_item(5, "acme/awesome-evals"),
                api_item(6, "acme/no-licence", license=None),
                api_item(8, "acme/huge", size=5_000_000),
            ]
        elif topic == "agent-skills":  # searched because the radar flagged it
            items = [api_item(7, "acme/skills-kit", topics=["agent-skills"])]
        else:
            items = []
        return httpx.Response(200, json={"items": items})
    if path.endswith("/languages"):
        return httpx.Response(200, json={"Python": 600_000})
    if path.endswith("/readme"):
        return httpx.Response(200, text=f"# {path.split('/')[3]}\nA real tool.")
    raise AssertionError(f"unexpected request {path}")


def hn_handler(request: httpx.Request) -> httpx.Response:
    if request.url.path.endswith("/search_by_date"):
        return httpx.Response(200, json={"hits": [{"objectID": "1", "title": "Ask HN: Who is hiring? (December 2026)"}]})
    posts = ["We build LLM agents", "Agentic workflows and evals", "RAG and agents", "Go backend"]
    return httpx.Response(200, json={"children": [{"text": text} for text in posts]})


def judge_reply(user: str):
    name = user.split("Repository: ", 1)[1].split("\n", 1)[0]
    if name == "acme/agent-app":
        return make_judgment(skills=["agents"], solves_real_problem=5).model_dump()
    if name == "acme/evals":
        return make_judgment(skills=["llm-evals"]).model_dump()
    if name == "acme/skills-kit":
        return make_judgment(skills=["prompt-engineering"], extra_skills=["agent-skills"]).model_dump()
    if name == "acme/rag-new":
        return make_judgment(skills=["rag"]).model_dump()
    return make_judgment(kind="curated-list").model_dump()  # the three radar repositories


def run_scout(settings, taxonomy, ledger, *, llm=None, count=3, only=None):
    gh = GitHub("t", transport=httpx.MockTransport(github_handler), sleep=lambda _s: None)
    with httpx.Client(transport=httpx.MockTransport(hn_handler)) as http:
        return scout(settings=settings, taxonomy=taxonomy, ledger=ledger, gh=gh, http=http, llm=llm, count=count, now=NOW, only_skills=only)


@pytest.fixture
def ledger(settings) -> Ledger:
    """The learner has already studied one RAG project."""
    ledger = Ledger(settings.ledger_path)
    ledger.add(Entry(repo="acme/studied", repo_id=1, url="https://github.com/acme/studied", sha="s", studied_at="2026-11-01",
                     skills=["rag"], study_repo="studied-study", local_path="workspace/studied-study", lessons=["Chunking"]))  # fmt: skip
    return ledger


def test_scout_picks_new_learning_weighted_by_demand_and_skips_what_is_known(settings, taxonomy, ledger):
    llm = FakeLLM({"Judgment": judge_reply})
    result = run_scout(settings, taxonomy, ledger, llm=llm)

    # Demand comes from the job posts: 3 of 4 name agents, 1 names evals, 1 names RAG.
    assert result.demand.posts == 4 and result.demand.counts["agents"] == 3 and result.demand.counts["llm-evals"] == 1
    assert result.weights["agents"] == 2.0 and result.weights["llm-evals"] == pytest.approx(1.3333, abs=1e-4)

    # RAG is covered, so it is not searched at all and its new repository never shows up.
    assert result.skipped_skills == ["rag"]
    judged = {a.candidate.full_name for a in result.assessed}
    assert "acme/rag-new" not in judged

    # Screening: the studied repository, the list, the unlicensed and the oversized one are dropped unjudged.
    assert result.rejected == {"already studied": 1, "link or resource list": 1,
                               "no licence that clearly allows a copy": 1, "too large to copy": 1}  # fmt: skip
    assert judged == {"acme/agent-app", "acme/evals", "acme/skills-kit", "owner1/skills1", "owner2/skills2", "owner3/skills3"}

    # The radar found a topic the skill map lacks, and it was searched.
    assert [t.topic for t in result.trends] == ["agent-skills"] and result.trends[0].repos == 3

    # Picks: the agents project leads on demand; none repeats RAG.
    assert [p.assessed.candidate.full_name for p in result.picks] == ["acme/agent-app", "acme/skills-kit", "acme/evals"]
    assert [p.new_skills for p in result.picks] == [["agents"], ["prompt-engineering", "agent-skills"], ["llm-evals"]]
    assert all("rag" not in p.new_skills for p in result.picks)
    assert {a.candidate.full_name: reason for a, reason in result.passed} == {
        f"owner{i}/skills{i}": "a link or resource list" for i in (1, 2, 3)
    }
    # The model saw each README once, as data, and was told which labels exist.
    assert len(llm.prompts("Judgment")) == 6
    assert "<repository_readme>\n# agent-app\nA real tool.\n</repository_readme>" in "".join(llm.prompts("Judgment"))


def test_report_and_saved_run_round_trip(settings, taxonomy, ledger):
    result = run_scout(settings, taxonomy, ledger, llm=FakeLLM({"Judgment": judge_reply}), count=2)
    report = render_report(result, settings=settings, taxonomy=taxonomy, ledger=ledger, now=NOW, usage="6 calls")
    assert "# repo-scout report, 2026-12-19" in report
    assert "2 picked from 6 judged, out of 10 repositories found." in report
    assert "### 1. [acme/agent-app](https://github.com/acme/agent-app)" in report
    assert "**New for you.** LLM agents and tool use (named in 75% of job posts)." in report
    assert "| LLM agents and tool use | 3 | 75.0% | 2.00 | 0.0 |" in report
    assert "| Retrieval-augmented generation | 1 | 25.0% | 1.33 | 1.0 |" in report  # covered by the earlier study
    assert "| agent-skills | 3 | 300 |" in report
    assert "- Skills not searched because you already covered them: Retrieval-augmented generation" in report
    assert "| [acme/evals](https://github.com/acme/evals) | 0." in report and "ranked below the picks" in report
    assert "Screened out: 4 (" in report and "6 calls" in report

    run_dir = save_run(settings, NOW, report, result.picks)
    assert run_dir.name == "20261219-120000" and (run_dir / "report.md").read_text(encoding="utf-8") == report
    loaded_dir, picks = load_picks(settings)
    assert loaded_dir == run_dir
    assert [p.assessed.candidate.full_name for p in picks] == ["acme/agent-app", "acme/skills-kit"]
    assert picks[0].assessed.judgment == result.picks[0].assessed.judgment and picks[0].value == result.picks[0].value
    assert picks[0].assessed.candidate.created_at == result.picks[0].assessed.candidate.created_at


def test_scout_without_a_model_stops_at_the_shortlist(settings, taxonomy, ledger):
    result = run_scout(settings, taxonomy, ledger, llm=None)
    assert result.judged is False and result.picks == [] and len(result.shortlist) == 6
    report = render_report(result, settings=settings, taxonomy=taxonomy, ledger=ledger, now=NOW, usage="no model calls")
    assert "Shortlist only: 6 of 10 repositories found." in report and "## Shortlist" in report and "## Picks" not in report


def test_focused_scout_searches_only_the_chosen_skills(settings, taxonomy, ledger):
    result = run_scout(settings, taxonomy, ledger, llm=FakeLLM({"Judgment": judge_reply}), only=["llm-evals"])
    assert [p.assessed.candidate.full_name for p in result.picks] == ["acme/evals"]
    assert result.trends_searched is False and result.skipped_skills == ["rag"]


def test_when_every_listed_skill_is_covered_only_a_new_topic_can_be_picked(settings, taxonomy):
    ledger = Ledger(settings.ledger_path)
    for index, skill in enumerate(taxonomy.ids(), start=1):
        ledger.add(Entry(repo=f"done/{skill}", repo_id=1000 + index, url="u", sha="s", studied_at="2026-01-01",
                         skills=[skill], study_repo=f"{skill}-study", local_path="x"))  # fmt: skip
    result = run_scout(settings, taxonomy, ledger, llm=FakeLLM({"Judgment": judge_reply}))
    # No skill of the map is searched. What the radar surfaced is still judged, and the only
    # thing left to learn is the topic that the map does not have yet.
    assert result.skipped_skills == taxonomy.ids()
    assert [(p.assessed.candidate.full_name, p.new_skills) for p in result.picks] == [("acme/skills-kit", ["agent-skills"])]


# ----- command line -----


@pytest.fixture
def home(tmp_path, monkeypatch):
    for name in ("GITHUB_TOKEN", "GH_TOKEN", "ANTHROPIC_API_KEY", "REPO_SCOUT_HOME"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path


def test_status_on_a_fresh_project(home, capsys):
    assert cli.main(["--home", str(home), "status"]) == 0
    out = capsys.readouterr().out
    assert "Nothing studied yet." in out and "Skills covered: 0 of 26" in out


def test_doctor_lists_what_is_missing(home, capsys):
    assert cli.main(["--home", str(home), "doctor"]) == 1
    out = capsys.readouterr().out
    assert "[MISSING] GITHUB_TOKEN is not set." in out and "[MISSING] ANTHROPIC_API_KEY is not set." in out
    assert "[ok] git version" in out and "need attention" in out


@pytest.mark.parametrize(
    "argv, message",
    [
        (["scout"], "ANTHROPIC_API_KEY is not set"),
        (["run"], "ANTHROPIC_API_KEY is not set"),
        (["study"], "no saved run found"),
        (["publish"], "name the study repositories to publish, or pass --all"),
        (["publish", "x-study"], "GITHUB_TOKEN is not set"),
        (["scout", "--no-judge", "--skills", "rag,nope"], "unknown skill id(s): nope"),
    ],
)
def test_commands_fail_clearly_before_any_network_call(home, capsys, argv, message):
    assert cli.main(["--home", str(home), *argv]) == 1
    assert message in capsys.readouterr().err


def test_publish_all_with_nothing_to_publish(home, capsys):
    assert cli.main(["--home", str(home), "publish", "--all"]) == 0
    assert "already published" in capsys.readouterr().out


def test_commit_identity_prefers_settings_then_the_github_account(tmp_path):
    user = GitHubUser(login="utsav", id=42, name="Utsav G", scopes=None)
    assert cli.resolve_identity(Settings(root=tmp_path), user) == Identity("Utsav G", "42+utsav@users.noreply.github.com")
    nameless = GitHubUser(login="utsav", id=42, name=None, scopes=None)
    assert cli.resolve_identity(Settings(root=tmp_path), nameless).name == "utsav"
    explicit = Settings(root=tmp_path, git_name="Me", git_email="me@example.com")
    assert cli.resolve_identity(explicit, user) == Identity("Me", "me@example.com")


def test_missing_identity_is_a_clear_error(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.gitutil, "configured_identity", lambda _cwd: None)
    with pytest.raises(ConfigError, match="No name and email for commits"):
        cli.resolve_identity(Settings(root=tmp_path), None)

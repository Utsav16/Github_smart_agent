import json
from datetime import timedelta

import pytest

from conftest import NOW, make_assessed, make_candidate
from repo_scout import signals
from repo_scout.config import Settings
from repo_scout.ledger import Entry, Ledger, LedgerError
from repo_scout.selection import base_quality, gate, learning_gain, select

# ----- screening -----


@pytest.mark.parametrize(
    "overrides, reason",
    [
        ({}, None),
        ({"fork": True}, "fork"),
        ({"archived": True}, "archived"),
        ({"is_template": True}, "template repository"),
        ({"license": None}, "no licence that clearly allows a copy"),
        ({"license": "NOASSERTION"}, "no licence that clearly allows a copy"),
        ({"license": "BUSL-1.1"}, "no licence that clearly allows a copy"),
        ({"license": "Apache-2.0"}, None),
        ({"license": "AGPL-3.0"}, None),
        ({"full_name": "x/awesome-llm"}, "link or resource list"),
        ({"topics": ["rag", "awesome-list"]}, "link or resource list"),
        ({"description": "A curated list of RAG papers"}, "link or resource list"),
        ({"full_name": "x/awesomeness-engine"}, None),
        ({"size_kb": 3_000_000}, "too large to copy"),
    ],
)
def test_reject_reason(overrides, reason):
    candidate = make_candidate(**overrides)
    assert signals.reject_reason(candidate, max_repo_mb=1500) == reason


def test_already_studied_repositories_are_screened_out_by_id_or_name():
    candidate = make_candidate(7, "Acme/Widget")
    assert signals.reject_reason(candidate, max_repo_mb=1500, seen_ids={7}) == "already studied"
    # A renamed or re-created repository keeps being recognised by name, whatever the case.
    assert signals.reject_reason(candidate, max_repo_mb=1500, seen_names={"acme/widget"}) == "already studied"


def test_pre_score_rewards_momentum_popularity_and_freshness():
    base = make_candidate()
    assert 0 < signals.pre_score(base, NOW) < 1
    assert signals.pre_score(make_candidate(stars=50_000), NOW) > signals.pre_score(base, NOW)
    stale = make_candidate(pushed_at=NOW - timedelta(days=300))
    assert signals.pre_score(stale, NOW) < signals.pre_score(base, NOW)
    # A week-old repository counts as 30 days old, so a brief spike is not read as 1,000 stars a day.
    spike = make_candidate(stars=7000, created_at=NOW - timedelta(days=7))
    assert spike.velocity(NOW) == pytest.approx(7000 / 30)


def test_size_fit_prefers_code_one_person_can_read():
    assert signals.code_bytes({"Python": 900_000, "Jupyter Notebook": 50_000_000, "HTML": 10}) == 900_000
    assert signals.size_fit(5_000) == 0.4  # a snippet
    assert signals.size_fit(0) == 0.4
    assert signals.size_fit(900_000) == 1.0
    assert signals.size_fit(4_000_000) == 1.0
    assert signals.size_fit(40_000_000) == 0.5
    assert signals.size_fit(4_000_000_000) == 0.35  # floor


def test_shortlist_takes_turns_across_skills():
    rag = [make_candidate(i, f"r/rag{i}", stars=1000 * (10 - i)) for i in range(1, 5)]
    for c in rag:
        c.skill_hints = {"rag"}
    evals = [make_candidate(10 + i, f"e/eval{i}", stars=100 * (10 - i)) for i in range(1, 3)]
    for c in evals:
        c.skill_hints = {"llm-evals"}
    radar = [make_candidate(20, "t/trend", stars=500)]
    both = rag + evals + radar
    score = lambda c: signals.pre_score(c, NOW)  # noqa: E731
    chosen = signals.build_shortlist(both, score, ["rag", "llm-evals"], 5)
    # One strong area cannot fill the list: each skill and the radar get a turn per round.
    assert [c.full_name for c in chosen] == ["r/rag1", "e/eval1", "t/trend", "r/rag2", "e/eval2"]
    assert len(signals.build_shortlist(both, score, ["rag", "llm-evals"], 50)) == 7  # never more than exist


# ----- selection -----

WEIGHTS = {"rag": 1.2, "agents": 2.0, "llm-evals": 1.1, "computer-vision": 1.0}


def test_gate_excludes_lists_tutorials_and_weak_or_unlearnable_projects(settings):
    assert gate(make_assessed(), settings) is None
    assert "list" in gate(make_assessed(kind="curated-list"), settings)
    assert "tutorial" in gate(make_assessed(kind="educational"), settings)
    assert "real problem (2/5)" in gate(make_assessed(solves_real_problem=2), settings)
    assert "learn from alone (2/5)" in gate(make_assessed(learnability=2), settings)


def test_base_quality_blends_ratings_and_signals():
    assessed = make_assessed(pre_score=0.8, solves_real_problem=5, learnability=5, job_relevance=5, showability=5)
    assert base_quality(assessed) == 0.75 * 1.0 + 0.25 * 0.8


def test_learning_gain_counts_only_what_is_new():
    assessed = make_assessed(skills=["agents", "rag"], extra_skills=["agent-memory"])

    def gain(coverage):
        value, new = learning_gain(assessed, WEIGHTS, coverage, 1)
        return pytest.approx(value), new

    # Primary skill at full weight (2.0), secondary at half (0.5 x 1.2), a new label 0.5.
    assert gain({}) == (3.1, ["agents", "rag", "agent-memory"])
    # Primary skill already covered: only the secondary skill and the label are new.
    assert gain({"agents": 1.0}) == (1.1, ["rag", "agent-memory"])
    # A skill seen only as a side topic (0.5) still has half its room.
    assert gain({"agents": 0.5, "rag": 1.0, "agent-memory": 1.0}) == (1.0, ["agents"])
    assert gain({"agents": 1.0, "rag": 1.5, "agent-memory": 1.0}) == (0.0, [])


def test_select_never_repeats_a_covered_skill(settings):
    pool = [
        make_assessed(1, "a/rag-best", solves_real_problem=5, learnability=5, job_relevance=5, showability=5),
        make_assessed(2, "a/vision", skills=["computer-vision"], solves_real_problem=3, learnability=3),
    ]
    picks, passed = select(pool, weights=WEIGHTS, coverage={"rag": 1.0}, count=3, settings=settings)
    assert [p.assessed.candidate.full_name for p in picks] == ["a/vision"]
    assert passed == [(pool[0], "teaches nothing new; its skills are already covered")]


def test_select_spreads_picks_across_skills_and_prefers_demand(settings):
    pool = [
        make_assessed(1, "a/rag-one", skills=["rag"]),
        make_assessed(2, "a/rag-two", skills=["rag"], solves_real_problem=5),
        make_assessed(3, "a/agents", skills=["agents"]),
        make_assessed(4, "a/evals", skills=["llm-evals"]),
    ]
    picks, passed = select(pool, weights=WEIGHTS, coverage={}, count=3, settings=settings)
    # agents has double weight, so it leads; rag-two beats rag-one on quality; the second
    # RAG project is not picked because RAG is covered once rag-two is in.
    assert [p.assessed.candidate.full_name for p in picks] == ["a/agents", "a/rag-two", "a/evals"]
    assert [p.new_skills for p in picks] == [["agents"], ["rag"], ["llm-evals"]]
    assert passed == [(pool[0], "teaches nothing new; its skills are already covered")]


def test_select_reports_lower_ranked_and_gated_candidates(settings):
    pool = [
        make_assessed(1, "a/list", kind="curated-list"),
        make_assessed(2, "a/strong", skills=["agents"], solves_real_problem=5),
        make_assessed(3, "a/weaker", skills=["llm-evals"]),
    ]
    picks, passed = select(pool, weights=WEIGHTS, coverage={}, count=1, settings=settings)
    assert [p.assessed.candidate.full_name for p in picks] == ["a/strong"]
    assert dict((a.candidate.full_name, reason) for a, reason in passed) == {
        "a/list": "a link or resource list",
        "a/weaker": "ranked below the picks",
    }


def test_depth_two_allows_a_second_project_per_skill(settings):
    from dataclasses import replace

    pool = [make_assessed(1, "a/rag-second")]
    assert select(pool, weights=WEIGHTS, coverage={"rag": 1.0}, count=1, settings=settings)[0] == []
    deeper = replace(settings, max_per_skill=2)
    picks, _ = select(pool, weights=WEIGHTS, coverage={"rag": 1.0}, count=1, settings=deeper)
    assert [p.assessed.candidate.full_name for p in picks] == ["a/rag-second"]


def test_select_is_deterministic_on_ties(settings):
    pool = [make_assessed(2, "b/same"), make_assessed(1, "a/same")]
    picks, _ = select(pool, weights=WEIGHTS, coverage={}, count=1, settings=settings)
    assert picks[0].assessed.candidate.full_name == "a/same"


# ----- ledger -----


def entry(repo="acme/widget", repo_id=1, skills=("rag", "vector-search"), extra=(), study_repo="widget-study") -> Entry:
    return Entry(
        repo=repo, repo_id=repo_id, url=f"https://github.com/{repo}", sha="a" * 40, studied_at="2026-12-19",
        skills=list(skills), extra_skills=list(extra), lessons=["lesson one"], study_repo=study_repo,
        local_path=f"workspace/{study_repo}",
    )  # fmt: skip


def test_ledger_round_trip_and_memory(tmp_path):
    path = tmp_path / "state" / "ledger.json"
    ledger = Ledger.load(path)
    assert ledger.entries == [] and ledger.coverage() == {}
    ledger.add(entry())
    ledger.add(entry("Other/Agent", 2, ("agents", "rag"), ("agent-memory",), "agent-study"))
    ledger.save()

    loaded = Ledger.load(path)
    assert json.loads(path.read_text(encoding="utf-8"))["version"] == 1
    assert loaded.seen_ids() == {1, 2} and loaded.seen_names() == {"acme/widget", "other/agent"}
    # Primary skill counts 1.0, secondary 0.5, an extra label 1.0.
    assert loaded.coverage() == {"rag": 1.5, "vector-search": 0.5, "agents": 1.0, "agent-memory": 1.0}
    assert loaded.labels() == ["agent-memory"]
    assert loaded.lessons() == [("acme/widget", ["lesson one"]), ("Other/Agent", ["lesson one"])]
    assert loaded.find("WIDGET-study").repo == "acme/widget" and loaded.find("other/agent").repo_id == 2
    assert not list(path.parent.glob("*.tmp"))


def test_ledger_refuses_duplicates_and_marks_published(tmp_path):
    ledger = Ledger(tmp_path / "ledger.json")
    ledger.add(entry())
    with pytest.raises(LedgerError, match="already in the ledger"):
        ledger.add(entry(repo="ACME/Widget", repo_id=99))
    with pytest.raises(LedgerError, match="already in the ledger"):
        ledger.add(entry(repo="renamed/widget", repo_id=1))
    ledger.mark_published("widget-study", "https://github.com/u/widget-study")
    assert ledger.entries[0].published_url == "https://github.com/u/widget-study"
    with pytest.raises(LedgerError):
        ledger.mark_published("missing", "x")


def test_corrupt_or_newer_ledger_is_not_overwritten(tmp_path):
    path = tmp_path / "ledger.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(LedgerError, match="could not be read"):
        Ledger.load(path)
    path.write_text('{"version": 2, "entries": []}', encoding="utf-8")
    with pytest.raises(LedgerError, match="version 2"):
        Ledger.load(path)
    assert path.read_text(encoding="utf-8") == '{"version": 2, "entries": []}'


def test_default_settings_keep_one_project_per_skill(tmp_path):
    assert Settings(root=tmp_path).max_per_skill == 1

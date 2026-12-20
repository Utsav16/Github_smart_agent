from datetime import timedelta

import httpx

from conftest import NOW, api_item, make_candidate
from repo_scout import discover, jobs
from repo_scout.config import Settings
from repo_scout.github import GitHub, GitHubError


def hn_handler(request: httpx.Request) -> httpx.Response:
    if request.url.path.endswith("/search_by_date"):
        assert request.url.params["tags"] == "story,author_whoishiring"
        return httpx.Response(200, json={"hits": [
            {"objectID": "3", "title": "Ask HN: Who is hiring? (December 2026)"},
            {"objectID": "9", "title": "Ask HN: Who wants to be hired? (December 2026)"},
            {"objectID": "2", "title": "Ask HN: Who is hiring? (November 2026)"},
            {"objectID": "1", "title": "Ask HN: Who is hiring? (October 2026)"},
        ]})  # fmt: skip
    story = request.url.path.rsplit("/", 1)[-1]
    posts = {
        "3": ["Acme | AI Engineer | We build <b>RAG</b> pipelines and LLM agents", "Beta | Backend | Go, Postgres"],
        "2": ["Gamma | ML | fine-tuning and PyTorch; retrieval&#x2D;augmented generation", None],
    }[story]
    return httpx.Response(200, json={"children": [{"text": text, "children": [{"text": "RAG reply, not a job post"}]} for text in posts]})


def test_clean_html_strips_tags_and_entities():
    assert jobs.clean_html("We&#x27;re hiring <p>for <i>RAG</i>") == "We're hiring  for  RAG "


def test_demand_counts_job_posts_only_from_hiring_threads(taxonomy):
    with httpx.Client(transport=httpx.MockTransport(hn_handler)) as http:
        demand = jobs.measure(http, taxonomy, threads=2)
    assert demand.available and demand.posts == 3  # replies and empty comments are not job posts
    assert demand.threads == ("Ask HN: Who is hiring? (December 2026)", "Ask HN: Who is hiring? (November 2026)")
    assert demand.counts["rag"] == 2  # "RAG" and "retrieval-augmented"
    assert demand.counts["agents"] == 1
    assert demand.counts["fine-tuning"] == 1
    assert demand.counts["computer-vision"] == 0
    assert demand.share("rag") == 2 / 3


def test_weights_run_from_one_to_two_by_demand(taxonomy):
    demand = jobs.Demand(posts=100, counts={"agents": 40, "rag": 10})
    weights = jobs.skill_weights(demand, taxonomy)
    assert weights["agents"] == 2.0  # the most named skill
    assert weights["rag"] == 1.25
    assert weights["computer-vision"] == 1.0  # never named, still selectable
    assert set(weights) == set(taxonomy.ids())


def test_demand_failure_gives_equal_weights_not_an_error(taxonomy):
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(503))) as http:
        demand = jobs.measure(http, taxonomy, threads=3)
    assert demand.available is False and "HTTPStatusError" in demand.note
    assert set(jobs.skill_weights(demand, taxonomy).values()) == {1.0}


def test_skill_queries_skip_covered_skills_and_use_date_windows(taxonomy, tmp_path):
    settings = Settings(root=tmp_path)
    queries = discover.skill_queries(taxonomy, settings, NOW, skip={"rag"})
    assert not [q for q in queries if q.skill == "rag"]
    agents = [q for q in queries if q.skill == "agents"]
    assert [q.source for q in agents] == ["skill:agents", "skill:agents", "rising:agents"]
    assert agents[0].q == "topic:ai-agents stars:>=200 pushed:>=2026-06-22 archived:false"
    assert agents[2].q == "topic:ai-agents created:>=2025-12-19 stars:>=100 archived:false"
    radar = discover.radar_queries(taxonomy, settings, NOW)
    assert len(radar) == len(taxonomy.radar_topics) and radar[0].q.startswith("topic:llm created:>=2025-12-19")


def test_collect_merges_duplicates_and_survives_a_rejected_query():
    def handler(request: httpx.Request) -> httpx.Response:
        query = request.url.params["q"]
        if "bad" in query:
            return httpx.Response(422, json={"message": "Validation Failed"})
        items = [api_item(1, "a/shared")]
        if "first" in query:
            items.append(api_item(2, "a/only-first"))
        items.append({"id": "broken"})
        return httpx.Response(200, json={"items": items})

    messages: list[str] = []
    gh = GitHub("t", transport=httpx.MockTransport(handler))
    pool = discover.collect(
        gh,
        [discover.Query("first", "skill:rag", "rag"), discover.Query("bad", "skill:x", "x"),
         discover.Query("second", "skill:agents", "agents")],
        per_page=30, progress=messages.append,
    )  # fmt: skip
    assert sorted(pool) == [1, 2]
    assert pool[1].skill_hints == {"rag", "agents"} and pool[1].sources == {"skill:rag", "skill:agents"}
    assert pool[2].skill_hints == {"rag"}
    assert any("search skipped (skill:x)" in message for message in messages)


def test_emerging_topics_need_three_owners_and_ignore_known_and_generic_topics(taxonomy, tmp_path):
    young = NOW - timedelta(days=100)
    repos = [
        make_candidate(1, "a/one", stars=30_000, created_at=young, topics=["agent-skills", "rag", "python", "solo-tag"]),
        make_candidate(2, "b/two", stars=20_000, created_at=young, topics=["agent-skills", "ai-agent", "orgtag"]),
        make_candidate(3, "c/three", stars=10_000, created_at=young, topics=["agent-skills", "orgtag", "llm"]),
        make_candidate(4, "c/four", stars=10_000, created_at=young, topics=["orgtag"]),
    ]
    trends = discover.emerging_topics(repos, taxonomy, NOW, top_n=5)
    # "rag" is in the skill map, "python" and "llm" are generic, "ai-agent" is the singular of a known
    # topic, "solo-tag" has one owner, and "orgtag" has three repos but only two owners.
    assert [trend.topic for trend in trends] == ["agent-skills"]
    assert trends[0].repos == 3 and trends[0].momentum == 600.0
    assert trends[0].examples == ("a/one", "b/two", "c/three")
    query = discover.emerging_queries(trends, Settings(root=tmp_path), NOW)[0]
    assert query.source == "emerging:agent-skills" and query.q.startswith("topic:agent-skills stars:>=200")


def test_collect_stops_on_an_unwaitable_rate_limit():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "99999999999"}, json={})

    gh = GitHub("t", transport=httpx.MockTransport(handler), sleep=lambda _s: None)
    try:
        discover.collect(gh, [discover.Query("q", "skill:rag", "rag")], per_page=30)
    except GitHubError as exc:
        assert "rate limit" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected RateLimited")

import re

import pytest

from repo_scout.config import DEFAULT_JUDGE_MODEL, DEFAULT_STUDY_MODEL, ConfigError, load_dotenv, load_settings
from repo_scout.taxonomy import TaxonomyError, load_taxonomy, parse_taxonomy


def test_dotenv_parses_quotes_comments_and_export(tmp_path):
    env = tmp_path / ".env"
    env.write_text('# comment\nA=1\nB="two words"\nexport C=\'x\'\n\nnot a pair\nD=\n', encoding="utf-8")
    assert load_dotenv(env) == {"A": "1", "B": "two words", "C": "x", "D": ""}


def test_settings_read_env_file_and_environment_wins(tmp_path):
    (tmp_path / ".env").write_text("GITHUB_TOKEN=from_file\nANTHROPIC_API_KEY=key_file\n", encoding="utf-8")
    settings = load_settings(tmp_path, env={"GITHUB_TOKEN": "from_env"})
    assert settings.github_token == "from_env"
    assert settings.anthropic_api_key == "key_file"
    assert settings.judge_model == DEFAULT_JUDGE_MODEL == "claude-opus-5-5"
    assert settings.study_model == DEFAULT_STUDY_MODEL == "claude-fable-5-2"
    assert settings.effort == "high"
    assert settings.ledger_path == tmp_path.resolve() / "state" / "ledger.json"


def test_settings_without_keys_have_none(tmp_path):
    settings = load_settings(tmp_path, env={})
    assert settings.github_token is None and settings.anthropic_api_key is None


def test_invalid_effort_is_rejected(tmp_path):
    with pytest.raises(ConfigError, match="REPO_SCOUT_EFFORT"):
        load_settings(tmp_path, env={"REPO_SCOUT_EFFORT": "extreme"})


def test_shipped_taxonomy_covers_the_field(taxonomy):
    ids = taxonomy.ids()
    assert len(ids) == len(set(ids)) >= 20
    # Spot-check breadth: LLM apps, model engineering, platform, modalities.
    for expected in ("rag", "agents", "llm-evals", "fine-tuning", "inference-serving", "mlops",
                     "classical-ml", "computer-vision", "speech-audio", "reinforcement-learning"):  # fmt: skip
        assert expected in ids
    for skill in taxonomy.skills:
        assert skill.topics and skill.job_patterns and skill.about
        for topic in skill.topics:
            assert re.fullmatch(r"[a-z0-9-]+", topic), topic
    assert taxonomy.name("rag") == "Retrieval-augmented generation"
    assert taxonomy.name("some-new-label") == "some-new-label"


def test_project_taxonomy_overrides_the_shipped_one(tmp_path):
    (tmp_path / "taxonomy.json").write_text(
        '{"skills": [{"id": "only", "name": "Only", "topics": ["x"], "job_patterns": ["x"]}]}', encoding="utf-8"
    )
    assert load_taxonomy(tmp_path).ids() == ["only"]


@pytest.mark.parametrize(
    "skills, message",
    [
        ([], "no skills"),
        ([{"id": "Bad Id", "topics": ["x"]}], "lowercase"),
        ([{"id": "a", "topics": ["x"]}, {"id": "a", "topics": ["y"]}], "duplicate"),
        ([{"id": "a", "topics": []}], "at least one GitHub topic"),
        ([{"id": "a", "topics": ["x"], "job_patterns": ["("]}], "invalid job pattern"),
    ],
)
def test_malformed_taxonomy_is_rejected(skills, message):
    with pytest.raises(TaxonomyError, match=message):
        parse_taxonomy({"skills": skills})

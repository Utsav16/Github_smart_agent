from pathlib import Path

import pytest

from repo_scout.render import (
    Provenance,
    apply_banner,
    banner_markdown,
    banner_plain,
    choose_name,
    find_licence_file,
    find_readme,
)

P = Provenance(
    full_name="acme/widget",
    url="https://github.com/acme/widget",
    sha="0123456789abcdef0123456789abcdef01234567",
    commit_date="2026-12-01",
    licence="Apache-2.0",
    licence_file="LICENSE.txt",
    workflows_removed=False,
    learning_file="LEARNING.md",
    notes_file="NOTES.md",
)


def test_banner_names_source_commit_licence_and_what_was_added():
    banner = banner_markdown(P)
    assert "[acme/widget](https://github.com/acme/widget)" in banner
    assert "[`0123456`](https://github.com/acme/widget/commit/0123456789abcdef0123456789abcdef01234567)" in banner
    assert "from 2026-12-01" in banner and "(Apache-2.0, see `LICENSE.txt`)" in banner
    assert "work of its original authors" in banner
    # Apache-2.0 asks that changed files say so: the notice states that it was added to this README.
    assert "this notice, which was added to the top of this README." in banner
    assert "workflows" not in banner and banner.endswith("\n\n---\n\n")
    plain = banner_plain(P)
    assert plain.startswith("STUDY COPY.") and "https://github.com/acme/widget" in plain and "[" not in plain


def test_banner_without_a_licence_file_points_to_the_original():
    from dataclasses import replace

    assert "(Apache-2.0, see the original repository)" in banner_markdown(replace(P, licence_file=None))


def test_banner_states_every_way_the_copy_differs_from_upstream(tmp_path):
    from dataclasses import replace

    from repo_scout.codebase import inventory, uses_lfs

    changed = replace(P, workflows_removed=True, lfs_skipped=True)
    for banner in (banner_markdown(changed), banner_plain(changed)):
        assert "The upstream CI workflows were removed from this copy." in banner
        assert "Files that upstream stores with Git LFS are not included; only their pointers are." in banner
    # A rule that matches no file is not a difference: nothing is missing from the copy.
    (tmp_path / ".gitattributes").write_text("static/*.gif filter=lfs diff=lfs merge=lfs -text\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("version 2 of the notes\n", encoding="utf-8")
    assert uses_lfs(tmp_path, inventory(tmp_path)) is False
    # A pointer file standing in for the real content is.
    (tmp_path / "static").mkdir()
    pointer = "version https://git-lfs.github.com/spec/v1\noid sha256:" + "a" * 64 + "\nsize 12345\n"
    (tmp_path / "static" / "demo.gif").write_text(pointer, encoding="utf-8", newline="\n")
    assert uses_lfs(tmp_path, inventory(tmp_path)) is True


def test_banner_goes_on_top_of_a_markdown_readme_and_keeps_its_bytes(tmp_path):
    original = "\ufeff# Title\r\n\r\nBody with caf\u00e9\r\n".encode("utf-8")
    (tmp_path / "README.md").write_bytes(original)
    assert apply_banner(tmp_path, P) == "README.md"
    data = (tmp_path / "README.md").read_bytes()
    assert data.startswith(b"\xef\xbb\xbf> **Study copy.**")  # the byte-order mark stays first
    assert data.endswith(original[3:])  # everything after the notice is untouched
    notice = data[3 : len(data) - len(original) + 3]
    assert b"\r\n" in notice and b"\n" not in notice.replace(b"\r\n", b"")  # line endings match the file


def test_banner_uses_plain_text_for_other_formats(tmp_path):
    (tmp_path / "README.rst").write_text("Widget\n======\n", encoding="utf-8", newline="\n")
    assert apply_banner(tmp_path, P) == "README.rst"
    text = (tmp_path / "README.rst").read_text(encoding="utf-8")
    assert text.startswith("STUDY COPY. This repository is a snapshot of acme/widget")
    assert text.endswith("----\n\nWidget\n======\n")


def test_banner_follows_the_readme_github_displays(tmp_path):
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "README.md").write_text("# Shown\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# Not shown\n", encoding="utf-8")
    assert find_readme(tmp_path) == tmp_path / ".github" / "README.md"
    assert apply_banner(tmp_path, P) == ".github/README.md"
    shown = (tmp_path / ".github" / "README.md").read_text(encoding="utf-8")
    assert "(../LEARNING.md)" in shown and "(../NOTES.md)" in shown  # links resolve from the subfolder
    assert (tmp_path / "README.md").read_text(encoding="utf-8") == "# Not shown\n"


def test_markdown_readme_is_preferred_and_translations_are_ignored(tmp_path):
    for name in ("README.rst", "readme.md", "README_zh.md"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    assert find_readme(tmp_path).name == "readme.md"


def test_a_readme_is_created_when_there_is_none(tmp_path):
    assert apply_banner(tmp_path, P) == "README.md"
    assert (tmp_path / "README.md").read_text(encoding="utf-8") == banner_markdown(P)


def test_notes_never_overwrite_an_upstream_file(tmp_path):
    assert choose_name(tmp_path, "NOTES.md", "STUDY_NOTES.md") == "NOTES.md"
    (tmp_path / "notes.md").write_text("upstream notes", encoding="utf-8")  # same name on Windows and macOS
    assert choose_name(tmp_path, "NOTES.md", "STUDY_NOTES.md") == "STUDY_NOTES.md"
    (tmp_path / "study_notes.md").write_text("x", encoding="utf-8")
    with pytest.raises(FileExistsError):
        choose_name(tmp_path, "NOTES.md", "STUDY_NOTES.md")


@pytest.mark.parametrize("name", ["LICENSE", "LICENCE.md", "COPYING", "license.txt", "UNLICENSE"])
def test_licence_file_is_found_under_its_usual_names(tmp_path: Path, name):
    (tmp_path / "src").mkdir()
    (tmp_path / name).write_text("terms", encoding="utf-8")
    assert find_licence_file(tmp_path) == name
    assert find_licence_file(tmp_path / "src") is None

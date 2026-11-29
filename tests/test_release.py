"""The version, the release notes and what a release publishes agree."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _notes_module():
    spec = importlib.util.spec_from_file_location(
        "release_notes", ROOT / "packaging" / "release_notes.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


notes = _notes_module()


def _pyproject_version() -> str:
    tomllib = pytest.importorskip("tomllib")
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    return tomllib.loads(text)["project"]["version"]


def test_the_package_reports_the_version_in_pyproject():
    import launcher

    assert launcher.__version__ == _pyproject_version()


def test_palaunch_version_prints_it(capsys):
    import launcher
    from launcher.cli import main

    with pytest.raises(SystemExit) as stop:
        main(["--version"])
    assert stop.value.code == 0
    assert capsys.readouterr().out.strip() == f"palaunch {launcher.__version__}"


@pytest.mark.parametrize(
    ("version", "title", "pre"),
    [
        ("1.1.0", "Profile Auto Launcher 1.1.0", False),
        ("1.1.0rc1", "Profile Auto Launcher 1.1.0 Release Candidate 1", True),
        ("2.0.0b3", "Profile Auto Launcher 2.0.0 Beta 3", True),
        ("2.0.0a1", "Profile Auto Launcher 2.0.0 Alpha 1", True),
    ],
)
def test_titles_and_pre_releases(version, title, pre):
    assert notes.title(version) == title
    assert notes.is_prerelease(version) is pre


def test_the_changelog_section_stops_at_the_next_version():
    changelog = (
        "# Changelog\n\n## [Unreleased]\n\n## [1.1.0] - 2026-11-29\n\n### Added\n\n- A thing.\n\n"
        "## [1.0.0] - 2026-09-07\n\n- Old.\n"
    )
    assert notes.changelog_section("1.1.0", changelog) == "### Added\n\n- A thing."
    assert notes.changelog_section("9.9.9", changelog) == ""


def test_the_notes_fall_back_to_the_changelog(tmp_path):
    (tmp_path / "CHANGELOG.md").write_text(
        "## [1.2.0] - 2026-12-01\n\n- Faster.\n", encoding="utf-8"
    )
    body = notes.notes("1.2.0", "owner/repo", root=tmp_path)
    assert body.startswith("- Faster.")
    assert "pre-release" not in body


def test_pre_release_notes_link_every_download_for_the_tag(tmp_path):
    (tmp_path / "docs" / "releases").mkdir(parents=True)
    (tmp_path / "docs" / "releases" / "1.2.0rc1.md").write_text("Hello.\n", encoding="utf-8")
    body = notes.notes("1.2.0rc1", "owner/repo", root=tmp_path)
    assert "pre-release" in body and "Hello." in body
    base = "https://github.com/owner/repo/releases/download/v1.2.0rc1/"
    for name in (
        "palaunch-setup-1.2.0rc1.exe",
        "palaunch-1.2.0rc1-macos-arm64.pkg",
        "palaunch-1.2.0rc1-macos-x86_64.pkg",
        "palaunch-1.2.0rc1-linux-x86_64.deb",
        "palaunch-1.2.0rc1-windows-x86_64.zip",
    ):
        assert f"({base}{name})" in body
    assert "Run anyway" in body
    assert "Run anyway" not in notes.notes("1.2.0rc1", "owner/repo", signed=True, root=tmp_path)


def test_this_version_has_release_notes_and_a_changelog_entry():
    version = _pyproject_version()
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert notes.changelog_section(version, changelog), f"CHANGELOG.md has no [{version}]"
    body = notes.notes(version, "MuszKarol/profile-auto-launcher")
    assert "—" not in body, "the release notes use a long dash"


def test_the_workflow_publishes_no_python_package():
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "gh-action-pypi-publish" not in workflow
    assert "environment:" not in workflow  # the PyPI job's approval gate
    for built in ("build-deb.sh", "build-pkg.sh", "palaunch.iss", "release_notes.py"):
        assert built in workflow

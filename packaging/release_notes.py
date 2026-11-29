"""The title and body of a GitHub release.

    python packaging/release_notes.py title 1.1.0rc1
    python packaging/release_notes.py notes 1.1.0rc1 MuszKarol/profile-auto-launcher
    python packaging/release_notes.py prerelease 1.1.0rc1     # exit 0 when it is one

The body starts with docs/releases/<version>.md when that file exists, else
with the version's section of CHANGELOG.md, and goes on with a table of the
downloads linked for this tag and how to check them. Standard library only,
so the release job needs nothing installed.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "Profile Auto Launcher"

_PRE = re.compile(r"^(?P<base>\d+\.\d+\.\d+)(?P<kind>a|b|rc)(?P<number>\d+)$")
_KINDS = {"a": "Alpha", "b": "Beta", "rc": "Release Candidate"}


def is_prerelease(version: str) -> bool:
    return _PRE.match(version) is not None


def title(version: str) -> str:
    """`Profile Auto Launcher 1.1.0 Release Candidate 1`, or `... 1.1.0`."""
    match = _PRE.match(version)
    if match is None:
        return f"{NAME} {version}"
    kind = _KINDS[match["kind"]]
    return f"{NAME} {match['base']} {kind} {match['number']}"


def changelog_section(version: str, changelog: str) -> str:
    """The text under `## [version]` up to the next `## ` heading."""
    lines = changelog.splitlines()
    heading = re.compile(rf"^## \[{re.escape(version)}\]")
    start = next((i for i, line in enumerate(lines) if heading.match(line)), None)
    if start is None:
        return ""
    body = []
    for line in lines[start + 1 :]:
        if line.startswith("## ") or line.startswith("[Unreleased]:"):
            break
        body.append(line)
    return "\n".join(body).strip()


def downloads(version: str) -> list[tuple[str, str, str]]:
    """(platform, installer, portable archive) for every build the release carries."""
    return [
        (
            "Windows 10 and 11",
            f"palaunch-setup-{version}.exe",
            f"palaunch-{version}-windows-x86_64.zip",
        ),
        (
            "macOS, Apple silicon",
            f"palaunch-{version}-macos-arm64.pkg",
            f"palaunch-{version}-macos-arm64.tar.gz",
        ),
        (
            "macOS, Intel",
            f"palaunch-{version}-macos-x86_64.pkg",
            f"palaunch-{version}-macos-x86_64.tar.gz",
        ),
        (
            "Linux, Debian and Ubuntu",
            f"palaunch-{version}-linux-x86_64.deb",
            f"palaunch-{version}-linux-x86_64.tar.gz",
        ),
    ]


def notes(version: str, repo: str, *, signed: bool = False, root: Path = ROOT) -> str:
    base = f"https://github.com/{repo}/releases/download/v{version}"

    def link(name: str) -> str:
        return f"[`{name}`]({base}/{name})"

    own = root / "docs" / "releases" / f"{version}.md"
    if own.is_file():
        intro = own.read_text(encoding="utf-8").strip()
    else:
        intro = changelog_section(version, (root / "CHANGELOG.md").read_text(encoding="utf-8"))

    parts: list[str] = []
    if is_prerelease(version):
        parts.append(
            "> [!NOTE]\n"
            "> This is a pre-release for testing. It may change before the final "
            "version; please [report anything that looks wrong]"
            f"(https://github.com/{repo}/issues)."
        )
    if intro:
        parts.append(intro)

    rows = ["| Platform | Installer | Portable |", "|---|---|---|"]
    for where, setup, archive in downloads(version):
        rows.append(f"| {where} | {link(setup)} | {link(archive)} |")
    wheel = f"profile_auto_launcher-{version}-py3-none-any.whl"
    parts.append(
        "## Downloads\n\n"
        + "\n".join(rows)
        + "\n\nThe installers need nothing else: Python and every optional component are "
        "built in. After installing on macOS or Linux, run `palaunch install` once to "
        "start the launcher at login. With Python 3.10 or newer you can also "
        f"`pip install` the wheel, {link(wheel)}."
    )

    if not signed:
        parts.append(
            "## First launch\n\n"
            "The builds are not code-signed yet, so the system asks once:\n\n"
            "- **Windows:** SmartScreen shows *Windows protected your PC*. "
            "Choose **More info**, then **Run anyway**.\n"
            "- **macOS:** if the installer is blocked, open **System Settings, "
            "Privacy & Security** and choose **Open Anyway**."
        )

    parts.append(
        "## Verify a download\n\n"
        "Every file has a SHA-256 checksum and a build provenance attestation:\n\n"
        "```bash\n"
        "sha256sum -c SHA256SUMS.txt --ignore-missing\n"
        f"gh attestation verify palaunch-setup-{version}.exe --repo {repo}\n"
        "```"
    )
    return "\n\n".join(parts) + "\n"


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[0] == "title":
        print(title(argv[1]))
        return 0
    if len(argv) >= 2 and argv[0] == "prerelease":
        return 0 if is_prerelease(argv[1]) else 1
    if len(argv) >= 3 and argv[0] == "notes":
        sys.stdout.write(notes(argv[1], argv[2], signed="--signed" in argv[3:]))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

# Releasing

Cutting a release is one commit and one tag. `.github/workflows/release.yml`
does the rest: tests, frozen binaries for four targets, an installer for each
system, provenance attestations and a GitHub Release with checksums and
written notes. Nothing is uploaded to PyPI.

```bash
# 1. bump the version in pyproject.toml and src/launcher/__init__.py, move
#    CHANGELOG's "Unreleased" entries under the new version, and optionally
#    write docs/releases/<version>.md; commit
git commit -am "Release 1.1.0"

# 2. tag it: the tag must match the pyproject version or the run fails fast
git tag v1.1.0
git push origin v1.1.0
```

Watch the run under **Actions → Release**. Nothing is published until every
build and test job has passed.

## Pre-releases

Give the version a PEP 440 suffix: `1.1.0a1` (alpha), `1.1.0b1` (beta) or
`1.1.0rc1` (release candidate), and tag `v1.1.0rc1`. The release is then
marked **Pre-release** on GitHub, so it never becomes *Latest*, and its notes
open with a line saying it is for testing. The Debian package gets the version
`1.1.0~rc1` so that the final `1.1.0` replaces it.

## Release notes

`packaging/release_notes.py` writes the title and the body:

| Part | Comes from |
|------|------------|
| Title | the version: `Profile Auto Launcher 1.1.0`, `… 1.1.0 Release Candidate 1` |
| Introduction | `docs/releases/<version>.md` if it exists, else the version's section of `CHANGELOG.md` |
| Downloads | a table linking every installer and archive for this tag |
| First launch | how to get past SmartScreen and Gatekeeper, left out once both platforms are signed |
| Verify | the checksum and attestation commands |

GitHub then appends the merged pull requests and a compare link. Preview the
body before tagging:

```bash
python packaging/release_notes.py notes 1.1.0rc1 MuszKarol/profile-auto-launcher
```

Screenshots in `docs/releases/<version>.md` need full
`raw.githubusercontent.com/.../v<version>/...` URLs: a release body does not
resolve paths relative to the repository.

## Trying it without publishing

**Actions → Release → Run workflow** builds, smoke-tests and attests
everything but publishes nothing. The files are on the run's page under
**Artifacts**. Use this after changing the workflow or the packaging.

Locally:

```bash
pip install build pyinstaller ".[full]"
python -m build
pyinstaller packaging/palaunch.spec       # -> dist/palaunch, dist/palaunchw
```

Then the installer for the system you are on, from the binaries in `dist/`:

```bash
iscc /DVersion=1.1.0rc1 /DNumericVersion=1.1.0 packaging\palaunch.iss   # Windows, needs Inno Setup
bash packaging/macos/build-pkg.sh 1.1.0rc1                                # macOS
bash packaging/linux/build-deb.sh 1.1.0rc1                                # Debian, Ubuntu
```

## One-time setup

Nothing is required: the release job uses the workflow's own token. The
sections below are optional.

### Attestations

Already on. Every artifact gets a Sigstore provenance attestation through
`actions/attest-build-provenance`, which needs no keys or secrets — the
signing identity is the workflow run itself. Anyone can check that a download
came from this repository's CI:

```bash
gh attestation verify palaunch-1.0.0-linux-x86_64.tar.gz --repo MuszKarol/profile-auto-launcher
sha256sum -c SHA256SUMS.txt --ignore-missing
```

### Platform code signing (optional)

Attestations prove where a binary came from. They do **not** stop macOS
Gatekeeper or Windows SmartScreen from warning about an unidentified
developer — that needs a platform certificate, which costs money and is tied
to a person or company.

The workflow signs when the secrets exist and ships unsigned binaries when
they don't, so you can add this later without touching the workflow.

**macOS** (Apple Developer Program, ~99 USD/year):

| Secret | What it is |
|--------|------------|
| `MACOS_CERTIFICATE` | base64 of your "Developer ID Application" `.p12` |
| `MACOS_CERTIFICATE_PASSWORD` | password for that `.p12` |
| `MACOS_SIGNING_IDENTITY` | e.g. `Developer ID Application: Your Name (TEAMID)` |
| `APPLE_ID`, `APPLE_TEAM_ID`, `APPLE_APP_PASSWORD` | notarisation; optional, but without it Gatekeeper still complains |

```bash
base64 -i DeveloperID.p12 | pbcopy    # value for MACOS_CERTIFICATE
```

**Windows** (code-signing certificate from any CA):

| Secret | What it is |
|--------|------------|
| `WINDOWS_CERTIFICATE` | base64 of the `.pfx` |
| `WINDOWS_CERTIFICATE_PASSWORD` | password for the `.pfx` |

The binaries are signed before Inno Setup packages them, so the installer
carries signed contents; signing the installer itself is one more `signtool`
call in the same step if you need it.

> An OV certificate does not reset SmartScreen reputation immediately — new
> binaries stay flagged until enough downloads accumulate. An EV certificate
> starts with reputation, and costs considerably more.

## What gets published

| File | What it is |
|------|------------|
| `palaunch-setup-<v>.exe` | Windows installer (Inno Setup): Start Menu entry, login item, uninstaller |
| `palaunch-<v>-macos-arm64.pkg`, `…-macos-x86_64.pkg` | macOS installer: `palaunch` in `/usr/local/bin`, sample profiles |
| `palaunch-<v>-linux-x86_64.deb` | Debian/Ubuntu package: `/usr/bin/palaunch`, menu entry, icons |
| `palaunch-<v>-windows-x86_64.zip`, `…-linux-x86_64.tar.gz`, `…-macos-*.tar.gz` | portable archives |
| `profile_auto_launcher-<v>.tar.gz`, `…-py3-none-any.whl` | sdist and wheel, for `pip install` from a file |
| `SHA256SUMS.txt` | checksums of everything above |

Each archive carries both binaries (`palaunch` and the console-free
`palaunchw`), the sample profiles, the example plugin, the README, the
changelog, `docs/` and the licence — enough to run without installing Python.
Running `./palaunch install` from an unpacked archive opens the same setup
window the Windows installer runs.

## If a release goes wrong

- **Tag/version mismatch** — the `verify` job fails before anything is built.
  Fix `pyproject.toml`, delete the tag (`git push --delete origin v1.0.0`),
  re-tag.
- **The release already exists** (a re-run after a partial failure): delete
  it on GitHub, or with `gh release delete v1.1.0`, and re-run the job.
- **A binary job fails** — the release job depends on all of them, so nothing
  is released. Fix and re-tag.

<div align="center">

<img src="assets/icon.svg" width="88" alt="">

# Profile Auto Launcher

**One window opens your whole working context** — the apps, the tabs, the
containers, the terminals. Pick *Dev*, *Work* or *Gaming*; `palaunch stop`
closes it all again.

Windows · Linux · macOS · Python 3.10+ · MIT

[![Release](https://img.shields.io/github/v/release/MuszKarol/profile-auto-launcher?include_prereleases&sort=semver)](https://github.com/MuszKarol/profile-auto-launcher/releases)
[![CI](https://github.com/MuszKarol/profile-auto-launcher/actions/workflows/ci.yml/badge.svg)](https://github.com/MuszKarol/profile-auto-launcher/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

<br>

<img src="docs/screenshots/launcher.png" width="620" alt="The launcher: a search line over the Dev, Evening, Focus, Gaming and Work profiles, each with its icon, hotkey or trigger time, and a footer with Actions and Run">

</div>

---

## Install

Download the installer for your system from the
[releases page](https://github.com/MuszKarol/profile-auto-launcher/releases).
Each one has Python and every optional component built in.

| You are on | Download | Then |
|---|---|---|
| **Windows 10/11** | `palaunch-setup-<version>.exe` | Run it. Per-user, no administrator prompt. |
| **macOS** | `palaunch-<version>-macos-arm64.pkg` (Apple silicon) or `…-macos-x86_64.pkg` (Intel) | Open it, then run `palaunch install` once. |
| **Debian, Ubuntu** | `palaunch-<version>-linux-x86_64.deb` | `sudo apt install ./palaunch-<version>-linux-x86_64.deb`, then `palaunch install` |
| **Other Linux** | `palaunch-<version>-linux-x86_64.tar.gz` | Unpack it and run `./palaunch install` |
| **Python 3.10+** | | `pip install git+https://github.com/MuszKarol/profile-auto-launcher` then `palaunch install` |

`palaunch install` copies the sample profiles, writes the editor schema, adds a
menu entry and registers the login item. Installed with pip, it also adds the
optional components that are missing (the system tray, the global hotkey,
secrets and process probes). Add `--cli` to skip the window, `--no-components`
to leave the packages alone, `--uninstall` to undo it. Your profiles are never
touched either way.

> Installing with pip on Debian/Ubuntu also needs `sudo apt install python3-tk`
> for the windows. Without it the command line still does everything.

---

## Quick start

### 1. Make a profile

```bash
palaunch new "My Setup" --gui                 # wizard — lists what you have installed
palaunch new "My Setup" --app code --url http://localhost:3000
palaunch record "My Setup" --duration 120     # just work; it watches and writes the YAML
```

Or write the file yourself:

```yaml
name: Dev
description: Spin up the full dev environment
hotkey: <ctrl>+<alt>+d

steps:
  - type: app
    name: VS Code
    path:
      windows: "%LOCALAPPDATA%\\Programs\\Microsoft VS Code\\Code.exe"
      linux: /usr/bin/code
    window: {monitor: 1, position: left-half}

  - type: command
    name: docker
    run: ["docker", "compose", "up", "-d"]

  - type: wait_for            # don't open the tab before the server answers
    url: http://localhost:8080

  - type: url
    url: http://localhost:8080

  - type: rsync               # mirror today's notes to the NAS
    src: ~/notes
    dest: nas:/volume1/notes
    delete: true

teardown:                     # what `palaunch stop Dev` does
  - type: command
    run: ["docker", "compose", "down"]
```

### 2. Check it, then run it

```bash
palaunch run "My Setup" --dry-run    # describes every step, executes nothing
palaunch run "My Setup"
palaunch stop "My Setup"             # teardown, then close what it opened
```

### 3. Make it resident

```bash
palaunch tray
```

`Alt+Space` opens the launcher from anywhere. The tray also fires per-profile
`hotkey:` bindings and scheduled profiles, and setup registers it to start at
login.

---

## The two windows

### The launcher — `Alt+Space`, or `palaunch pick`

- Type to filter, `↑↓` to move, `→` to preview the steps, `Enter` to run.
- Searches **profiles and installed applications together**: type `firef`,
  press Enter, and only Firefox opens — no profile needed.
- Everything it starts is tracked, so `palaunch status` sees it and
  `palaunch stop "Quick launch"` closes it.
- `Ctrl+K` opens the actions for the selected row: run, preview, edit, stop,
  or the manager.
- Quiet on purpose: neutral greys, one blue for what is selected or running,
  red only for a step that failed, and no emoji. Hierarchy comes from weight
  and space, which is what keeps a dense window readable.

<p align="center">
  <img src="docs/screenshots/launcher-preview.png" width="49%" alt="The launcher with the step preview open: the twelve steps of the Dev profile, each with an icon for its type">
  <img src="docs/screenshots/launcher-run.png" width="31.6%" alt="A run in progress: a progress bar at 7 of 12, finished steps with their times, a skipped step, and a spinner on the step that is running">
</p>

### The manager — `palaunch settings`, `Ctrl+,`, or the tray

| Page | What it does | CLI equivalent |
|------|--------------|----------------|
| Launch   | Run a profile, or one app by name; stop what is running | `run` / `app` / `stop` |
| Profiles | Create, edit, record, validate, switch | `new` / `edit` / `record` |
| Sync     | Git repo **and** rsync mirror of the profiles directory | `sync [--mirror]` |
| Activity | Past runs, per-step timings and failure rates, the log | `history` / `logs` |
| Settings | Every option, the credential store, the paths, setup | `config set` / `secret` / `where` |

<p align="center">
  <img src="docs/screenshots/manager-profiles.png" width="80%" alt="The Profiles page: the profile list with icons, hotkeys, trigger times and step counts, and Edit, Stop, more and Run on the selected row">
</p>

<p align="center">
  <img src="docs/screenshots/manager-activity.png" width="49%" alt="The Activity page: past runs as a table with a status mark, the profile, when it ran, steps that succeeded and how long it took">
  <img src="docs/screenshots/manager-settings.png" width="49%" alt="The Settings page: appearance and behaviour options with switches and tabs, and logging, sync, secrets, hotkeys, files and setup folded under More">
</p>

---

## How it works

- **Profiles are YAML files** in your config directory — `palaunch where`
  prints the exact path.
- **Steps form a graph, not a script.** A step waits for the ones before it,
  adjacent `parallel: true` steps run together, and `depends_on:` wires an
  explicit edge. A launch takes as long as its slowest branch, not the sum of
  its parts.
- **14 step types:** `app`, `command`, `script`, `url`, `env`, `kill`, `wait`,
  `wait_for`, `rsync`, `profile`, `notify`, `http`, `plugin`, `file`.
- **Any step can be** conditional (`when: {platform: linux, on_battery: false}`),
  optional, retried, or given a timeout.
- **Values interpolate:** `{{ vars.project }}`, `{{ env.HOME }}` and
  `{{ secret.api_token }}` from your OS credential store.
- **Everything started is tracked** — which is what makes `palaunch stop` and
  `palaunch switch Gaming` work.

### Commands worth knowing

```bash
palaunch list                # what profiles you have
palaunch run Dev             # …or the default profile, if you name none
palaunch app firefox         # just one program, no profile needed
palaunch last                # re-run whatever you ran last
palaunch status              # what's running right now
palaunch switch Gaming       # stop everything else, then run this
palaunch sync --mirror       # rsync the profiles to your NAS or USB stick
palaunch settings            # the manager window
palaunch where               # every path and hotkey the launcher uses
```

`palaunch --help` lists the rest.

---

## Documentation

- **[docs/REFERENCE.md](docs/REFERENCE.md)** — architecture, execution model,
  every step type, condition, placeholder and setting, and the full command list.
- **[RELEASING.md](RELEASING.md)** — how a version is cut.
- **[CHANGELOG.md](CHANGELOG.md)** — what changed.

## Contributing

```bash
pip install -e ".[full,dev]"
pytest                       # GUI tests skip without a display; use xvfb-run on Linux
ruff check src tests && ruff format --check src tests
python -m launcher.branding assets     # regenerate the icon files
```

Set `PAL_INCLUDE_CWD=1` to also pick up `./profiles/` from the repository. It
is opt-in on purpose: running `palaunch` in an unfamiliar directory that
happens to contain `profiles/*.yaml` would otherwise execute whatever those
files declare.

## License

MIT — see [LICENSE](LICENSE).

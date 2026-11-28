# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[semantic versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- **Setup installs the optional components it finds missing.** The setup
  window and `palaunch install --cli` check whether the system tray, global
  hotkey, secrets and process-probe packages can be imported and, if not,
  install them with pip into the Python the launcher runs on, so a plain
  `pip install profile-auto-launcher` ends up with every feature working. A
  package pip cannot install leaves a note with the command to try; the rest
  of setup carries on. `--no-components` (or the checkbox under Options)
  skips it, and a frozen build, which carries them all, never asks.

### Changed

- **Messages no longer use long dashes.** Command-line output, notifications,
  log lines and the sample profiles' descriptions use a full stop, a comma or
  a colon instead (`No log file yet. Run a profile first.`), and a test keeps
  it that way.
- **The manager is redrawn to match the launcher.** A drawn side menu whose
  selected page shows its icon in the highlight colour, with the launcher and
  its hotkey at the bottom; page titles without a line of explanation; rounded
  cards, buttons, fields and tabs; switches instead of checkboxes. Profiles
  carry their actions (edit, stop, more, Run) on the selected row instead of a
  bar of nine buttons, Launch shows what is running in a card, Activity lists
  runs as a table ("Today 09:00", "7 / 7", "6.4s"), and Settings keeps
  appearance and behaviour open while logging, sync targets, secrets,
  hotkeys and files fold under "More".
- **The launcher is redrawn.** Rows are one line each: an icon tile for the
  profile (from its `icon:`, else guessed from its name and tags), its name,
  and on the right only its hotkey as key caps or the time its trigger runs
  it. The selected row is a rounded highlight, a running profile carries a
  dot, the window has rounded corners on Windows, and the seven key hints are
  now a footer with the step count, **Actions Ctrl+K** and **Run ⏎**.
- **Ctrl+K opens the actions menu** (run, preview, edit, stop, manager)
  instead of stopping the selected profile at once. Stop is in that menu.
- **The step preview and run view list steps by name with a type icon.** The
  run view shows every step up front, ticks each off with its time, marks the
  one running with a spinner and a failed step that matters in red.
- **One highlight colour and one danger colour.** The palette stays neutral
  greys on a slightly lighter ground (`#111113`), with a blue `highlight` for
  selection, running state and progress and a red `danger` for a failed step.
  Captions are a step lighter (`#8b8b94`) so they pass 4.5:1 contrast.

- **Every control is drawn in the palette.** Checkboxes, drop-downs and
  scrollbars no longer fall back to Tk's native widgets, which on Linux drew
  bevelled boxes and arrowed slabs. Buttons, fields and menus share one
  height, brighten their outline on hover, and buttons fire on release.
- **Lists are rows, not padded monospace text.** Profiles, launch results,
  editor steps and secrets show a bold name, a quieter description, outlined
  tags (`default`, a hotkey as `Ctrl+Alt+D`) and a count, with keyboard
  navigation and an ellipsis instead of a clipped last letter.
- **The manager breathes.** Page actions sit in the header, Sync shows its two
  methods side by side, Settings puts each option's help under its name, and
  the output pane opens by itself when there is something to read.
- **The launcher shows progress.** A run shows a bar and "4 of 12", each step
  is marked done, skipped or failed with an icon, and the shortcut hints are
  keycaps.

- **The interface is monochrome.** Deep black ground (`#09090b`), cards a step
  above it, white as the only accent — primary buttons are solid white with
  black text — and two text tones over it. There are no semantic colours left,
  so status is carried by weight and tone instead: a failure is the brightest
  text on screen, ordinary success is body text, and anything skipped or
  inactive drops to grey. The light palette is the same system inverted.
- **Icons only where they mean something.** `launcher.icons` draws a small
  outline set on a 24-unit grid — one per navigation entry, and one on the
  buttons whose verb has a familiar shape (run, add, remove, move, open a
  folder). Page headers carry none, since the navigation already shows it.
  They are strokes on a canvas rather than an icon font, so they take the
  palette's colour and look the same on Windows, macOS and Linux.
- **No emoji, anywhere.** The wizard's presets, the sample profiles, the
  recorder's output, the tray menu, the launcher's rows and every status line
  are plain text: "running", "default", "failed", "skipped". A profile's
  `icon:` key is still accepted so older files keep loading, but nothing draws
  it. `tests/test_design.py` fails the build if a hue, a decorative glyph or an
  emoji comes back.
- The application mark is the window ground with the one accent on it: a black
  rounded square holding a white prompt.

## [1.0.0] — 2026-09-07

The interface release: one dark theme across every window, a launcher that
opens single applications as readily as whole profiles, a real installer, and
rsync back where it belongs.

### Added

- **Launch a single application by name.** `launcher.apps` indexes what is
  installed — `.desktop` entries, Start Menu shortcuts, macOS app bundles and
  everything on `PATH` — and the launcher lists those matches under the
  profiles. Type `firef`, press Enter, and only Firefox opens. Ad-hoc launches
  are tracked under "Quick launch", so `palaunch status` sees them and
  `palaunch stop` closes them. Also `palaunch app <name>` and the manager's
  new Launch page.
- **The `rsync` step type**, and `palaunch sync --mirror`. `launcher.mirror`
  uses the real rsync when it is installed — the only thing that can reach
  `user@host:/path` — and a built-in walker for local targets when it is not,
  so mirroring works on a bare Windows box too. `--pull` brings a directory
  back, `--dry-run` reports without touching anything, and the Sync page
  offers both.
- **A real setup wizard.** `palaunch install` opens a window that copies the
  sample profiles, writes the JSON Schema, adds a menu entry and registers the
  login item — and `palaunch install --uninstall` removes exactly those,
  leaving your profiles alone. `launcher.install` holds the operations with no
  Tk in sight, so the window, the CLI, the shell scripts and the tests all
  drive the same code.
- **A Windows installer**: `packaging/palaunch.iss` builds
  `palaunch-setup-<version>.exe` (per-user, no administrator prompt, entry in
  "Apps & features", uninstaller), and the release workflow attaches it with a
  checksum and a provenance attestation.
- **A new-profile wizard** in place of the old name prompt: presets, a picker
  over the installed applications, pages to open, processes to close first, a
  side-by-side window layout — all validated through the real loader before
  anything is written. `launcher.scaffold` is the headless half, so
  `palaunch new --app code --url http://localhost:3000` builds the same file.
- **An icon drawn in code.** `launcher.branding` renders the `>_` mark to PNG,
  ICO and SVG in pure Python, for the tray, the window icons, the installers
  and the README. A CI job regenerates `assets/` and fails if the committed
  files have drifted.

### Changed

- **Every window redesigned, dark by default.** `launcher.theme` is now a real
  token set (roles, spacing, a type scale, a font stack resolved against what
  Tk actually has) and `launcher.ui` supplies the widgets Tk lacks — buttons,
  segmented tabs, cards and a scrollbar that belongs to the palette. The
  launcher sizes itself to its results instead of clipping them.
- **The manager is five pages, not seven.** Launch, Profiles, Sync, Activity
  and Settings; secrets and paths moved into Settings, and history and logs
  merged into Activity. `palaunch settings <page>` follows.
- The section list lives in `launcher.panel_model`, so the CLI no longer keeps
  a hand-maintained copy of it.
- The install scripts install the package and then call `palaunch install`,
  which halved them and means a shell script and the window can never register
  different things.
- The tray's *Settings…* entry is now *Manager…*, and the tray icon is the app
  mark rather than a rectangle drawn inline.

### Fixed

- Opening a step in the editor and saving it no longer disables it. `enabled`,
  `detach` and `track` default to true and are usually absent from the file;
  the form rendered them as unticked boxes and then wrote `false` back.
- Tk images are no longer cached across interpreters — the cached window icon
  outlived its window and raised at shutdown.
- Every window is built from one Tk root: the launcher hands over to the
  manager or the editor by hiding rather than closing, and the tests build
  their windows as children of a single root. Asking Tk for a second root took
  the whole process down with a bus error on macOS.
- `theme` now defaults to `dark` rather than `auto`, which on a desktop that
  will not say guessed light.

## [0.3.0] — 2026-08-21

### Added

- **Graphical configuration panel** (`launcher.panel`) covering everything the
  CLI can configure, on seven pages: Settings, Profiles, Secrets, Sync,
  History, Logs and Paths. Long-running actions stream into a console at the
  bottom of the window and never touch a widget from the worker thread.
  - Settings validates each value against the same bounds the panel declares,
    writes only what changed, and preserves keys it does not know about.
  - A setting currently forced by a `PAL_*` environment variable is marked as
    such, because writing the file would otherwise look like it worked.
- **Ways in.** The panel opens from the launcher's new **Settings** row, from
  `Ctrl+,` in the launcher, from the tray's *Settings…* entry, and from
  `palaunch settings [page]` or `palaunch config gui`.
- The HUD now carries `Action` rows alongside profiles, and opens even when no
  profiles exist yet — the Settings row is the way in for a new user.
- `launcher.panel_model`: the panel's field definitions, validation and
  reports, with no Tk involved, so they are covered by tests that run headless.
- A `package` CI job that builds the sdist and wheel, runs `twine check`, and
  installs the wheel into a clean virtualenv on every push.
- `CHANGELOG.md`, `MANIFEST.in` and `py.typed`.

### Fixed

- A `when: {command: …}` condition evaluated with an empty environment failed
  on Windows: handing `CreateProcess` an empty environment block stops the
  child before it starts, which silently turned every such condition false.
  Subprocess environments now go through `config.subprocess_env()`, which
  inherits the parent for an empty mapping and fills in the variables Windows
  cannot start a process without. This was the long-standing CI failure.
- CI ran the Tk tests with no display, so they skipped everywhere. The Linux
  jobs now run under Xvfb, and a step reports when tkinter is unavailable
  rather than letting the coverage vanish quietly.
- `palaunch settings` on a Python built without tkinter now names the package
  to install instead of raising `ImportError`.

### Changed

- CI and release workflows moved to `actions/checkout@v5`,
  `actions/setup-python@v6` and `actions/download-artifact@v5`, clearing the
  Node 20 deprecation warnings; both now run with an isolated `PAL_CONFIG_DIR`
  so a job never writes into a runner's real user config.
- The release workflow also enforces `ruff format --check` and ships `docs/`
  and `CHANGELOG.md` inside the binary archives.
- **README rewritten as a quick start** — install, first profile, how it works,
  in under 200 lines. The former README (architecture, execution model, full
  schema and command reference) moved to
  [`docs/REFERENCE.md`](docs/REFERENCE.md).
- `palaunch edit` and the panel share one "open this path" implementation, so
  both honour the `editor` setting identically.

## [0.2.0]

- Wayland window placement (Sway, Hyprland, KWin), virtual desktops and Spaces.
- Automated releases: PyPI via Trusted Publishing, frozen binaries for four
  targets, Sigstore provenance attestations.
- Test suite and CI across Windows, Linux and macOS on Python 3.10–3.13.

## [0.1.0]

- First release: YAML profiles, the async DAG executor, the HUD picker, the
  system tray, hotkeys, the scheduler, lifecycle commands, the recorder,
  secrets, git sync and the graphical profile editor.

[Unreleased]: https://github.com/MuszKarol/profile-auto-launcher/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/MuszKarol/profile-auto-launcher/releases/tag/v1.0.0
[0.3.0]: https://github.com/MuszKarol/profile-auto-launcher/releases/tag/v0.3.0
[0.2.0]: https://github.com/MuszKarol/profile-auto-launcher/releases/tag/v0.2.0
[0.1.0]: https://github.com/MuszKarol/profile-auto-launcher/releases/tag/v0.1.0

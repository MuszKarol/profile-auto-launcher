"""Data model behind the manager window.

Everything the manager needs to know that is *not* Tk lives here: which pages
it has, which settings exist and how each one is edited, how a typed-in string
becomes a stored value, and the read-only reports (launch results, paths,
profiles, history) it renders.

Keeping it separate is what makes the window testable — the whole model runs
without a display, so the rules that decide whether `max_parallel: -1` is
accepted are checked in CI rather than by clicking.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from launcher import settings

# The manager's pages, in nav order. The CLI offers the same names, so they
# live here — importing the panel would drag tkinter into `palaunch --help`.
SECTIONS = ("Launch", "Profiles", "Sync", "Activity", "Settings")


def version() -> str:
    """The installed package version, or "dev" from a source checkout."""
    import importlib.metadata as metadata

    try:
        return metadata.version("profile-auto-launcher")
    except metadata.PackageNotFoundError:
        return "dev"


@dataclass(frozen=True)
class Field:
    """One editable setting: how to label it, render it, and validate it."""

    key: str
    label: str
    kind: str  # bool | int | str | choice
    help: str = ""
    choices: tuple[str, ...] = ()
    minimum: int | None = None
    maximum: int | None = None


@dataclass(frozen=True)
class Group:
    title: str
    fields: tuple[Field, ...]


GROUPS: tuple[Group, ...] = (
    Group(
        "Appearance",
        (
            Field(
                "theme",
                "Theme",
                "choice",
                "Dark, light, or follow the desktop.",
                choices=("dark", "light", "auto"),
            ),
            Field(
                "hud_width",
                "Launcher width",
                "int",
                "In pixels, from 420 to 3000.",
                minimum=420,
                maximum=3000,
            ),
            Field(
                "hud_height",
                "Launcher height",
                "int",
                "In pixels; the launcher shrinks to fit shorter lists.",
                minimum=300,
                maximum=3000,
            ),
        ),
    ),
    Group(
        "Behaviour",
        (
            Field(
                "hotkey",
                "Global hotkey",
                "str",
                "Opens the launcher from anywhere, e.g. <alt>+<space>.",
            ),
            Field(
                "notifications", "Desktop notifications", "bool", "Toast when a profile finishes."
            ),
            Field("confirm_stop", "Confirm before stopping", "bool"),
            Field(
                "scheduler",
                "Honour profile triggers",
                "bool",
                "Runs profile `triggers:` while the tray is up.",
            ),
            Field(
                "window_management",
                "Place windows on screen",
                "bool",
                "Applies each step's `window:` block.",
            ),
            Field(
                "max_parallel",
                "Max parallel steps",
                "int",
                "0 means unlimited.",
                minimum=0,
                maximum=256,
            ),
            Field(
                "editor", "Text editor", "str", "Blank falls back to $EDITOR, then the OS default."
            ),
        ),
    ),
    Group(
        "Logging and history",
        (
            Field(
                "log_level",
                "Log level",
                "choice",
                choices=("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"),
            ),
            Field(
                "log_max_bytes",
                "Log size before rotating",
                "int",
                minimum=10_000,
                maximum=100_000_000,
            ),
            Field("log_backups", "Rotated logs kept", "int", minimum=0, maximum=50),
            Field("history_limit", "Run records kept", "int", minimum=10, maximum=100_000),
        ),
    ),
    Group(
        "Sync",
        (
            Field(
                "sync_remote",
                "Git remote for profiles",
                "str",
                "Used by `palaunch sync` and the Sync page.",
            ),
            Field(
                "sync_mirror",
                "rsync mirror target",
                "str",
                "A folder, a drive or user@host:/path for `palaunch sync --mirror`.",
            ),
        ),
    ),
)


def all_fields() -> list[Field]:
    return [field for group in GROUPS for field in group.fields]


def field_for(key: str) -> Field | None:
    return next((f for f in all_fields() if f.key == key), None)


class ValidationError(ValueError):
    """A submitted value is not usable for the field it belongs to."""


def coerce(field: Field, raw: Any) -> Any:
    """Turn a widget's raw value into what `settings.yaml` should hold."""
    if field.kind == "bool":
        return bool(raw)
    if field.kind == "choice":
        value = str(raw).strip()
        if field.choices and value not in field.choices:
            raise ValidationError(f"{field.label}: choose one of {', '.join(field.choices)}")
        return value
    if field.kind == "int":
        text = str(raw).strip()
        try:
            value = int(text)
        except ValueError:
            raise ValidationError(f"{field.label}: '{raw}' is not a whole number") from None
        if field.minimum is not None and value < field.minimum:
            raise ValidationError(f"{field.label}: must be at least {field.minimum}")
        if field.maximum is not None and value > field.maximum:
            raise ValidationError(f"{field.label}: must be at most {field.maximum}")
        return value
    return str(raw).strip()


def current_values() -> dict[str, Any]:
    """The effective value of every field the panel can edit."""
    conf = settings.load()
    return {field.key: getattr(conf, field.key) for field in all_fields()}


def defaults() -> dict[str, Any]:
    blank = settings.Settings()
    return {field.key: getattr(blank, field.key) for field in all_fields()}


def env_overrides() -> dict[str, str]:
    """Settings currently forced by a `PAL_*` variable -> the variable name.

    The panel says so out loud: writing the file would look like it worked and
    then be ignored, because environment variables win in `settings.load()`.
    """
    import os

    forced = {
        name: field_name
        for name, (field_name, _cast) in settings._ENV_OVERRIDES.items()
        if os.environ.get(name)
    }
    result = {field_name: name for name, field_name in forced.items()}
    if os.environ.get("PAL_NOTIFY") is not None:
        result["notifications"] = "PAL_NOTIFY"
    return {key: var for key, var in result.items() if field_for(key) is not None}


def validate(submitted: dict[str, Any]) -> dict[str, Any]:
    """Coerce every submitted value, raising on the first unusable one."""
    values: dict[str, Any] = {}
    for key, raw in submitted.items():
        field = field_for(key)
        if field is None:
            continue
        values[key] = coerce(field, raw)
    return values


def changes(submitted: dict[str, Any]) -> dict[str, Any]:
    """Validated values that actually differ from what is stored today."""
    current = current_values()
    return {k: v for k, v in validate(submitted).items() if current.get(k) != v}


def apply(submitted: dict[str, Any]) -> dict[str, Any]:
    """Persist the submitted settings. Returns the subset that changed."""
    diff = changes(submitted)
    if diff:
        settings.save(diff)
    return diff


# ── read-only reports ────────────────────────────────────────────────────


def paths_report() -> list[tuple[str, str]]:
    """The same facts as `palaunch where`, as label/value pairs."""
    from launcher import schema, windows
    from launcher.config import config_dir, profiles_dir, settings_path
    from launcher.logging_setup import log_path
    from launcher.state import history_path, state_path

    return [
        ("Config directory", str(config_dir())),
        ("Profiles", str(profiles_dir())),
        ("Settings file", str(settings_path())),
        ("Log file", str(log_path())),
        ("Run history", str(history_path())),
        ("State", str(state_path())),
        ("JSON Schema", str(schema.schema_path())),
        ("Window backend", windows.backend_name()),
    ]


def profile_rows() -> list[dict[str, Any]]:
    """One row per discovered profile, with live process counts folded in."""
    from launcher import icons, procs
    from launcher.config import discover_profiles

    try:
        active = procs.active_profiles()
    except Exception:  # a corrupt registry must not empty the profile list
        active = {}
    rows = []
    for profile in discover_profiles():
        rows.append(
            {
                "name": profile.name,
                "icon": profile.icon,
                "glyph": icons.for_profile(profile.name, profile.tags, profile.icon),
                "when": next((t.at for t in profile.triggers if t.at), ""),
                "description": profile.description,
                "steps": len(profile.steps),
                "default": profile.default,
                "hotkey": profile.hotkey,
                "running": len(active.get(profile.name, [])),
                "path": str(profile.source_path) if profile.source_path else "",
            }
        )
    return rows


def when_text(moment: Any, now: Any) -> str:
    """'Today 09:00', 'Yesterday 21:14', 'Wed 10:41' or '03 Nov 18:30'."""
    if moment is None:
        return ""
    days = (now.date() - moment.date()).days
    clock = moment.strftime("%H:%M")
    if days == 0:
        return f"Today {clock}"
    if days == 1:
        return f"Yesterday {clock}"
    if 1 < days < 7:
        return f"{moment.strftime('%a')} {clock}"
    return f"{moment.strftime('%d %b')} {clock}"


def run_rows(limit: int = 30, now: Any = None) -> list[dict[str, Any]]:
    """The run history as the Activity table shows it, most recent first."""
    from datetime import datetime

    from launcher.state import load_history

    now = now or datetime.now()
    rows = []
    for record in load_history(limit=limit):
        try:
            moment = datetime.fromisoformat(str(record["ts"]))
        except (KeyError, ValueError):
            moment = None
        ok, failed = int(record.get("ok", 0)), int(record.get("failed", 0))
        total = len(record.get("steps") or []) or ok + failed + int(record.get("skipped", 0))
        rows.append(
            {
                "profile": str(record.get("profile", "")),
                "kind": str(record.get("kind", "run")),
                "when": when_text(moment, now),
                "steps": f"{ok} / {total}",
                "time": f"{float(record.get('duration', 0)):.1f}s",
                "failed": failed > 0,
            }
        )
    return rows


def history_rows(limit: int = 30, profile: str | None = None) -> list[str]:
    from launcher.state import load_history

    lines = []
    for record in load_history(limit=limit, profile=profile):
        mark = "ok    " if record["failed"] == 0 else "failed"
        kind = "" if record.get("kind") == "run" else f" [{record.get('kind')}]"
        lines.append(
            f"{mark} {record['ts']}  {record['profile']:<16}{kind} "
            f"{record['ok']} ok, {record['failed']} failed, "
            f"{record['skipped']} skipped  ({record['duration']}s)"
        )
    return lines


def stats_rows(limit: int = 30, profile: str | None = None) -> list[str]:
    from launcher.state import step_stats

    rows = step_stats(profile=profile)[:limit]
    if not rows:
        return []
    lines = [f"{'profile':<14}{'step':<26}{'runs':>5}{'fail%':>7}{'avg s':>8}{'max s':>8}"]
    for row in rows:
        lines.append(
            f"{row['profile'][:13]:<14}{row['step'][:25]:<26}{row['runs']:>5}"
            f"{row['failure_rate'] * 100:>6.0f}%{row['avg_duration']:>8.2f}"
            f"{row['max_duration']:>8.2f}"
        )
    return lines


def hotkey_pairs() -> list[tuple[str, str]]:
    """(combination, what it does) for the launcher's own key and each profile's."""
    from launcher import hotkey
    from launcher.config import discover_profiles

    pairs = [(hotkey.default_combo(), "Open the launcher")]
    pairs += [(p.hotkey, f"Run {p.name}") for p in discover_profiles() if p.hotkey]
    return pairs


def hotkey_rows() -> list[str]:
    from launcher import hotkey
    from launcher.config import discover_profiles

    return hotkey.describe(discover_profiles())


def open_path(path: Any) -> str:
    """Open `path` in the configured editor, or the OS default handler.

    Shared by `palaunch edit` and the panel's "Open folder" buttons so both
    honour the `editor` setting. Raises OSError when nothing could be started.
    """
    import os
    import subprocess

    from launcher.config import PLATFORM

    target = str(path)
    editor = settings.load().editor or os.environ.get("EDITOR") or os.environ.get("VISUAL")
    if editor:
        subprocess.run([editor, target], check=False)
        return f"opened {target} in {editor}"
    if PLATFORM == "windows":
        os.startfile(target)  # type: ignore[attr-defined]
    elif PLATFORM == "darwin":
        subprocess.run(["open", target], check=False)
    else:
        subprocess.run(["xdg-open", target], check=False)
    return f"opened {target}"


def launch_rows(query: str = "", limit: int = 40) -> list[dict[str, Any]]:
    """Profiles and applications matching `query`, profiles first.

    The Launch page and the HUD answer the same question; this is the answer
    without a widget attached, so it can be tested.
    """
    from launcher import apps, fuzzy, icons, procs
    from launcher.config import discover_profiles

    try:
        active = set(procs.active_profiles())
    except Exception:  # a corrupt registry must not empty the list
        active = set()
    query = query.strip()
    rows: list[dict[str, Any]] = []
    for profile in discover_profiles():
        rank = fuzzy.best(query, [profile.name, profile.description, *profile.tags])
        if rank is None:
            continue
        rows.append(
            {
                "kind": "profile",
                "name": profile.name,
                "detail": profile.description or f"{len(profile.steps)} steps",
                "rank": rank,
                "icon": icons.for_profile(profile.name, profile.tags, profile.icon),
                "hotkey": profile.hotkey,
                "when": next((t.at for t in profile.triggers if t.at), ""),
                "running": profile.name in active,
            }
        )
    rows.sort(key=lambda row: (-row["rank"], row["name"].lower()))
    if query:
        taken = {row["name"].lower() for row in rows}
        for app in apps.search(query, limit=limit):
            if app.name.lower() in taken:
                continue
            rows.append(
                {
                    "kind": "app",
                    "name": app.name,
                    "detail": apps.describe(app),
                    "rank": 0,
                    "icon": "window",
                    "hotkey": "",
                    "when": "",
                    "running": False,
                }
            )
    return rows[:limit]


def running_rows() -> list[str]:
    """One short label per running profile — what the Launch page shows."""
    from launcher import procs

    try:
        active = procs.active_profiles()
    except Exception:
        return []
    return [f"{name} ({len(running)})" for name, running in sorted(active.items())]

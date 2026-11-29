"""Minimal outline icons, drawn rather than shipped.

The interface uses icons sparingly — navigation entries and the buttons whose
verb has a well-known shape (run, add, remove, move) — so a whole icon font
would be a dependency for a couple of dozen glyphs. These are drawn on a Tk canvas from line segments in a
24×24 grid, in the Lucide manner: one stroke weight, round caps, no fills.

Because they are strokes rather than glyphs they take the palette's colour,
scale to any size, and look the same on Windows, macOS and Linux.
"""

from __future__ import annotations

import math
import tkinter as tk

GRID = 24.0
STROKE = 1.6


def _arc(cx: float, cy: float, r: float, start: float, end: float, steps: int = 12) -> tuple:
    """A polyline tracing a circular arc, angles in degrees, clockwise from 3 o'clock.

    Tk's own arcs cannot carry round caps, so curves are short polylines —
    at icon sizes the segments are below a pixel and read as a curve.
    """
    points: list[float] = []
    for i in range(steps + 1):
        angle = math.radians(start + (end - start) * i / steps)
        points += [round(cx + r * math.cos(angle), 2), round(cy + r * math.sin(angle), 2)]
    return ("line", *points)


# Each icon is a list of shapes on the 24×24 grid:
#   ("line", x1, y1, x2, y2, …)  polyline through the points
#   ("oval", x1, y1, x2, y2)     circle or ellipse in that box
#   ("rect", x1, y1, x2, y2)     rectangle
ICONS: dict[str, list[tuple]] = {
    # a terminal prompt — the application mark
    "terminal": [
        ("rect", 3, 4, 21, 20),
        ("line", 7.5, 9, 10.5, 12, 7.5, 15),
        ("line", 13, 15.5, 17, 15.5),
    ],
    # ── navigation ──
    # play in a circle — Launch
    "play": [
        ("oval", 3, 3, 21, 21),
        ("line", 10, 8.5, 15.5, 12, 10, 15.5, 10, 8.5),
    ],
    # stacked sheets — Profiles
    "layers": [
        ("line", 12, 3, 21, 7.5, 12, 12, 3, 7.5, 12, 3),
        ("line", 3, 12.5, 12, 17, 21, 12.5),
        ("line", 3, 16.5, 12, 21, 21, 16.5),
    ],
    # two arrows chasing round a circle — Sync
    "sync": [
        _arc(12, 12, 8, 200, 340),
        ("line", 20.5, 5.5, 19.5, 9.3, 15.8, 8.4),
        _arc(12, 12, 8, 20, 160),
        ("line", 3.5, 18.5, 4.5, 14.7, 8.2, 15.6),
    ],
    # a pulse line — Activity
    "activity": [
        ("line", 3, 12, 7, 12, 10, 4, 14, 20, 17, 12, 21, 12),
    ],
    # sliders — Settings
    "sliders": [
        ("line", 4, 7, 11, 7),
        ("line", 17, 7, 20, 7),
        ("oval", 11, 4.5, 16, 9.5),
        ("line", 4, 17, 7, 17),
        ("line", 13, 17, 20, 17),
        ("oval", 7, 14.5, 12, 19.5),
    ],
    # a box being opened — the setup wizard
    "package": [
        ("line", 12, 3, 20.5, 7.5, 20.5, 16.5, 12, 21, 3.5, 16.5, 3.5, 7.5, 12, 3),
        ("line", 3.5, 7.5, 12, 12, 20.5, 7.5),
        ("line", 12, 12, 12, 21),
    ],
    # ── actions ──
    "run": [("line", 7, 4.5, 19, 12, 7, 19.5, 7, 4.5)],
    "stop": [("rect", 6, 6, 18, 18)],
    "plus": [("line", 12, 5, 12, 19), ("line", 5, 12, 19, 12)],
    "minus": [("line", 5, 12, 19, 12)],
    "check": [("line", 5, 12.5, 10, 17.5, 19.5, 7)],
    "close": [("line", 6, 6, 18, 18), ("line", 18, 6, 6, 18)],
    "search": [("oval", 4, 4, 17, 17), ("line", 15.5, 15.5, 20, 20)],
    "edit": [
        ("line", 4, 20, 4.5, 16, 15.5, 5, 19, 8.5, 8, 19.5, 4, 20),
        ("line", 13, 7.5, 16.5, 11),
    ],
    "trash": [
        ("line", 4, 6.5, 20, 6.5),
        ("line", 9, 6.5, 9, 4, 15, 4, 15, 6.5),
        ("line", 6, 6.5, 7, 20, 17, 20, 18, 6.5),
        ("line", 10, 10.5, 10, 16),
        ("line", 14, 10.5, 14, 16),
    ],
    "folder": [("line", 3, 19, 3, 5, 9.5, 5, 11.5, 7.5, 21, 7.5, 21, 19, 3, 19)],
    "refresh": [
        _arc(12, 12, 8, 0, 300, 20),
        ("line", 20, 3.5, 20, 7.8, 15.8, 7.8),
    ],
    "record": [("oval", 3, 3, 21, 21), ("oval", 9, 9, 15, 15)],
    "arrow-up": [("line", 12, 19, 12, 5), ("line", 6, 11, 12, 5, 18, 11)],
    "arrow-down": [("line", 12, 5, 12, 19), ("line", 6, 13, 12, 19, 18, 13)],
    "upload": [
        ("line", 12, 15, 12, 4),
        ("line", 7.5, 8.5, 12, 4, 16.5, 8.5),
        ("line", 4, 15, 4, 20, 20, 20, 20, 15),
    ],
    "download": [
        ("line", 12, 4, 12, 15),
        ("line", 7.5, 10.5, 12, 15, 16.5, 10.5),
        ("line", 4, 15, 4, 20, 20, 20, 20, 15),
    ],
    "chevron-down": [("line", 7, 10, 12, 15, 17, 10)],
    "chevron-right": [("line", 10, 7, 15, 12, 10, 17)],
    "chevron-up": [("line", 7, 14, 12, 9, 17, 14)],
    "dots": [("oval", 5, 11, 7, 13), ("oval", 11, 11, 13, 13), ("oval", 17, 11, 19, 13)],
    "lock": [("rect", 5, 11, 19, 20), ("line", 8, 11, 8, 8, 10, 5, 14, 5, 16, 8, 16, 11)],
    "bookmark": [("line", 6, 4, 18, 4, 18, 21, 12, 17, 6, 21, 6, 4)],
    "keyboard": [
        ("rect", 2, 6, 22, 18),
        ("line", 6, 10, 7, 10),
        ("line", 10, 10, 11, 10),
        ("line", 14, 10, 15, 10),
        ("line", 18, 10, 19, 10),
        ("line", 8, 14, 16, 14),
    ],
    # ── profiles: one shape per kind of working context ──
    "code": [("line", 8, 7, 3, 12, 8, 17), ("line", 16, 7, 21, 12, 16, 17)],
    "briefcase": [
        ("rect", 3, 7, 21, 20),
        ("line", 9, 7, 9, 4.5, 15, 4.5, 15, 7),
        ("line", 3, 12.5, 21, 12.5),
    ],
    "target": [("oval", 3, 3, 21, 21), ("oval", 7, 7, 17, 17), ("oval", 11, 11, 13, 13)],
    "gamepad": [
        ("line", 6.5, 7, 17.5, 7, 21, 10.5, 21, 14.5, 17.5, 18, 6.5, 18, 3, 14.5, 3, 10.5, 6.5, 7),
        ("line", 7.5, 10.5, 7.5, 14.5),
        ("line", 5.5, 12.5, 9.5, 12.5),
        ("oval", 14.5, 10.5, 15.5, 11.5),
        ("oval", 16.8, 12.8, 17.8, 13.8),
    ],
    "sunset": [
        ("line", 3, 18, 21, 18),
        _arc(12, 18, 6, 180, 360),
        ("line", 12, 5, 12, 8),
        ("line", 5, 10.5, 7, 12.5),
        ("line", 19, 10.5, 17, 12.5),
    ],
    # ── step types, for the step lists ──
    "brackets": [("line", 9, 4, 6, 4, 6, 20, 9, 20), ("line", 15, 4, 18, 4, 18, 20, 15, 20)],
    "x-circle": [("oval", 3, 3, 21, 21), ("line", 9, 9, 15, 15), ("line", 15, 9, 9, 15)],
    "window": [("rect", 3, 4, 21, 20), ("line", 3, 9, 21, 9)],
    "globe": [("oval", 3, 3, 21, 21), ("line", 3, 12, 21, 12), ("oval", 8, 3, 16, 21)],
    "clock": [("oval", 3, 3, 21, 21), ("line", 12, 7, 12, 12, 15, 14)],
    "file": [("line", 6, 3, 14, 3, 19, 8, 19, 21, 6, 21, 6, 3), ("line", 14, 3, 14, 8, 19, 8)],
    "bell": [
        _arc(12, 11, 6, 180, 360),
        ("line", 6, 11, 6, 16, 4.5, 18, 19.5, 18, 18, 16, 18, 11),
        ("line", 10.5, 20.5, 13.5, 20.5),
    ],
}

# The icon each step type gets in a step list.
STEP_ICONS = {
    "app": "window",
    "command": "terminal",
    "script": "file",
    "url": "globe",
    "http": "globe",
    "env": "brackets",
    "kill": "x-circle",
    "wait": "clock",
    "wait_for": "clock",
    "notify": "bell",
    "profile": "layers",
    "plugin": "package",
    "file": "file",
    "rsync": "sync",
}

# Words in a profile's name or tags that pick its icon, first match wins.
_PROFILE_HINTS = (
    ("code", ("dev", "code", "ide", "build", "docker", "programming")),
    ("briefcase", ("work", "office", "meeting", "meetings", "email", "mail")),
    ("target", ("focus", "quiet", "deep-work", "study", "writing")),
    ("gamepad", ("gaming", "game", "games", "steam", "play", "fun")),
    ("sunset", ("evening", "night", "home", "routine", "wind-down")),
)


def for_profile(name: str, tags: list[str] | tuple[str, ...] = (), chosen: str = "") -> str:
    """The icon a profile is drawn with: its own `icon:` if it names one we
    have, else one guessed from its name and tags, else the stacked sheets."""
    if chosen in ICONS:
        return chosen
    words = {name.lower(), *name.lower().split(), *(tag.lower() for tag in tags)}
    for icon, hints in _PROFILE_HINTS:
        if words & set(hints):
            return icon
    return "layers"


def paint(
    canvas: tk.Canvas,
    name: str,
    x: float,
    y: float,
    size: int,
    colour: str,
    tags: str | tuple[str, ...] = (),
) -> None:
    """Draw icon `name` onto an existing canvas with its top-left at (x, y)."""
    scale = size / GRID
    width = max(1.0, STROKE * scale)
    for shape in ICONS.get(name, []):
        kind, *points = shape
        scaled = [
            value * scale + (x if index % 2 == 0 else y) for index, value in enumerate(points)
        ]
        if kind == "line":
            canvas.create_line(
                *scaled, fill=colour, width=width, capstyle="round", joinstyle="round", tags=tags
            )
        elif kind == "oval":
            canvas.create_oval(*scaled, outline=colour, width=width, tags=tags)
        elif kind == "rect":
            canvas.create_rectangle(*scaled, outline=colour, width=width, tags=tags)


def draw(
    parent: tk.Misc,
    name: str,
    size: int = 18,
    colour: str = "#ffffff",
    bg: str = "",
) -> tk.Canvas:
    """A canvas holding one icon. Unknown names give an empty canvas."""
    canvas = tk.Canvas(
        parent,
        width=size,
        height=size,
        bg=bg or parent.cget("bg"),
        highlightthickness=0,
        borderwidth=0,
        takefocus=0,
    )
    paint(canvas, name, 0, 0, size, colour)
    canvas.icon_name = name  # type: ignore[attr-defined]
    return canvas


def recolour(canvas: tk.Canvas, colour: str, bg: str | None = None) -> None:
    """Restyle an icon in place — what a hover or a selected tab needs."""
    for item in canvas.find_all():
        kind = canvas.type(item)
        if kind == "line":
            canvas.itemconfigure(item, fill=colour)
        else:
            canvas.itemconfigure(item, outline=colour)
    if bg is not None:
        canvas.configure(bg=bg)

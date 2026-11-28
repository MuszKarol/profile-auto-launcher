"""The launcher window: one search box over profiles, apps and actions.

Keyboard-first, Spotlight-shaped. Type to filter, ↑/↓ to move, → to preview
what a profile will do, Enter to run it, and then watch each step report as
it finishes. Typing the name of an installed application launches just that
one program, which is the fast path a whole profile is too much for.

Everything the launcher can reach is a row: profiles, applications, and
actions such as opening the manager window. One list, one ranking, one Enter.
Ctrl+K opens the actions for the selected row (edit, stop, the manager), so
the footer only has to name two keys.

Rows, the step preview and the run view are drawn on canvases rather than
built from frames: that is what lets them have rounded selections, icon tiles
and key caps, none of which Tk's own widgets can draw.
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from launcher import fuzzy, icons, theme, ui
from launcher.apps import App
from launcher.config import Profile, Step
from launcher.executor import StepResult, format_result, run_profile, stop_profile
from launcher.state import load_state
from launcher.ui import Kit

MAX_APP_RESULTS = 6

# Measured geometry, used to size the window to its content. Tk packs
# children past the edge of a frame rather than scrolling them, so the window
# has to be told how tall its list actually is.
ROW_HEIGHT = 42  # a 40 px row and the 2 px under it
GROUP_HEIGHT = 31  # a group label and its padding
CHROME_HEIGHT = 120  # search line, divider, list padding, footer and border
RESULT_HEIGHT = 28  # one line of the run view

# Type sizes in pixels. Tk reads a negative size as pixels, not points.
PX_SEARCH = 19
PX_TITLE = 14
PX_TEXT = 13
PX_SMALL = 12
PX_TINY = 11


@dataclass
class Action:
    """A non-profile row in the HUD. Duck-types the attributes rows read."""

    name: str
    description: str
    run: Callable[[], None]
    hint: str = ""
    tags: list[str] = field(default_factory=list)
    steps: tuple = ()
    default: bool = False
    hotkey: str = ""
    icon: str = ""
    keys: tuple[str, ...] = ()


@dataclass
class Row:
    """One line in the list, whatever it stands for."""

    kind: str  # profile | app | action
    name: str
    description: str
    tail: str
    payload: Any
    icon: str = "layers"
    keys: tuple[str, ...] = ()  # a hotkey, drawn as key caps
    when: str = ""  # the time a trigger runs it, e.g. "09:00"
    running: bool = False


def default_actions(hud: _Hud | None = None) -> list[Action]:
    """The actions every HUD offers. Kept a function so tests can substitute.

    Given the launcher it belongs to, the manager opens as a child of it:
    one Tk root per process, however many windows the user walks through.
    """

    def open_manager() -> None:
        from launcher.panel import open_panel

        open_panel(parent=hud.root if hud is not None else None)

    return [
        Action(
            name="Settings",
            description="Open the manager: profiles, apps, sync, settings",
            run=open_manager,
            tags=["settings", "config", "preferences", "options", "manager"],
            hint="open manager",
            icon="sliders",
            keys=("Ctrl", ","),
        )
    ]


def _match(query: str, entry: Profile | Action) -> int | None:
    """Best score across a row's name, description and tags, or None."""
    return fuzzy.best(query, [entry.name, entry.description, *entry.tags])


def _active_names() -> set[str]:
    from launcher import procs

    try:
        return set(procs.active_profiles())
    except Exception:
        return set()


def _keys(combo: str) -> tuple[str, ...]:
    """'<ctrl>+<alt>+d' → ('Ctrl', 'Alt', 'D'), one key cap each."""
    return tuple(part for part in ui.pretty_keys(combo).split("+") if part) if combo else ()


def _steps_text(count: int) -> str:
    return f"{count} step" if count == 1 else f"{count} steps"


class _Hud:
    def __init__(
        self,
        profiles: list[Profile],
        execute: bool,
        actions: list[Action] | None = None,
        parent: tk.Misc | None = None,
    ) -> None:
        from launcher import settings

        self.conf = settings.load()
        self.kit = Kit()
        self.pal = self.kit.pal
        self.font = self.kit.font
        self.mono = self.kit.mono
        family = self.font
        self.f_search = (theme.display_family(), -PX_SEARCH)
        self.f_head = theme.semibold_font(18)
        self.f_title = theme.semibold_font(PX_TITLE)
        self.f_label = theme.semibold_font(PX_TINY)
        self.f_button = theme.semibold_font(PX_SMALL)
        self.f_text = (family, -PX_TEXT)
        self.f_small = (family, -PX_SMALL)
        self.f_key = (family, -PX_TINY)
        # Tinted surfaces, worked out once: Tk has no alpha to blend them with.
        self.soft = theme.mix(self.pal.highlight, self.pal.bg, 0.16)
        self.edge = theme.mix(self.pal.highlight, self.pal.bg, 0.35)

        self.profiles = profiles
        self.actions = list(actions if actions is not None else default_actions(self))
        self.execute = execute
        self.filtered: list[Row] = []
        self.index = 0
        self.rows: list[tk.Widget] = []
        self.chosen: Profile | None = None
        self.exit_code = 0
        self.failed_count = 0
        self.running = False
        self.preview_open = False
        self.menu_open = False
        self.done_count = 0
        self.total_steps = 0
        self.finished = False
        self.result_rows: list[tk.Canvas] = []
        self.spin = 90
        state = load_state()
        self.last_profile: str | None = state.get("last_profile")
        self.run_counts: dict[str, int] = state.get("run_counts", {})
        self.active: set[str] = _active_names()
        # Cross-thread close request (e.g. the global hotkey toggling the HUD
        # from the pynput listener thread). Tk itself is not thread-safe, so
        # the flag is polled from inside the Tk loop instead.
        self._close_event = threading.Event()
        self.results_q: queue.Queue[StepResult | None] = queue.Queue()

        self.parent = parent
        self.root = ui.new_window(parent)
        self.root.withdraw()
        self.kit.chrome(self.root, "Profile Auto Launcher")
        # The border is the window's only frame: overrideredirect removes the
        # title bar, so the ground colour has to draw the outline itself.
        self.root.configure(bg=self.pal.border)
        try:
            self.root.attributes("-topmost", True)
        except tk.TclError:
            pass
        self.root.overrideredirect(True)

        self.base_width = max(480, self.conf.hud_width)
        self.max_height = max(320, self.conf.hud_height)
        self.height = self.max_height
        self.width = self.base_width
        self._resize(self.base_width)

        self.outer = tk.Frame(self.root, bg=self.pal.bg)
        self.outer.pack(fill="both", expand=True, padx=1, pady=1)

        self._build_picker()
        self._warm_app_index()
        self.root.after(100, self._watch_close)
        self.root.deiconify()
        ui.round_window_corners(self.root)

    # ── window ───────────────────────────────────────────────────────────
    def _resize(self, width: int, height: int | None = None) -> None:
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        self.width = min(width, screen_w - 40)
        self.height = min(height or self.height, screen_h - 80)
        self.root.geometry(
            f"{self.width}x{self.height}"
            f"+{(screen_w - self.width) // 2}+{(screen_h - self.height) // 3}"
        )

    def _fit_to_content(self, groups: int) -> None:
        """Grow and shrink with the result list, the way a palette should."""
        if self.running or self.preview_open:
            return
        needed = CHROME_HEIGHT + len(self.filtered) * ROW_HEIGHT + groups * GROUP_HEIGHT
        self._resize(self.width, min(self.max_height, max(220, needed)))

    def request_close(self) -> None:
        """Thread-safe close request; honoured within ~100 ms."""
        self._close_event.set()

    def _watch_close(self) -> None:
        if self._close_event.is_set():
            try:
                self.root.destroy()
            except tk.TclError:
                pass
            return
        if self.root.winfo_exists():
            self.root.after(100, self._watch_close)

    def _warm_app_index(self) -> None:
        """Build the application index off the UI thread, so the first
        keystroke searches a warm cache instead of scanning `PATH`."""

        def warm() -> None:
            from launcher import apps

            try:
                apps.index()
            except Exception:  # an unusable index must not break the picker
                pass

        threading.Thread(target=warm, daemon=True, name="pal-app-index").start()

    # ── small drawn pieces ───────────────────────────────────────────────
    def _fit(self, text: str, font: tuple, room: float) -> str:
        """`text`, cut with an ellipsis so it fits `room` pixels."""
        measure = self.kit.measure
        if room <= 0:
            return ""
        if measure(font, text) <= room:
            return text
        low, high = 0, len(text)
        while low < high:
            middle = (low + high + 1) // 2
            if measure(font, text[:middle].rstrip() + "…") <= room:
                low = middle
            else:
                high = middle - 1
        return text[:low].rstrip() + "…"

    def _key_caps(self, parent: tk.Misc, keys: tuple[str, ...], bg: str) -> tk.Canvas:
        """A canvas holding nothing but key caps, sized to fit them."""
        width = sum(max(20, self.kit.measure(self.f_key, key) + 10) for key in keys)
        width += 4 * (len(keys) - 1)
        caps = tk.Canvas(parent, width=width, height=20, bg=bg, highlightthickness=0, borderwidth=0)
        ui.draw_keys(caps, keys, width, 10, self.pal, self.f_key, self.kit.measure)
        return caps

    def _tile(self, canvas: tk.Canvas, x: float, y: float, size: int, icon: str, lit: bool) -> None:
        """The rounded square an icon sits in; tinted when it is the one in use."""
        pal = self.pal
        fill, edge, ink = (
            (self.soft, self.edge, pal.highlight)
            if lit
            else (pal.panel_hover, pal.field_border, pal.muted)
        )
        ui.rounded_rect(
            canvas, x, y, x + size, y + size, 6 if size < 30 else 7, fill=fill, outline=edge
        )
        glyph = 14 if size < 30 else 15
        offset = (size - glyph) / 2
        icons.paint(canvas, icon, x + offset, y + offset, glyph, ink)

    # ── picker view ──────────────────────────────────────────────────────
    def _build_picker(self) -> None:
        pal = self.pal
        header = tk.Frame(self.outer, bg=pal.bg, padx=18, pady=16)
        header.pack(fill="x")
        icons.draw(header, "search", 18, pal.faint, pal.bg).pack(side="left", padx=(0, 12))
        self._key_caps(header, ("Esc",), pal.bg).pack(side="right", padx=(12, 0))

        self.query = tk.StringVar()
        self.entry = tk.Entry(
            header,
            textvariable=self.query,
            bg=pal.bg,
            fg=pal.fg,
            insertbackground=pal.highlight,
            insertwidth=2,
            relief="flat",
            borderwidth=0,
            font=self.f_search,
            highlightthickness=0,
        )
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.focus_set()

        self.placeholder = tk.Label(
            header, text="Search…", bg=pal.bg, fg=pal.faint, font=self.f_search, padx=0, pady=0
        )
        self.placeholder.place(in_=self.entry, x=1, rely=0.5, anchor="w")
        self.placeholder.bind("<Button-1>", lambda _e: self.entry.focus_set())

        tk.Frame(self.outer, bg=pal.border, height=1).pack(fill="x")

        # The footer is packed before the list so a long list never pushes it
        # off the bottom of the window.
        self._build_footer()

        self.body = tk.Frame(self.outer, bg=pal.bg, padx=8, pady=6)
        self.body.pack(fill="both", expand=True)
        self.list_frame = tk.Frame(self.body, bg=pal.bg)
        self.list_frame.pack(side="left", fill="both", expand=True)
        self.preview = tk.Canvas(self.body, bg=pal.bg, highlightthickness=0, borderwidth=0)
        self.preview.bind("<Configure>", lambda _e: self._render_preview())

        self.query.trace_add("write", lambda *_: self._redraw())
        for sequence, handler in (
            ("<Return>", self._commit),
            ("<Escape>", self._cancel),
            ("<Control-e>", self._edit_selected),
            ("<Control-k>", self._show_actions),
            ("<Control-comma>", self._open_settings),
        ):
            self.root.bind(sequence, handler)
        self.root.bind("<Up>", lambda _e: self._move(-1))
        self.root.bind("<Down>", lambda _e: self._move(1))
        self.root.bind("<Right>", lambda _e: self._set_preview(True))
        self.root.bind("<Left>", lambda _e: self._set_preview(False))
        self.root.bind("<Tab>", lambda _e: self._set_preview(not self.preview_open))
        self.root.bind("<FocusOut>", self._maybe_close_on_blur)
        self._redraw()

    def _build_footer(self) -> None:
        pal = self.pal
        self.footer = tk.Frame(self.outer, bg=pal.panel, height=44, padx=14)
        self.footer.pack(side="bottom", fill="x")
        self.footer.pack_propagate(False)
        tk.Frame(self.outer, bg=pal.border, height=1).pack(side="bottom", fill="x")

        self.footer_info = tk.Label(
            self.footer, text="", bg=pal.panel, fg=pal.faint, font=self.f_small
        )
        self.footer_info.pack(side="left")
        self.footer_note = tk.Label(
            self.footer, text="", bg=pal.panel, fg=pal.danger, font=self.f_small
        )

        self.run_button = tk.Canvas(
            self.footer,
            height=28,
            width=80,
            bg=pal.panel,
            highlightthickness=0,
            borderwidth=0,
            cursor="hand2",
        )
        self.run_button.pack(side="right", padx=(14, 0))
        self.run_button.bind("<Button-1>", self._commit)
        self.run_button.bind("<Enter>", lambda _e: self._draw_run_button(hover=True))
        self.run_button.bind("<Leave>", lambda _e: self._draw_run_button(hover=False))
        self.run_label = "Run"

        self.actions_box = tk.Frame(self.footer, bg=pal.panel, cursor="hand2")
        self.actions_box.pack(side="right")
        tk.Label(
            self.actions_box, text="Actions", bg=pal.panel, fg=pal.muted, font=self.f_small
        ).pack(side="left", padx=(0, 6))
        self._key_caps(self.actions_box, ("Ctrl", "K"), pal.panel).pack(side="left")
        for widget in (self.actions_box, *self.actions_box.winfo_children()):
            widget.bind("<Button-1>", self._show_actions)

        self.preview_hint = tk.Frame(self.footer, bg=pal.panel)
        tk.Label(
            self.preview_hint, text="Close preview", bg=pal.panel, fg=pal.muted, font=self.f_small
        ).pack(side="left", padx=(0, 6))
        self._key_caps(self.preview_hint, ("←",), pal.panel).pack(side="left")
        self._draw_run_button()

    def _draw_run_button(self, hover: bool = False) -> None:
        pal, canvas = self.pal, self.run_button
        canvas.delete("all")
        text_width = self.kit.measure(self.f_button, self.run_label)
        cap = max(20, self.kit.measure(self.f_key, "⏎") + 10)
        width = 10 + text_width + 8 + cap + 4
        canvas.configure(width=width)
        fill = pal.border_strong if hover else pal.panel_selected
        ui.rounded_rect(canvas, 0, 0, width, 28, 6, fill=fill)
        canvas.create_text(10, 14, text=self.run_label, anchor="w", fill=pal.fg, font=self.f_button)
        ui.draw_keys(canvas, ("⏎",), width - 4, 14, pal, self.f_key, self.kit.measure)

    def _update_footer(self) -> None:
        entry = self.selected
        if entry is None:
            info, label = "", "Run"
        elif entry.kind == "profile":
            info, label = entry.tail, "Run"
        elif entry.kind == "app":
            info, label = "Application", "Open"
        else:
            info, label = "", "Open"
        self.footer_info.configure(text=info)
        if label != self.run_label:
            self.run_label = label
            self._draw_run_button()

    def _maybe_close_on_blur(self, _event: tk.Event) -> None:
        # close when the whole app loses focus (Spotlight-like behaviour),
        # but never mid-run (the user wants to watch the progress view) and
        # never while the actions menu has the focus
        if self.running or self.menu_open:
            return
        self.root.after(120, self._close_if_unfocused)

    def _close_if_unfocused(self) -> None:
        if self.running or self.menu_open:
            return
        if self.root.winfo_exists() and self.root.focus_get() is None:
            self._cancel()

    # ── result set ───────────────────────────────────────────────────────
    def _profile_rows(self, query: str) -> list[Row]:
        scored = []
        for profile in self.profiles:
            rank = _match(query, profile)
            if rank is not None:
                scored.append((rank, profile))
        scored.sort(
            key=lambda pair: (
                -pair[0],
                pair[1].name != self.last_profile,  # last-run profile floats up
                -self.run_counts.get(pair[1].name, 0),
                pair[1].name.lower(),
            )
        )
        rows = []
        for _rank, profile in scored:
            when = next((trigger.at for trigger in profile.triggers if trigger.at), "")
            rows.append(
                Row(
                    kind="profile",
                    name=profile.name,
                    description=profile.description,
                    tail=_steps_text(len(profile.steps)),
                    payload=profile,
                    icon=icons.for_profile(profile.name, profile.tags, profile.icon),
                    keys=_keys(profile.hotkey),
                    when=when,
                    running=profile.name in self.active,
                )
            )
        return rows

    def _app_rows(self, query: str, taken: set[str]) -> list[Row]:
        """Installed applications matching the query: the single-app path.

        Only from two characters: one letter matches most of `PATH`, and the
        profiles are what the launcher is for.
        """
        if len(query) < 2:
            return []
        from launcher import apps

        try:
            found = apps.search(query, limit=MAX_APP_RESULTS)
        except Exception:
            return []
        return [
            Row(
                kind="app",
                name=app.name,
                description=apps.describe(app),
                tail="",
                payload=app,
                icon="window",
            )
            for app in found
            if app.name.lower() not in taken
        ]

    def _action_row(self, action: Action) -> Row:
        return Row(
            "action",
            action.name,
            action.description,
            action.hint,
            action,
            icon=action.icon or "sliders",
            keys=tuple(action.keys),
        )

    def _row_budget(self) -> int:
        """How many rows the tallest allowed window can show."""
        room = self.max_height - CHROME_HEIGHT - 3 * GROUP_HEIGHT
        return max(3, room // ROW_HEIGHT)

    def _redraw(self) -> None:
        query = self.query.get().lower().strip()
        if self.query.get():
            self.placeholder.place_forget()
        else:
            self.placeholder.place(in_=self.entry, x=1, rely=0.5, anchor="w")

        profile_rows = self._profile_rows(query)
        # Actions sit below the profiles unless the query names one directly,
        # so typing a profile name never puts "Settings" under the cursor.
        scored_actions = [(action, _match(query, action)) for action in self.actions]
        exact = [a for a, rank in scored_actions if rank is not None and rank >= fuzzy.WORD_START]
        rest = [a for a, rank in scored_actions if rank is not None and a not in exact]
        exact_rows = [self._action_row(a) for a in exact]
        weak_rows = [self._action_row(a) for a in rest]
        taken = {row.name.lower() for row in profile_rows}
        # Order of intent: an action the query named, the profiles, a single
        # app, and only then an action the query merely brushed against.
        self.filtered = [
            *exact_rows,
            *profile_rows,
            *self._app_rows(query, taken),
            *weak_rows,
        ][: self._row_budget()]
        self.index = min(self.index, max(len(self.filtered) - 1, 0))

        for widget in self.rows:
            widget.destroy()
        self.rows.clear()

        if not self.filtered:
            empty = tk.Frame(self.list_frame, bg=self.pal.bg)
            tk.Label(
                empty,
                text=f"Nothing matches “{query}”",
                bg=self.pal.bg,
                fg=self.pal.muted,
                font=self.f_text,
            ).pack(pady=(28, 4))
            tk.Label(
                empty,
                text="Try part of a profile name, or an installed app",
                bg=self.pal.bg,
                fg=self.pal.faint,
                font=self.f_small,
            ).pack()
            empty.pack(fill="x")
            self.rows.append(empty)
            self._fit_to_content(groups=0)
            self._update_footer()
            return

        previous_kind = ""
        kinds = {row.kind for row in self.filtered}
        for position, row in enumerate(self.filtered):
            if len(kinds) > 1 and row.kind != previous_kind:
                header = tk.Label(
                    self.list_frame,
                    text={"profile": "Profiles", "app": "Applications", "action": "Launcher"}[
                        row.kind
                    ],
                    bg=self.pal.bg,
                    fg=self.pal.faint,
                    font=self.f_label,
                    anchor="w",
                    padx=10,
                )
                header.pack(fill="x", pady=(10 if not previous_kind else 8, 6))
                self.rows.append(header)
                previous_kind = row.kind
            self.rows.append(self._make_row(position, row))
        self._fit_to_content(groups=len(kinds) if len(kinds) > 1 else 0)
        self._highlight()

    def _make_row(self, position: int, entry: Row) -> tk.Canvas:
        row = tk.Canvas(
            self.list_frame,
            height=40,
            bg=self.pal.bg,
            highlightthickness=0,
            borderwidth=0,
            cursor="hand2",
        )
        row.pack(fill="x", pady=(0, 2))
        row.entry = entry  # type: ignore[attr-defined]
        row.position = position  # type: ignore[attr-defined]
        row.bind("<Configure>", lambda _e, r=row: self._paint_row(r))
        row.bind("<Motion>", lambda _e, i=position: self._hover(i))
        row.bind("<Button-1>", self._commit)
        return row

    def _paint_row(self, row: tk.Canvas) -> None:
        pal, measure = self.pal, self.kit.measure
        entry: Row = row.entry  # type: ignore[attr-defined]
        selected = row.position == self.index  # type: ignore[attr-defined]
        row.delete("all")
        width = row.winfo_width()
        if width <= 1:
            return
        if selected:
            ui.rounded_rect(row, 0, 0, width, 40, 8, fill=pal.panel_selected)
        self._tile(row, 10, 7, 26, entry.icon, lit=selected)

        right = width - 10
        if entry.keys:
            right = ui.draw_keys(row, entry.keys, right, 20, pal, self.f_key, measure) - 10
        if entry.when:
            row.create_text(
                right, 20, text=entry.when, anchor="e", fill=pal.faint, font=self.f_small
            )
            right -= measure(self.f_small, entry.when) + 5
            icons.paint(row, "clock", right - 12, 14, 12, pal.faint)
            right -= 12 + 10
        if entry.kind == "app":
            row.create_text(right, 20, text="App", anchor="e", fill=pal.faint, font=self.f_small)
            right -= measure(self.f_small, "App") + 10

        left = 48
        title = self._fit(entry.name, self.f_title, right - left - (14 if entry.running else 0))
        row.create_text(left, 20, text=title, anchor="w", fill=pal.fg, font=self.f_title)
        if entry.running:
            dot = left + measure(self.f_title, title) + 8
            row.create_oval(dot, 17, dot + 6, 23, fill=pal.highlight, outline=pal.highlight)

    def _hover(self, index: int) -> None:
        if self.index != index:
            self.index = index
            self._highlight()

    def _highlight(self) -> None:
        for widget in self.rows:
            if hasattr(widget, "entry"):
                self._paint_row(widget)  # type: ignore[arg-type]
        self._update_footer()
        if self.preview_open:
            self._render_preview()

    def _move(self, delta: int) -> None:
        if not self.filtered:
            return
        self.index = (self.index + delta) % len(self.filtered)
        self._highlight()

    @property
    def selected(self) -> Row | None:
        if not self.filtered:
            return None
        return self.filtered[min(self.index, len(self.filtered) - 1)]

    # ── step preview ─────────────────────────────────────────────────────
    def _set_preview(self, visible: bool) -> str:
        if self.running or visible == self.preview_open:
            return "break"
        self.preview_open = visible
        if visible:
            self._resize(int(self.base_width * 1.55), self.max_height)
            # A fixed width: the step names are cut to fit it, rather than the
            # longest one deciding how wide the panel (and the window) gets.
            self.preview.configure(width=int(self.base_width * 0.55) - 8)
            self.preview.pack(side="right", fill="y", padx=(8, 0))
            # Packed last on the right, so it lands left of Actions and Run.
            self.preview_hint.pack(side="right", padx=(0, 14))
            self._render_preview()
        else:
            self.preview.pack_forget()
            self.preview_hint.pack_forget()
            self._resize(self.base_width)
            self._redraw()
        return "break"  # keep Tab from moving focus out of the entry

    def _render_preview(self) -> None:
        pal, canvas = self.pal, self.preview
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width <= 1 or height <= 1:
            return
        ui.rounded_rect(canvas, 0, 0, width - 1, height - 1, 10, fill=pal.panel, outline=pal.border)
        entry = self.selected
        if entry is None:
            return
        canvas.create_text(
            14,
            22,
            text=self._fit(entry.name, self.f_title, width - 110),
            anchor="w",
            fill=pal.fg,
            font=self.f_title,
        )
        if entry.kind != "profile":
            canvas.create_text(
                14,
                44,
                text=entry.description,
                anchor="nw",
                fill=pal.muted,
                font=self.f_small,
                width=width - 28,
            )
            return

        profile: Profile = entry.payload
        canvas.create_text(
            width - 14, 22, text=entry.tail, anchor="e", fill=pal.faint, font=self.f_small
        )
        y, line = 46, 22
        room = (height - y - 12) // line
        steps = profile.steps
        shown = steps if len(steps) <= room else steps[: max(0, room - 1)]
        for number, step in enumerate(shown, start=1):
            middle = y + line / 2
            ink = pal.fg if step.enabled else pal.faint
            canvas.create_text(
                30, middle, text=str(number), anchor="e", fill=pal.faint, font=self.f_key
            )
            icons.paint(
                canvas, icons.STEP_ICONS.get(step.type, "layers"), 38, middle - 6.5, 13, pal.faint
            )
            name = step.label + ("" if step.enabled else "  off")
            canvas.create_text(
                60,
                middle,
                text=self._fit(name, self.f_text, width - 74),
                anchor="w",
                fill=ink,
                font=self.f_text,
            )
            y += line
        if len(shown) < len(steps):
            more = f"and {len(steps) - len(shown)} more"
            canvas.create_text(
                60, y + line / 2, text=more, anchor="w", fill=pal.faint, font=self.f_small
            )

    # ── secondary actions ────────────────────────────────────────────────
    def _selected_profile(self) -> Profile | None:
        entry = self.selected
        return entry.payload if entry is not None and entry.kind == "profile" else None

    def _show_actions(self, _event=None) -> str:
        """Ctrl+K: what can be done with the selected row, as a menu."""
        if self.running:
            return "break"
        pal = self.pal
        entry = self.selected
        is_profile = entry is not None and entry.kind == "profile"

        def state(enabled: bool) -> str:
            return "normal" if enabled else "disabled"

        def then(action: Callable[[], object]) -> Callable[[], None]:
            def run() -> None:
                self.menu_open = False
                action()

            return run

        menu = tk.Menu(
            self.root,
            tearoff=0,
            bg=pal.elevated,
            fg=pal.fg,
            activebackground=pal.panel_selected,
            activeforeground=pal.fg,
            disabledforeground=pal.faint,
            font=self.f_small,
            relief="flat",
            borderwidth=1,
            activeborderwidth=0,
        )
        menu.add_command(
            label="Run" if is_profile else "Open",
            accelerator="Enter",
            command=then(self._commit),
            state=state(entry is not None),
        )
        menu.add_command(
            label="Preview steps",
            accelerator="→",
            command=then(lambda: self._set_preview(True)),
            state=state(is_profile and not self.preview_open),
        )
        menu.add_command(
            label="Edit profile",
            accelerator="Ctrl+E",
            command=then(self._edit_selected),
            state=state(is_profile),
        )
        menu.add_command(
            label="Stop profile", command=then(self._stop_selected), state=state(is_profile)
        )
        menu.add_separator()
        menu.add_command(
            label="Open manager", accelerator="Ctrl+,", command=then(self._open_settings)
        )
        menu.bind("<Unmap>", lambda _e: setattr(self, "menu_open", False))

        self.menu_open = True
        try:
            x = self.actions_box.winfo_rootx()
            y = self.actions_box.winfo_rooty() - menu.winfo_reqheight() - 6
            menu.tk_popup(x, y)
        except tk.TclError:
            self.menu_open = False
        finally:
            try:
                menu.grab_release()
            except tk.TclError:
                pass
        return "break"

    def _edit_selected(self, _event=None) -> str:
        profile = self._selected_profile()
        if self.running or profile is None:
            return "break"
        from launcher.editor import edit_profile

        self._hand_over(lambda: edit_profile(profile, parent=self.root))
        return "break"

    def _hand_over(self, open_window: Callable[[], None]) -> None:
        """Give way to another window without closing first.

        Destroying the launcher and then opening the next window would ask Tk
        for a second root, which it tolerates badly and macOS not at all. The
        launcher hides instead, and closes once the other window is done.
        """
        self.chosen = None
        try:
            self.root.withdraw()
            open_window()
        finally:
            try:
                self.root.destroy()
            except tk.TclError:
                pass

    def _stop_selected(self, _event=None) -> str:
        profile = self._selected_profile()
        if self.running or profile is None:
            return "break"
        self.running = True
        self._build_progress(profile, verb="Stopping")

        def worker() -> None:
            try:
                _results, stopped, stubborn = stop_profile(profile, self.results_q.put)
                self.results_q.put(
                    _synthetic(profile, f"{stopped} process(es) closed, {stubborn} left")
                )
            finally:
                self.results_q.put(None)

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(60, self._poll_results)
        return "break"

    def _open_settings(self, _event=None) -> str:
        """Ctrl+, does what the Settings row does, without searching."""
        if self.running:
            return "break"
        action = next((a for a in self.actions if a.name == "Settings"), None)
        if action is None:
            return "break"
        self._hand_over(action.run)
        return "break"

    def _cancel(self, _event=None) -> None:
        self.chosen = None
        self.root.destroy()

    # ── execution view ───────────────────────────────────────────────────
    def _commit(self, _event=None) -> None:
        entry = self.selected
        if self.running or entry is None:
            return
        if entry.kind == "action":
            self._hand_over(entry.payload.run)
            return
        if entry.kind == "app":
            self._launch_app(entry.payload)
            return
        self.chosen = entry.payload
        if not self.execute:
            self.root.destroy()
            return
        self.running = True
        self._build_progress(self.chosen)
        threading.Thread(target=self._worker, args=(self.chosen,), daemon=True).start()
        self.root.after(60, self._poll_results)

    def _launch_app(self, app: App) -> None:
        """Start one application and close: no progress view worth showing."""
        from launcher import apps

        if not self.execute:
            self.root.destroy()
            return
        try:
            detail = apps.launch(app)
            print(detail)
        except (LookupError, OSError) as exc:
            for child in self.footer.winfo_children():
                child.pack_forget()
            self.footer_note.configure(text=f"Could not launch {app.name}: {exc}")
            self.footer_note.pack(side="left")
            self.exit_code = 1
            return
        self.root.destroy()

    def _build_progress(self, profile: Profile, verb: str = "Running") -> None:
        pal = self.pal
        if self.preview_open:
            self.preview.pack_forget()
            self.preview_open = False
        self._resize(self.base_width, self.max_height)
        for child in self.outer.winfo_children():
            child.destroy()
        self.rows.clear()
        self.result_rows = []
        self.done_count = 0
        # A stop reports one line per process, not per step, so only a run
        # has a known total to measure progress against.
        self.total_steps = len(profile.steps) if verb == "Running" else 0

        header = tk.Frame(self.outer, bg=pal.bg, padx=18)
        header.pack(fill="x", pady=(16, 14))
        tile = tk.Canvas(
            header, width=30, height=30, bg=pal.bg, highlightthickness=0, borderwidth=0
        )
        self._tile(
            tile, 0, 0, 30, icons.for_profile(profile.name, profile.tags, profile.icon), lit=True
        )
        tile.pack(side="left", padx=(0, 12))
        tk.Label(
            header, text=f"{verb} {profile.name}", bg=pal.bg, fg=pal.fg, font=self.f_head
        ).pack(side="left")
        self.counter = tk.Label(header, text="", bg=pal.bg, fg=pal.faint, font=self.f_small)
        self.counter.pack(side="right")

        self.track = tk.Canvas(self.outer, height=4, bg=pal.bg, highlightthickness=0, borderwidth=0)
        self.track.pack(fill="x", padx=18, pady=(0, 10))
        self.track.bind("<Configure>", lambda _e: self._draw_progress())

        footer = tk.Frame(self.outer, bg=pal.panel, height=44, padx=14)
        footer.pack(side="bottom", fill="x")
        footer.pack_propagate(False)
        tk.Frame(self.outer, bg=pal.border, height=1).pack(side="bottom", fill="x")
        self.status = tk.Label(
            footer, text="Starting…", bg=pal.panel, fg=pal.faint, font=self.f_small
        )
        self.status.pack(side="left")
        self._key_caps(footer, ("Esc",), pal.panel).pack(side="right")
        tk.Label(footer, text="Hide", bg=pal.panel, fg=pal.muted, font=self.f_small).pack(
            side="right", padx=(0, 6)
        )

        self.progress_frame = tk.Frame(self.outer, bg=pal.bg, padx=8)
        self.progress_frame.pack(fill="both", expand=True)
        if self.total_steps:
            for step in profile.steps:
                self._new_result_row(step)
            self._mark_next_running()
            self.root.after(70, self._spin_tick)

        self.root.bind("<Escape>", lambda _e: self.root.destroy())
        self.root.bind("<Return>", lambda _e: None)
        self._draw_progress()

    def _new_result_row(self, step: Step | None, label: str = "") -> tk.Canvas:
        row = tk.Canvas(
            self.progress_frame,
            height=RESULT_HEIGHT,
            bg=self.pal.bg,
            highlightthickness=0,
            borderwidth=0,
        )
        row.pack(fill="x")
        row.step = step  # type: ignore[attr-defined]
        row.label = label or (step.label if step is not None else "")  # type: ignore[attr-defined]
        row.state = "pending"  # type: ignore[attr-defined]  # pending | running | done | failed | skipped
        row.detail = ""  # type: ignore[attr-defined]
        row.critical = False  # type: ignore[attr-defined]
        row.bind("<Configure>", lambda _e, r=row: self._paint_result(r))
        self.result_rows.append(row)
        return row

    def _paint_result(self, row: tk.Canvas) -> None:
        pal = self.pal
        row.delete("all")
        width = row.winfo_width()
        if width <= 1:
            return
        state = row.state  # type: ignore[attr-defined]
        if state == "running":
            ui.rounded_rect(row, 0, 0, width, RESULT_HEIGHT, 6, fill=pal.panel_hover)
        x, y, size = 10, (RESULT_HEIGHT - 14) / 2, 14
        if state == "pending":
            row.create_oval(x + 4, y + 4, x + 10, y + 10, outline=pal.border_strong, width=1.6)
        elif state == "running":
            row.create_oval(x + 1, y + 1, x + 13, y + 13, outline=pal.border_strong, width=1.6)
            row.create_arc(
                x + 1, y + 1, x + 13, y + 13, start=self.spin, extent=100, style="arc",
                outline=pal.highlight, width=1.6,
            )  # fmt: skip
        elif state == "done":
            icons.paint(row, "check", x, y, size, pal.muted)
        elif state == "failed":
            colour = pal.danger if row.critical else pal.muted  # type: ignore[attr-defined]
            icons.paint(row, "close", x, y, size, colour)
        else:
            icons.paint(row, "minus", x, y, size, pal.faint)

        detail = row.detail  # type: ignore[attr-defined]
        right = width - 10
        if detail:
            failed_hard = state == "failed" and row.critical  # type: ignore[attr-defined]
            row.create_text(
                right, RESULT_HEIGHT / 2, text=detail, anchor="e",
                fill=pal.danger if failed_hard else pal.faint, font=self.f_small,
            )  # fmt: skip
            right -= self.kit.measure(self.f_small, detail) + 12
        ink = pal.faint if state in ("pending", "skipped") else pal.fg
        label = self._fit(row.label, self.f_text, right - 36)  # type: ignore[attr-defined]
        row.create_text(36, RESULT_HEIGHT / 2, text=label, anchor="w", fill=ink, font=self.f_text)

    def _spin_tick(self) -> None:
        """Turn the spinner on the step that is running."""
        if not self.root.winfo_exists() or self.finished:
            return
        self.spin = (self.spin - 30) % 360
        for row in self.result_rows:
            if row.state == "running":  # type: ignore[attr-defined]
                self._paint_result(row)
        self.root.after(70, self._spin_tick)

    def _row_for(self, step: Step) -> tk.Canvas | None:
        """The waiting row a result belongs to: the same step, or failing that
        the first waiting row with the same name (steps can be copied while
        they are interpolated)."""
        waiting = [r for r in self.result_rows if r.state in ("pending", "running")]  # type: ignore[attr-defined]
        for row in waiting:
            if row.step is step:  # type: ignore[attr-defined]
                return row
        for row in waiting:
            if row.label == step.label:  # type: ignore[attr-defined]
                return row
        return None

    def _mark_next_running(self) -> None:
        if not self.total_steps or self.finished:
            return
        if any(row.state == "running" for row in self.result_rows):  # type: ignore[attr-defined]
            return
        for row in self.result_rows:
            if row.state == "pending":  # type: ignore[attr-defined]
                row.state = "running"  # type: ignore[attr-defined]
                self._paint_result(row)
                self._keep_visible(row)
                return

    def _keep_visible(self, row: tk.Canvas) -> None:
        """Scroll the run view by hiding finished rows from the top, so the
        step that is happening now is always on screen."""
        height = self.progress_frame.winfo_height()
        if height <= 1:
            return
        capacity = max(1, height // RESULT_HEIGHT)
        position = self.result_rows.index(row)
        first = max(0, position - capacity + 2)
        for other in self.result_rows[:first]:
            if other.winfo_manager():
                other.pack_forget()

    def _draw_progress(self) -> None:
        pal, track = self.pal, self.track
        track.delete("all")
        width = track.winfo_width()
        if self.total_steps:
            share = min(1.0, self.done_count / self.total_steps)
            self.counter.configure(
                text=f"{min(self.done_count, self.total_steps)} / {self.total_steps}"
            )
        else:
            share = 0.0
        if self.finished:
            share = 1.0
        if width <= 4:
            return
        track.create_line(2, 2, width - 2, 2, fill=pal.border, width=4, capstyle="round")
        if share > 0:
            track.create_line(
                2, 2, 2 + (width - 4) * share, 2, fill=pal.highlight, width=4, capstyle="round"
            )

    def _worker(self, profile: Profile) -> None:
        try:
            run_profile(profile, on_result=self.results_q.put)
        finally:
            self.results_q.put(None)  # sentinel: done

    def _poll_results(self) -> None:
        if not self.root.winfo_exists():
            return
        done = False
        while True:
            try:
                result = self.results_q.get_nowait()
            except queue.Empty:
                break
            if result is None:
                done = True
                break
            self._add_result_row(result)
            print(format_result(result))
        if done:
            self._finish()
        else:
            self.root.after(60, self._poll_results)

    @staticmethod
    def _short_detail(result: StepResult) -> str:
        """Two or three words for the end of a result line, never a sentence."""
        if result.skipped:
            return "skipped"
        if result.ok:
            return f"{result.duration:.1f}s"
        text = result.detail.lower()
        return "timeout" if "timed out" in text or "timeout" in text else "failed"

    def _add_result_row(self, result: StepResult) -> None:
        if result.counts_as_failure:
            self.failed_count += 1
        self.done_count += 1
        self._draw_progress()

        row = self._row_for(result.step) if self.total_steps else None
        if row is None:
            row = self._new_result_row(result.step)
        if result.skipped:
            row.state = "skipped"  # type: ignore[attr-defined]
        elif result.ok:
            row.state = "done"  # type: ignore[attr-defined]
        else:
            row.state = "failed"  # type: ignore[attr-defined]
            row.critical = not result.step.optional  # type: ignore[attr-defined]
        # A stop reports how many processes it closed; that says more than a time.
        row.detail = (  # type: ignore[attr-defined]
            result.detail[:60] if not self.total_steps else self._short_detail(result)
        )
        self._paint_result(row)
        self._keep_visible(row)
        self._mark_next_running()
        if self.failed_count:
            failed = self.failed_count
            self.status.configure(text=f"{failed} failed", fg=self.pal.danger)
        else:
            self.status.configure(text="")

    def _finish(self) -> None:
        self.finished = True
        for row in self.result_rows:
            if row.state == "running":  # type: ignore[attr-defined]
                row.state = "pending"  # type: ignore[attr-defined]
                self._paint_result(row)
        self._draw_progress()
        if self.failed_count == 0:
            self.status.configure(text="All steps finished. Closing…", fg=self.pal.fg)
            self.exit_code = 0
            self.root.after(1400, self.root.destroy)
        else:
            failed = self.failed_count
            self.status.configure(
                text=f"{failed} step{'s' if failed != 1 else ''} failed. Press Esc to close.",
                fg=self.pal.danger,
            )
            self.exit_code = 1

    def run(self) -> None:
        ui.show_window(self.root, self.parent)


def _synthetic(profile: Profile, detail: str) -> StepResult:
    """A result row that reports on the run itself rather than on a step."""
    return StepResult(Step(type="kill", name=f"stop {profile.name}"), True, detail)


_active_lock = threading.Lock()
_active_hud: _Hud | None = None


def pick_and_run(profiles: list[Profile], parent: tk.Misc | None = None) -> int:
    """Open the HUD; on Enter, execute the profile with live step feedback.

    Opens even with no profiles at all: the Settings row is how a first-time
    user gets to the manager that creates one.

    Returns a process exit code (0 = success / cancelled, 1 = failed steps).
    """
    global _active_hud
    hud = _Hud(profiles, execute=True, parent=parent)
    with _active_lock:
        _active_hud = hud
    try:
        hud.run()
    finally:
        with _active_lock:
            _active_hud = None
    return hud.exit_code


def toggle_pick_and_run(profiles: list[Profile]) -> int:
    """Hotkey entry point: open the HUD, or close it if it's already open."""
    with _active_lock:
        hud = _active_hud
    if hud is not None:
        hud.request_close()
        return 0
    return pick_and_run(profiles)

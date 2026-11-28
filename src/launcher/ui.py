"""The widget kit every window is built from.

Tk's stock widgets look like 1995 and, worse, ignore colours inconsistently
across platforms: a `tk.Button` on macOS keeps its native grey whatever `bg`
says, and a `tk.Checkbutton` on X11 draws a bevelled box from another decade.
So buttons, checkboxes, menus, scrollbars and lists here are drawn from
frames, labels and small canvases with their own hover and press states. They
behave identically on all three platforms and let the palette in
`launcher.theme` actually decide what the app looks like.

The kit is deliberately short on decoration. There is one accent, one primary
button per view, and icons only where `launcher.icons` is asked for them:
navigation entries and the buttons whose verb has a well-known shape.

Every control shares one height — a line of small text plus
`METRICS.control_pad_y` above and below, plus a one-pixel outline — so a
field, a menu and a button placed side by side line up without adjustment.

Nothing in here knows about profiles, settings or steps — it is presentation
only, shared by the launcher window, the manager and the profile editor.
"""

from __future__ import annotations

import sys
import tkinter as tk
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from tkinter import font as tkfont

from launcher import branding, icons, theme
from launcher.theme import SIZE_BODY, SIZE_SMALL, SIZE_TINY, SIZE_TITLE

BUTTON_KINDS = ("primary", "ghost", "quiet", "danger")

WHEEL_EVENTS = ("<MouseWheel>", "<Button-4>", "<Button-5>")

# Pixels of text inset inside a field. Tk draws a flat border in the field's
# own colour, so a wide border is the only padding an Entry can have.
FIELD_INSET = 6


def new_window(parent: tk.Misc | None) -> tk.Misc:
    """A Toplevel when a window already exists, a root when none does.

    Tk allows one root per process and dislikes being asked for a second —
    on macOS a fresh root after an earlier one has been destroyed can take the
    whole interpreter down. Every window here therefore takes an optional
    parent, so a process that already has a window nests inside it.
    """
    return tk.Toplevel(parent) if parent is not None else tk.Tk()


def show_window(window: tk.Misc, parent: tk.Misc | None) -> None:
    """Block until the window closes: its own loop, or the parent's."""
    if parent is None:
        window.mainloop()
        return
    window.transient(parent)  # type: ignore[arg-type]
    window.grab_set()
    window.wait_window()


def rounded_rect(
    canvas: tk.Canvas, x1: float, y1: float, x2: float, y2: float, radius: float, **options
) -> int:
    """A rounded rectangle on a canvas — Tk has no border radius, so corners
    are a smoothed polygon whose control points sit at the rectangle's edges."""
    r = max(0.0, min(radius, (x2 - x1) / 2, (y2 - y1) / 2))
    points = (
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    )  # fmt: skip
    options.setdefault("outline", options.get("fill", ""))
    return canvas.create_polygon(points, smooth=True, splinesteps=12, **options)


def draw_keys(
    canvas: tk.Canvas,
    keys: Sequence[str],
    right: float,
    middle: float,
    pal: theme.Palette,
    font: tuple,
    measure: Callable[[tuple, str], int],
    tags: str | tuple[str, ...] = (),
) -> float:
    """Key names as small filled caps, laid right to left ending at `right`.

    Returns the left edge of the leftmost cap, so callers can keep placing
    things before it.
    """
    x = right
    for key in reversed(list(keys)):
        width = max(20, measure(font, key) + 10)
        rounded_rect(canvas, x - width, middle - 9, x, middle + 9, 4, fill=pal.keycap, tags=tags)
        canvas.create_text(
            x - width / 2, middle, text=key, fill=pal.muted, font=font, anchor="center", tags=tags
        )
        x -= width + 4
    return x + 4


def round_window_corners(window: tk.Misc, radius: int = 12) -> None:
    """Round a borderless window's corners on Windows.

    Windows 11 rounds framed windows by itself but ignores the corner
    preference on a borderless tool window like the launcher, so the window
    is clipped to a rounded region instead, again after every resize. Other
    platforms keep square corners, which is the only fallback Tk can offer.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
    except ImportError:
        return

    clipped: dict[str, tuple[int, int]] = {}

    def clip(_event: tk.Event | None = None) -> None:
        try:
            # `wm frame` names the outer window Windows manages; `winfo_id` is
            # only Tk's client area inside it.
            hwnd = int(window.wm_frame(), 16)
            width, height = window.winfo_width(), window.winfo_height()
            # Setting a region raises another <Configure>; only a new size
            # needs a new region, or the two would chase each other forever.
            if width <= 1 or height <= 1 or clipped.get("size") == (width, height):
                return
            clipped["size"] = (width, height)
            region = ctypes.windll.gdi32.CreateRoundRectRgn(
                0, 0, width + 1, height + 1, 2 * radius, 2 * radius
            )
            # The window owns the region from here; it must not be freed.
            ctypes.windll.user32.SetWindowRgn(hwnd, region, True)
        except (AttributeError, OSError, ValueError, tk.TclError):
            pass

    window.update_idletasks()
    clip()
    window.bind("<Configure>", lambda event: clip() if event.widget is window else None, add="+")


def ground_of(widget: tk.Misc, fallback: str = "") -> str:
    """The background a child of `widget` should blend into."""
    try:
        return str(widget.cget("bg"))
    except tk.TclError:
        return fallback


def wheel_steps(event: tk.Event) -> int:
    """Units to scroll for one wheel event, on X11, Windows and macOS alike."""
    button = getattr(event, "num", 0)
    if button == 4:
        return -1
    if button == 5:
        return 1
    delta = getattr(event, "delta", 0) or 0
    return -1 if delta > 0 else 1 if delta < 0 else 0


def split_hint(label: str) -> tuple[str, str]:
    """'Tags (comma separated)' → ('Tags', 'comma separated').

    Form labels used to carry their format in brackets. The bracket reads as
    clutter next to a field; the same words as a placeholder inside it read
    as help.
    """
    if label.endswith(")") and " (" in label:
        head, _, tail = label.rpartition(" (")
        return head, tail[:-1]
    return label, ""


def pretty_keys(combo: str) -> str:
    """'<ctrl>+<alt>+d' → 'Ctrl+Alt+D': a hotkey the way a keyboard labels it."""
    names = {"cmd": "Cmd", "ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "super": "Super"}
    keys = []
    for part in combo.split("+"):
        key = part.strip().strip("<>")
        if not key:
            continue
        keys.append(names.get(key.lower(), key.upper() if len(key) == 1 else key.capitalize()))
    return "+".join(keys)


def _descendants(widget: tk.Misc) -> Iterable[tk.Misc]:
    yield widget
    for child in widget.winfo_children():
        yield from _descendants(child)


class Kit:
    """Palette, fonts and widget factories for one window."""

    def __init__(self, palette: theme.Palette | None = None) -> None:
        self.pal = palette or theme.palette()
        self.font = theme.font_family()
        self.mono = theme.mono_family()
        self.m = theme.METRICS
        self._fonts: dict[tuple, tkfont.Font] = {}

    # ── fonts ────────────────────────────────────────────────────────────
    def f(self, size: int = SIZE_BODY, bold: bool = False) -> tuple:
        return (self.font, size, "bold") if bold else (self.font, size)

    def fm(self, size: int = SIZE_SMALL) -> tuple:
        return (self.mono, size)

    def px(self, pixels: int) -> tuple:
        """The UI family at an exact pixel size (Tk reads negative as pixels)."""
        return (self.font, -pixels)

    def semi(self, pixels: int) -> tuple:
        """Semibold at an exact pixel size, or bold where no semibold exists."""
        return theme.semibold_font(pixels)

    # ── drawn surfaces ───────────────────────────────────────────────────
    def round_box(
        self, parent: tk.Misc, fill: str, edge: str, radius: int = 10, ground: str | None = None
    ) -> tk.Canvas:
        """A canvas that paints itself as a rounded, outlined box.

        Children packed inside it with a few pixels of padding sit on the box
        and leave its corners showing. `box.colours` can be changed and
        `box.repaint()` called, which is how a field shows its focus ring.
        """
        box = tk.Canvas(
            parent,
            bg=ground or ground_of(parent, self.pal.bg),
            highlightthickness=0,
            borderwidth=0,
        )
        box.colours = {"fill": fill, "edge": edge}  # type: ignore[attr-defined]

        def paint(_event: tk.Event | None = None) -> None:
            box.delete("box")
            width, height = box.winfo_width(), box.winfo_height()
            if width > 2 and height > 2:
                colours = box.colours  # type: ignore[attr-defined]
                rounded_rect(
                    box, 0, 0, width - 1, height - 1, radius,
                    fill=colours["fill"], outline=colours["edge"], tags="box",
                )  # fmt: skip
                box.tag_lower("box")

        box.bind("<Configure>", paint, add="+")
        box.repaint = paint  # type: ignore[attr-defined]
        return box

    def draw_tile(
        self,
        canvas: tk.Canvas,
        x: float,
        y: float,
        size: int,
        icon: str,
        lit: bool = False,
        ink: str | None = None,
    ) -> None:
        """The rounded square an icon sits in; tinted when it is the one in use."""
        pal = self.pal
        if lit:
            fill = theme.mix(pal.highlight, pal.bg, 0.16)
            edge = theme.mix(pal.highlight, pal.bg, 0.35)
            colour = pal.highlight
        else:
            fill, edge, colour = pal.panel_hover, pal.field_border, ink or pal.muted
        rounded_rect(
            canvas, x, y, x + size, y + size, 6 if size < 30 else 7, fill=fill, outline=edge
        )
        glyph = 14 if size < 30 else 15
        offset = (size - glyph) / 2
        icons.paint(canvas, icon, x + offset, y + offset, glyph, colour)

    def measure(self, spec: tuple | str, text: str) -> int:
        """Pixel width of `text` in the font `spec`."""
        key = spec if isinstance(spec, tuple) else (spec,)
        if key not in self._fonts:
            self._fonts[key] = tkfont.Font(font=spec)
        return self._fonts[key].measure(text)

    def elide(self, label: tk.Label, text: str) -> None:
        """Keep `label` showing `text`, cut with an ellipsis to its width.

        Tk clips a label that is too narrow mid-glyph. A list row or a path
        that ends in "…" reads as deliberate; one that ends in half a letter
        reads as broken.
        """
        label.full_text = text  # type: ignore[attr-defined]

        def fit(_event: tk.Event | None = None) -> None:
            full = label.full_text  # type: ignore[attr-defined]
            room = label.winfo_width() - 2 * int(label.cget("padx"))
            if room <= 1:
                label.configure(text=full)
                return
            spec = label.cget("font")
            if self.measure(spec, full) <= room:
                label.configure(text=full)
                return
            low, high = 0, len(full)
            while low < high:
                middle = (low + high + 1) // 2
                if self.measure(spec, full[:middle].rstrip() + "…") <= room:
                    low = middle
                else:
                    high = middle - 1
            label.configure(text=full[:low].rstrip() + "…")

        label.configure(text=text)
        label.bind("<Configure>", fit, add="+")

    # ── containers ───────────────────────────────────────────────────────
    def frame(self, parent: tk.Misc, bg: str | None = None, **kwargs) -> tk.Frame:
        return tk.Frame(parent, bg=bg or self.pal.bg, **kwargs)

    def card(self, parent: tk.Misc, pad: int | None = None, bg: str | None = None) -> tk.Canvas:
        """A rounded block with a hairline border: the grouping unit.

        Fill it through `card.inner`; the card itself is only the outline.
        """
        pad = self.m.pad if pad is None else pad
        fill = bg or self.pal.panel
        outer = self.round_box(parent, fill, self.pal.border)
        # 4 px keeps the inner frame clear of the rounded corners.
        inner = tk.Frame(outer, bg=fill, padx=max(0, pad - 4), pady=max(0, pad - 4))
        inner.pack(fill="both", expand=True, padx=4, pady=4)
        outer.inner = inner  # type: ignore[attr-defined]
        return outer

    def card_title(self, parent: tk.Misc, title: str, hint: str = "") -> tk.Frame:
        """A card's own title and, optionally, one line about it; returns the
        title row so a button can sit at its right-hand end."""
        ground = ground_of(parent, self.pal.panel)
        row = tk.Frame(parent, bg=ground)
        row.pack(fill="x")
        tk.Label(row, text=title, bg=ground, fg=self.pal.fg, font=self.semi(14), anchor="w").pack(
            side="left"
        )
        if hint:
            tk.Label(
                parent,
                text=hint,
                bg=ground,
                fg=self.pal.muted,
                font=self.px(12),
                anchor="w",
                justify="left",
                wraplength=520,
            ).pack(fill="x", pady=(2, 0))
        tk.Frame(parent, bg=ground, height=self.m.gap).pack(fill="x")
        return row

    def divider(self, parent: tk.Misc, pady: tuple[int, int] = (0, 0)) -> tk.Frame:
        line = tk.Frame(parent, bg=self.pal.border, height=1)
        line.pack(fill="x", pady=pady)
        return line

    # ── text ─────────────────────────────────────────────────────────────
    def label(
        self,
        parent: tk.Misc,
        text: str,
        *,
        bg: str | None = None,
        fg: str | None = None,
        size: int = SIZE_BODY,
        bold: bool = False,
        mono: bool = False,
        **kwargs,
    ) -> tk.Label:
        return tk.Label(
            parent,
            text=text,
            bg=bg or self.pal.bg,
            fg=fg or self.pal.fg,
            font=self.fm(size) if mono else self.f(size, bold),
            **kwargs,
        )

    def heading(
        self, parent: tk.Misc, text: str, hint: str = "", bg: str | None = None
    ) -> tk.Frame:
        """A page header: the title, one line about it, and a slot at the
        right for the page's own actions — which this returns.

        No icon: the navigation entry beside it already carries one, and the
        same glyph twice on one screen is decoration, not information.
        """
        ground = bg or self.pal.bg
        top = self.frame(parent, bg=ground)
        top.pack(fill="x", anchor="w", pady=(0, 16))
        actions = self.frame(top, bg=ground)
        actions.pack(side="right")
        text_box = self.frame(top, bg=ground)
        text_box.pack(side="left", fill="x", expand=True)
        tk.Label(
            text_box, text=text, bg=ground, fg=self.pal.fg, font=self.semi(20), anchor="w"
        ).pack(fill="x")
        if hint:
            tk.Label(
                text_box, text=hint, bg=ground, fg=self.pal.muted, font=self.px(12), anchor="w"
            ).pack(fill="x", pady=(2, 0))
        return actions

    def section_label(self, parent: tk.Misc, text: str, bg: str | None = None) -> tk.Label:
        """A group's name above its card, in sentence case."""
        widget = tk.Label(
            parent,
            text=text,
            font=self.semi(12),
            fg=self.pal.muted,
            bg=bg or ground_of(parent, self.pal.bg),
            anchor="w",
            padx=2,
        )
        widget.pack(fill="x", pady=(self.m.gap_lg, self.m.gap_sm))
        return widget

    def search_field(self, parent: tk.Misc, placeholder: str = "", width: int = 40) -> tk.Entry:
        """A field with a magnifier inside it. Returns the entry; its outline
        frame — the thing to pack — is `entry.field`."""
        pal = self.pal
        field = self.round_box(parent, pal.field_bg, pal.field_border, radius=8)
        field.configure(cursor="xterm")
        inner = tk.Frame(field, bg=pal.field_bg)
        inner.pack(fill="both", expand=True, padx=4, pady=4)
        glass = icons.draw(inner, "search", 14, pal.faint, pal.field_bg)
        glass.pack(side="left", padx=(6, 0))
        entry = self.entry(inner, "", width=width, mono=False, placeholder=placeholder)
        entry.configure(highlightthickness=0, borderwidth=4)
        entry.pack(side="left", fill="x", expand=True)

        def ring(colour: str) -> None:
            field.colours["edge"] = colour  # type: ignore[attr-defined]
            field.repaint()  # type: ignore[attr-defined]

        entry.bind("<FocusIn>", lambda _e: ring(pal.muted), add="+")
        entry.bind("<FocusOut>", lambda _e: ring(pal.field_border), add="+")
        glass.bind("<Button-1>", lambda _e: entry.focus_set())
        field.bind("<Button-1>", lambda _e: entry.focus_set())
        entry.field = field  # type: ignore[attr-defined]
        return entry

    def keycap(self, parent: tk.Misc, text: str, bg: str | None = None) -> tk.Canvas:
        """A shortcut as filled key caps: 'Ctrl+Alt+D' gives three."""
        ground = bg or ground_of(parent, self.pal.bg)
        keys = tuple(text.split("+")) if len(text) > 1 else (text,)
        font = self.px(11)
        width = sum(max(20, self.measure(font, key) + 10) for key in keys) + 4 * (len(keys) - 1)
        caps = tk.Canvas(
            parent, width=width, height=20, bg=ground, highlightthickness=0, borderwidth=0
        )
        draw_keys(caps, keys, width, 10, self.pal, font, self.measure)
        return caps

    # ── buttons ──────────────────────────────────────────────────────────
    def button(
        self,
        parent: tk.Misc,
        text: str,
        command: Callable[[], None],
        kind: str = "ghost",
        pack: bool = True,
        icon: str = "",
        tip: str = "",
        **pack_kwargs,
    ) -> tk.Canvas:
        """A rounded button drawn on a canvas, with hover and press states.

        It fires on release, and only when the pointer is still over it — the
        way native buttons behave, so a press can be abandoned by dragging off.
        `icon` puts an outline glyph before the text; with no text the button
        is a square icon button, and `tip` says what it does on hover.
        """
        pal = self.pal
        ground = ground_of(parent, pal.bg)
        kind = kind if kind in BUTTON_KINDS else "ghost"
        # (fill, ink, edge) at rest and under the pointer
        rest, hover = {
            "primary": (
                (pal.accent, pal.on_accent, pal.accent),
                (pal.accent_hover, pal.on_accent, pal.accent_hover),
            ),
            "ghost": (
                (pal.panel_hover, pal.fg, pal.field_border),
                (pal.panel_selected, pal.fg, pal.border_strong),
            ),
            "quiet": ((ground, pal.muted, ground), (pal.panel_hover, pal.fg, pal.panel_hover)),
            "danger": (
                (pal.panel_hover, pal.danger, pal.field_border),
                (pal.panel_selected, pal.danger, pal.border_strong),
            ),
        }[kind]
        font = self.semi(12) if kind == "primary" else self.px(12)
        height = 32
        state = {"text": text, "style": rest}

        canvas = tk.Canvas(
            parent,
            height=height,
            bg=ground,
            highlightthickness=0,
            borderwidth=0,
            cursor="hand2",
        )

        def natural_width() -> int:
            if not state["text"]:
                return height
            width = self.measure(font, state["text"]) + 24
            return width + (20 if icon else 0)

        def paint(style: tuple[str, str, str] | None = None) -> None:
            if style is not None:
                state["style"] = style
            fill, ink, edge = state["style"]
            canvas.delete("all")
            width = max(canvas.winfo_width(), int(canvas.cget("width")))
            if canvas.winfo_width() > 1:
                width = canvas.winfo_width()
            rounded_rect(canvas, 0, 0, width - 1, height - 1, 6, fill=fill, outline=edge)
            # Content is centred, so a button stretched to fill keeps it balanced.
            x = (width - natural_width()) / 2 + (12 if state["text"] else 9)
            if icon:
                icons.paint(canvas, icon, x, (height - 14) / 2, 14, ink)
                x += 20
            if state["text"]:
                canvas.create_text(
                    x, height / 2, text=state["text"], anchor="w", fill=ink, font=font
                )

        def set_text(value: str) -> None:
            state["text"] = value
            canvas.configure(width=natural_width())
            paint()

        def pointer_inside() -> bool:
            try:
                x, y = canvas.winfo_pointerxy()
                return canvas.winfo_containing(x, y) is canvas
            except (tk.TclError, KeyError):
                return False

        def on_release(_event: tk.Event) -> None:
            if pointer_inside():
                paint(hover)
                command()
            else:
                paint(rest)

        canvas.configure(width=natural_width())
        canvas.bind("<Configure>", lambda _e: paint(), add="+")
        canvas.bind("<Enter>", lambda _e: paint(hover))
        canvas.bind("<Leave>", lambda _e: paint(rest))
        canvas.bind("<ButtonRelease-1>", on_release)
        paint()
        if tip:
            self.tooltip([canvas], tip)
        canvas.caption = _Caption(set_text, lambda: state["text"]) if text else None  # type: ignore[attr-defined]
        if pack:
            options = {"side": "left", "padx": (0, self.m.gap_sm)}
            options.update(pack_kwargs)
            canvas.pack(**options)
        return canvas

    def tooltip(self, widgets: Sequence[tk.Misc], text: str) -> None:
        """A short label under the pointer after a moment's hover."""
        pal = self.pal
        state: dict[str, object] = {"job": None, "window": None}

        def hide(_event: tk.Event | None = None) -> None:
            job = state["job"]
            if job is not None:
                try:
                    widgets[0].after_cancel(job)  # type: ignore[arg-type]
                except tk.TclError:
                    pass
                state["job"] = None
            window = state["window"]
            if window is not None:
                try:
                    window.destroy()  # type: ignore[attr-defined]
                except tk.TclError:
                    pass
                state["window"] = None

        def show() -> None:
            state["job"] = None
            anchor = widgets[0]
            try:
                x = anchor.winfo_rootx()
                y = anchor.winfo_rooty() + anchor.winfo_height() + 6
                window = tk.Toplevel(anchor)
            except tk.TclError:
                return
            window.overrideredirect(True)
            try:
                window.attributes("-topmost", True)
            except tk.TclError:
                pass
            window.configure(bg=pal.border)
            tk.Label(
                window,
                text=text,
                bg=pal.elevated,
                fg=pal.fg,
                font=self.f(SIZE_TINY),
                padx=8,
                pady=4,
            ).pack(padx=1, pady=1)
            window.geometry(f"+{x}+{y}")
            state["window"] = window

        def schedule(_event: tk.Event) -> None:
            if state["job"] is None and state["window"] is None:
                state["job"] = widgets[0].after(550, show)

        for widget in widgets:
            widget.bind("<Enter>", schedule, add="+")
            widget.bind("<Leave>", hide, add="+")
            widget.bind("<ButtonPress-1>", hide, add="+")
            widget.bind("<Destroy>", hide, add="+")

    # ── inputs ───────────────────────────────────────────────────────────
    def _field_border(self, widget: tk.Widget) -> None:
        """Brighten a field's outline under the pointer; focus has its own."""

        def enter(_event: tk.Event) -> None:
            widget.configure(highlightbackground=self.pal.border_strong)

        def leave(_event: tk.Event) -> None:
            widget.configure(highlightbackground=self.pal.field_border)

        widget.bind("<Enter>", enter, add="+")
        widget.bind("<Leave>", leave, add="+")

    def entry(
        self,
        parent: tk.Misc,
        value: str = "",
        width: int = 24,
        mono: bool = True,
        show: str | None = None,
        placeholder: str = "",
    ) -> tk.Entry:
        var = tk.StringVar(value=value)
        font = self.fm(SIZE_SMALL) if mono else self.f(SIZE_SMALL)
        widget = tk.Entry(
            parent,
            textvariable=var,
            bg=self.pal.field_bg,
            fg=self.pal.fg,
            insertbackground=self.pal.fg,
            insertwidth=1,
            disabledbackground=self.pal.field_bg,
            readonlybackground=self.pal.field_bg,
            disabledforeground=self.pal.muted,
            selectbackground=self.pal.panel_selected,
            selectforeground=self.pal.fg,
            relief="flat",
            borderwidth=FIELD_INSET,
            font=font,
            highlightthickness=1,
            highlightbackground=self.pal.field_border,
            highlightcolor=self.pal.muted,
            width=width,
            show=show or "",
        )
        widget.var = var  # type: ignore[attr-defined]
        self._field_border(widget)
        if placeholder:
            self.placeholder(widget, var, placeholder, font)
        return widget

    def placeholder(self, widget: tk.Widget, var: tk.StringVar, text: str, font: tuple) -> None:
        """Faint example text inside an empty field.

        It stays while the field is focused and empty, as placeholders do; it
        sits a hair right of the caret so the caret stays visible.
        """
        hint = tk.Label(
            widget,
            text=text,
            bg=self.pal.field_bg,
            fg=self.pal.faint,
            font=font,
            padx=0,
            pady=0,
            cursor="xterm",
        )
        hint.bind("<Button-1>", lambda _e: widget.focus_set())

        def sync(*_args: object) -> None:
            try:
                if var.get():
                    hint.place_forget()
                else:
                    hint.place(x=FIELD_INSET + 3, rely=0.5, anchor="w")
            except tk.TclError:
                pass

        var.trace_add("write", sync)
        sync()

    def text_field(self, parent: tk.Misc, height: int = 4, mono: bool = True) -> tk.Text:
        """A multi-line field styled like `entry`."""
        widget = tk.Text(
            parent,
            height=height,
            bg=self.pal.field_bg,
            fg=self.pal.fg,
            insertbackground=self.pal.fg,
            insertwidth=1,
            selectbackground=self.pal.panel_selected,
            selectforeground=self.pal.fg,
            relief="flat",
            font=self.fm(SIZE_SMALL) if mono else self.f(SIZE_SMALL),
            highlightthickness=1,
            highlightbackground=self.pal.field_border,
            highlightcolor=self.pal.muted,
            padx=FIELD_INSET,
            pady=FIELD_INSET,
            wrap="word",
            undo=True,
        )
        self._field_border(widget)
        return widget

    def checkbox(
        self,
        parent: tk.Misc,
        text: str = "",
        value: bool = False,
        bg: str | None = None,
        variable: tk.BooleanVar | None = None,
    ) -> tk.Frame:
        """An on/off switch drawn in the palette, with its label beside it.

        Clicking the switch or the text toggles it; so does Space when it has
        the keyboard focus, which Tab gives it like any native checkbox. The
        name and `.var` are a checkbox's, so callers did not have to change.
        """
        pal = self.pal
        ground = bg or ground_of(parent, pal.bg)
        var = variable if variable is not None else tk.BooleanVar(value=value)
        holder = tk.Frame(parent, bg=ground, cursor="hand2", takefocus=1, highlightthickness=0)
        width, height = 30, 18
        box = tk.Canvas(
            holder,
            width=width + 2,
            height=height + 2,
            bg=ground,
            highlightthickness=0,
            borderwidth=0,
            cursor="hand2",
        )
        box.pack(side="left", pady=1)
        caption = None
        if text:
            caption = tk.Label(
                holder,
                text=text,
                bg=ground,
                fg=pal.fg,
                font=self.px(13),
                padx=0,
                pady=0,
                cursor="hand2",
            )
            caption.pack(side="left", padx=(10, 0))
        state = {"hover": False, "focus": False}

        def draw(*_args: object) -> None:
            try:
                box.delete("all")
                on = bool(var.get())
            except tk.TclError:
                return
            if on:
                track = theme.mix(pal.highlight, pal.fg, 0.15) if state["hover"] else pal.highlight
            else:
                track = pal.muted if state["hover"] else pal.border_strong
            edge = pal.fg if state["focus"] else track
            rounded_rect(box, 1, 1, width + 1, height + 1, height / 2, fill=track, outline=edge)
            knob = width - 13 if on else 4
            box.create_oval(knob, 4, knob + 12, 16, fill=pal.bg if on else pal.fg, outline="")

        def toggle(_event: tk.Event | None = None) -> str:
            var.set(not bool(var.get()))
            holder.focus_set()
            return "break"

        def hover(on: bool) -> None:
            state["hover"] = on
            draw()

        def focus(on: bool) -> None:
            state["focus"] = on
            draw()

        for widget in (holder, box, caption):
            if widget is None:
                continue
            widget.bind("<Button-1>", toggle)
            widget.bind("<Enter>", lambda _e: hover(True))
            widget.bind("<Leave>", lambda _e: hover(False))
        holder.bind("<space>", toggle)
        holder.bind("<FocusIn>", lambda _e: focus(True))
        holder.bind("<FocusOut>", lambda _e: focus(False))
        trace = var.trace_add("write", draw)
        holder.bind("<Destroy>", lambda _e: _untrace(var, trace), add="+")
        draw()
        holder.var = var  # type: ignore[attr-defined]
        return holder

    def choice(
        self,
        parent: tk.Misc,
        value: str,
        options: Sequence[str],
        command: Callable[[str], None] | None = None,
        width: int | None = None,
    ) -> tk.Frame:
        """A drop-down: the current value, a chevron, and a menu on click."""
        pal = self.pal
        options = list(options or [value])
        var = tk.StringVar(value=value)
        holder = tk.Frame(
            parent,
            bg=pal.field_bg,
            highlightthickness=1,
            highlightbackground=pal.field_border,
            highlightcolor=pal.muted,
            cursor="hand2",
            takefocus=1,
        )
        shown = tk.Label(
            holder,
            textvariable=var,
            bg=pal.field_bg,
            fg=pal.fg,
            font=self.f(SIZE_SMALL),
            anchor="w",
            width=width or max(len(option) for option in options) + 2,
            padx=FIELD_INSET + 2,
            pady=self.m.control_pad_y - 1,
            cursor="hand2",
        )
        shown.pack(side="left", fill="x", expand=True)
        chevron = icons.draw(holder, "chevron-down", 14, pal.muted, pal.field_bg)
        chevron.configure(cursor="hand2")
        chevron.pack(side="right", padx=(0, FIELD_INSET))

        menu = tk.Menu(
            holder,
            tearoff=0,
            bg=pal.elevated,
            fg=pal.fg,
            activebackground=pal.panel_selected,
            activeforeground=pal.fg,
            selectcolor=pal.fg,
            font=self.f(SIZE_SMALL),
            relief="flat",
            borderwidth=1,
            activeborderwidth=0,
        )

        def picked(option: str) -> None:
            if command is not None:
                command(option)

        for option in options:
            menu.add_radiobutton(
                label=option, value=option, variable=var, command=lambda o=option: picked(o)
            )

        def open_menu(_event: tk.Event | None = None) -> str:
            holder.focus_set()
            try:
                menu.tk_popup(holder.winfo_rootx(), holder.winfo_rooty() + holder.winfo_height())
            finally:
                menu.grab_release()
            return "break"

        for widget in (holder, shown, chevron):
            widget.bind("<Button-1>", open_menu)
        holder.bind("<space>", open_menu)
        holder.bind("<Return>", open_menu)
        self._field_border(holder)
        holder.var = var  # type: ignore[attr-defined]
        holder.menu = menu  # type: ignore[attr-defined]
        return holder

    def segmented(
        self,
        parent: tk.Misc,
        options: Sequence[tuple[str, str]],
        variable: tk.StringVar,
        command: Callable[[], None] | None = None,
    ) -> tk.Frame:
        """A row of tabs in one rounded track: the modern shape of a radio group."""
        pal = self.pal
        ground = ground_of(parent, pal.bg)
        font = self.px(12)
        chip = theme.mix(pal.fg, pal.panel_hover, 0.08)
        spans: list[tuple[float, float, str, str]] = []  # x1, x2, label, value
        x = 3.0
        for label, value in options:
            width = self.measure(font, label) + 24
            spans.append((x, x + width, label, value))
            x += width
        height = 30
        track = tk.Canvas(
            parent,
            width=int(x + 3),
            height=height,
            bg=ground,
            highlightthickness=0,
            borderwidth=0,
            cursor="hand2",
        )
        state: dict[str, str | None] = {"hover": None}

        def paint() -> None:
            track.delete("all")
            rounded_rect(
                track, 0, 0, x + 2, height - 1, 8, fill=pal.panel_hover, outline=pal.field_border
            )
            current = variable.get()
            for x1, x2, label, value in spans:
                chosen = value == current
                if chosen:
                    rounded_rect(track, x1, 3, x2, height - 4, 6, fill=chip)
                ink = pal.fg if chosen or value == state["hover"] else pal.muted
                track.create_text((x1 + x2) / 2, height / 2, text=label, fill=ink, font=font)

        def value_at(position: float) -> str | None:
            return next((value for x1, x2, _l, value in spans if x1 <= position < x2), None)

        def select(value: str, notify: bool = True) -> None:
            variable.set(value)
            paint()
            # The initial paint must not fire the callback: the page is still
            # being built, and the widgets it reads may not exist yet.
            if command is not None and notify:
                command()

        def click(event: tk.Event) -> None:
            value = value_at(event.x)
            if value is not None:
                select(value)

        def hover(event: tk.Event | None) -> None:
            state["hover"] = value_at(event.x) if event is not None else None
            paint()

        track.bind("<Button-1>", click)
        track.bind("<Motion>", hover)
        track.bind("<Leave>", lambda _e: hover(None))
        track.select = select  # type: ignore[attr-defined]
        track.var = variable  # type: ignore[attr-defined]
        select(variable.get() or options[0][1], notify=False)
        return track

    # ── read-only surfaces ───────────────────────────────────────────────
    def textbox(self, parent: tk.Misc, height: int = 12) -> tk.Text:
        """A read-only, monospaced output area."""
        return tk.Text(
            parent,
            height=height,
            bg=self.pal.panel,
            fg=self.pal.fg,
            insertbackground=self.pal.fg,
            selectbackground=self.pal.panel_selected,
            selectforeground=self.pal.fg,
            relief="flat",
            font=self.fm(SIZE_SMALL),
            highlightthickness=1,
            highlightbackground=self.pal.border,
            highlightcolor=self.pal.border,
            wrap="none",
            state="disabled",
            padx=self.m.gap,
            pady=self.m.gap_sm + 2,
            spacing1=1,
            spacing3=1,
        )

    def scrollbar(
        self, parent: tk.Misc, command: Callable[..., object], ground: str | None = None
    ) -> Scrollbar:
        """A thin scrollbar that belongs to the palette. Tk's default is a
        bevelled slab with arrow buttons that ruins an otherwise quiet window."""
        return Scrollbar(parent, command, self.pal, ground or ground_of(parent, self.pal.bg))

    def scrollable(self, parent: tk.Misc, root: tk.Misc | None = None) -> tk.Frame:
        """A vertically scrolling frame; returns the frame to fill."""
        ground = ground_of(parent, self.pal.bg)
        canvas = tk.Canvas(parent, bg=ground, highlightthickness=0, borderwidth=0)
        bar = self.scrollbar(parent, canvas.yview, ground)
        inner = tk.Frame(canvas, bg=ground)
        window = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(window, width=e.width))
        canvas.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y", padx=(self.m.gap_sm, 0))
        canvas.pack(side="left", fill="both", expand=True)

        def wheel(event: tk.Event) -> None:
            if bar.first > 0 or bar.last < 1:
                canvas.yview_scroll(wheel_steps(event), "units")

        # bind_all so the wheel works over the labels inside; callers clear it
        # again when another view takes over the content area.
        binder = root or parent.winfo_toplevel()
        for sequence in WHEEL_EVENTS:
            binder.bind_all(sequence, wheel)
        return inner

    def rows(self, parent: tk.Misc, **kwargs) -> RowList:
        """A selectable list of rows. See `RowList`."""
        return RowList(self, parent, **kwargs)

    # ── helpers ──────────────────────────────────────────────────────────
    @staticmethod
    def fill(widget: tk.Text, lines: Iterable[str], empty: str = "") -> None:
        text = "\n".join(lines)
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text or empty)
        widget.configure(state="disabled")

    def chrome(self, window: tk.Misc, title: str) -> None:
        """Window title, icon and ground colour — the three things every
        window gets wrong separately if they are set separately."""
        try:
            window.title(title)
        except tk.TclError:
            pass
        window.configure(bg=self.pal.bg)
        branding.apply_window_icon(window)

    def icon(
        self,
        parent: tk.Misc,
        name: str,
        size: int = 18,
        colour: str | None = None,
        bg: str | None = None,
    ) -> tk.Canvas:
        """One outline icon."""
        return icons.draw(
            parent, name, size, colour or self.pal.fg, bg or ground_of(parent, self.pal.bg)
        )

    def brand(self, parent: tk.Misc, size: int = 22, bg: str | None = None) -> tk.Widget:
        """The app mark: the same terminal prompt the OS icon carries, drawn
        as a stroke so it sits at the same weight as the rest of the chrome."""
        ground = bg or self.pal.bg
        try:
            return self.icon(parent, "terminal", size, self.pal.fg, ground)
        except Exception:
            return self.label(parent, "palaunch", bg=ground, size=SIZE_TITLE, bold=True)


class _Caption:
    """Stands in for the label a button used to have, so `button.caption
    .configure(text=…)` still changes what a drawn button says."""

    def __init__(self, set_text: Callable[[str], None], get_text: Callable[[], str]) -> None:
        self._set, self._get = set_text, get_text

    def configure(self, **options: object) -> None:
        if "text" in options:
            self._set(str(options["text"]))

    config = configure

    def cget(self, key: str) -> str:
        return self._get() if key == "text" else ""


def elide_text(measure: Callable[[tuple, str], int], text: str, font: tuple, room: float) -> str:
    """`text`, cut with an ellipsis so it fits `room` pixels in `font`."""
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


def _untrace(var: tk.Variable, trace: str) -> None:
    try:
        var.trace_remove("write", trace)
    except (tk.TclError, ValueError):
        pass


class Scrollbar(tk.Canvas):
    """An eight-pixel track with a thumb and nothing else.

    Speaks the same protocol as `tk.Scrollbar` — `set(first, last)` from the
    scrolled widget, `command("moveto" | "scroll", …)` back to it — so it
    drops in wherever a scrollbar is expected. The thumb hides when there is
    nothing to scroll.
    """

    WIDTH = 8
    MIN_THUMB = 28

    def __init__(
        self, parent: tk.Misc, command: Callable[..., object], pal: theme.Palette, ground: str
    ) -> None:
        super().__init__(
            parent,
            width=self.WIDTH,
            bg=ground,
            highlightthickness=0,
            borderwidth=0,
            takefocus=0,
        )
        self.command = command
        self.pal = pal
        self.first, self.last = 0.0, 1.0
        self._grab: float | None = None
        self.thumb = self.create_rectangle(0, 0, 0, 0, fill=pal.border_strong, outline="")
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Enter>", lambda _e: self.itemconfigure(self.thumb, fill=pal.faint))
        self.bind("<Leave>", lambda _e: self._rest())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", self._release)

    def set(self, first: str | float, last: str | float) -> None:  # type: ignore[override]
        self.first, self.last = float(first), float(last)
        self._draw()

    def _span(self) -> tuple[float, float]:
        height = max(self.winfo_height(), 1)
        top = self.first * height
        bottom = max(self.last * height, top + self.MIN_THUMB)
        if bottom > height:
            top, bottom = height - (bottom - top), height
        return top, bottom

    def _draw(self) -> None:
        if self.first <= 0 and self.last >= 1:
            self.coords(self.thumb, 0, 0, 0, 0)
            return
        top, bottom = self._span()
        self.coords(self.thumb, 1, top, self.WIDTH - 1, bottom)

    def _rest(self) -> None:
        if self._grab is None:
            self.itemconfigure(self.thumb, fill=self.pal.border_strong)

    def _press(self, event: tk.Event) -> None:
        if self.first <= 0 and self.last >= 1:
            return
        top, bottom = self._span()
        if top <= event.y <= bottom:
            self._grab = event.y - top
        else:
            self.command("scroll", 1 if event.y > bottom else -1, "pages")

    def _drag(self, event: tk.Event) -> None:
        if self._grab is None:
            return
        height = max(self.winfo_height(), 1)
        self.command("moveto", max(0.0, (event.y - self._grab) / height))

    def _release(self, _event: tk.Event) -> None:
        self._grab = None
        self._rest()


@dataclass
class RowAction:
    """A button drawn on the selected row of a `RowList`."""

    command: Callable[[], None]
    label: str = ""
    icon: str = ""
    kind: str = "quiet"  # quiet | primary | danger


@dataclass
class ListRow:
    """One line of a `RowList`."""

    title: str
    detail: str = ""  # a second, quieter line
    meta: str = ""  # right-aligned, e.g. "12 steps"
    tags: tuple[str, ...] = ()  # small filled labels before the meta
    lead: str = ""  # a fixed-width prefix, e.g. a step number
    dimmed: bool = False  # drawn in the muted tone: a disabled step
    icon: str = ""  # a tile with this icon before the title
    keys: tuple[str, ...] = ()  # a hotkey, drawn as key caps
    when: str = ""  # a time, drawn after a clock
    dot: bool = False  # a highlight dot after the title: running
    note: str = ""  # a quiet word after the title, e.g. "Default"
    actions: tuple[RowAction, ...] = ()  # on the selected row, in place of the right side


class RowList(tk.Canvas):
    """A selectable, scrolling list of rows in a rounded card.

    It replaces `tk.Listbox`, which can only show one font in one colour.
    Each row is drawn on its own canvas: an optional icon tile, a semibold
    title, a quieter detail line, and on the right tags, key caps, a time and
    a meta text, or the row's own buttons once it is selected. Keyboard use
    matches a listbox: click or Tab to focus, ↑/↓ to move, Enter or a double
    click to activate. The selection API (`curselection`, `selection_set`,
    `selection_clear`, `get`) is a listbox's too, so callers read the same.
    """

    def __init__(
        self,
        kit: Kit,
        parent: tk.Misc,
        *,
        empty: str = "Nothing here yet.",
        on_select: Callable[[int], None] | None = None,
        on_activate: Callable[[int], None] | None = None,
        mono_detail: bool = False,
        height: int = 200,
    ) -> None:
        pal = kit.pal
        super().__init__(parent, bg=ground_of(parent, pal.bg), highlightthickness=0, borderwidth=0)
        self.kit = kit
        self.pal = pal
        self.empty_text = empty
        self.on_select = on_select
        self.on_activate = on_activate
        self.mono_detail = mono_detail
        self.items: list[ListRow] = []
        self.row_widgets: list[tk.Canvas] = []
        self.selected: int | None = None
        self.hovered: int | None = None
        self.focused = False
        self.bind("<Configure>", self._paint_card, add="+")

        body = tk.Frame(self, bg=pal.panel)
        body.pack(fill="both", expand=True, padx=4, pady=4)
        self.canvas = tk.Canvas(
            body, bg=pal.panel, highlightthickness=0, borderwidth=0, height=height, takefocus=1
        )
        self.bar = kit.scrollbar(body, self.canvas.yview, pal.panel)
        self.bar.pack(side="right", fill="y", padx=(0, 2), pady=4)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=pal.panel, pady=2)
        self._window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.inner.bind(
            "<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )
        self.canvas.bind(
            "<Configure>", lambda e: self.canvas.itemconfigure(self._window, width=e.width)
        )
        for sequence, handler in (
            ("<Up>", lambda _e: self.move(-1)),
            ("<Down>", lambda _e: self.move(1)),
            ("<Home>", lambda _e: self._select(0, notify=True) if self.items else None),
            ("<End>", lambda _e: self._select(len(self.items) - 1, notify=True)),
            ("<Return>", lambda _e: self._activate()),
            ("<FocusIn>", lambda _e: self._focus(True)),
            ("<FocusOut>", lambda _e: self._focus(False)),
        ):
            self.canvas.bind(sequence, handler)
        self._bind_wheel(self.canvas)
        self._bind_wheel(self.inner)
        self.set_rows([])

    def _paint_card(self, _event: tk.Event | None = None) -> None:
        self.delete("card")
        width, height = self.winfo_width(), self.winfo_height()
        if width > 2 and height > 2:
            rounded_rect(
                self, 0, 0, width - 1, height - 1, 10,
                fill=self.pal.panel, outline=self.pal.border, tags="card",
            )  # fmt: skip
            self.tag_lower("card")

    # ── listbox-shaped API ───────────────────────────────────────────────
    def set_rows(self, rows: Sequence[ListRow], select: int | None = 0) -> None:
        """Replace every row. Selects `select` (clamped), or nothing if None."""
        for child in self.inner.winfo_children():
            child.destroy()
        self.row_widgets = []
        self.items = list(rows)
        self.hovered = None
        if not self.items:
            self.selected = None
            note = tk.Label(
                self.inner,
                text=self.empty_text,
                bg=self.pal.panel,
                fg=self.pal.faint,
                font=self.kit.px(12),
                pady=self.kit.m.gap * 2,
            )
            note.pack(fill="x")
            self._bind_wheel(note)
            self.canvas.yview_moveto(0)
            return
        for index, row in enumerate(self.items):
            self.row_widgets.append(self._build_row(index, row))
        self.selected = None
        if select is not None:
            self._select(min(max(select, 0), len(self.items) - 1), notify=False)
        self.canvas.yview_moveto(0)

    def curselection(self) -> tuple[int, ...]:
        return () if self.selected is None else (self.selected,)

    def selection_set(self, index: int) -> None:
        if 0 <= index < len(self.items):
            self._select(index, notify=False)

    def selection_clear(self, first: int = 0, last: int | str | None = None) -> None:
        if self.selected is None:
            return
        end = len(self.items) - 1 if last in (None, "end") else int(last)  # type: ignore[arg-type]
        if first <= self.selected <= end:
            previous, self.selected = self.selected, None
            self._paint(previous)

    def get(self, index: int) -> str:
        row = self.items[index]
        return " ".join(part for part in (row.title, row.detail, row.meta) if part)

    def size(self) -> int:  # type: ignore[override]
        return len(self.items)

    def move(self, delta: int) -> str:  # type: ignore[override]
        if not self.items:
            return "break"
        current = self.selected if self.selected is not None else (-1 if delta > 0 else 0)
        self._select(max(0, min(len(self.items) - 1, current + delta)), notify=True)
        return "break"

    def see(self, index: int) -> None:
        if not 0 <= index < len(self.row_widgets):
            return
        self.update_idletasks()
        total = max(self.inner.winfo_height(), 1)
        view = self.canvas.winfo_height()
        widget = self.row_widgets[index]
        top, bottom = widget.winfo_y(), widget.winfo_y() + widget.winfo_height()
        first, last = self.canvas.yview()
        if top < first * total:
            self.canvas.yview_moveto(max(0.0, (top - 4) / total))
        elif bottom > last * total:
            self.canvas.yview_moveto(max(0.0, (bottom + 4 - view) / total))

    # ── drawing ──────────────────────────────────────────────────────────
    def _build_row(self, index: int, row: ListRow) -> tk.Canvas:
        canvas = tk.Canvas(
            self.inner,
            height=48 if row.detail else 40,
            bg=self.pal.panel,
            highlightthickness=0,
            borderwidth=0,
        )
        canvas.pack(fill="x", padx=2, pady=(0, 2))
        canvas.bind("<Configure>", lambda _e, i=index: self._paint(i))
        canvas.bind("<Enter>", lambda _e, i=index: self._hover(i))
        canvas.bind("<Leave>", lambda _e, i=index: self._unhover(i))
        canvas.bind("<Button-1>", lambda _e, i=index: self._click(i))
        canvas.bind("<Double-Button-1>", lambda _e, i=index: self._activate(i))
        self._bind_wheel(canvas)
        return canvas

    def _paint(self, index: int | None) -> None:
        if index is None or not 0 <= index < len(self.row_widgets):
            return
        kit, pal = self.kit, self.pal
        canvas, row = self.row_widgets[index], self.items[index]
        canvas.delete("all")
        width, height = canvas.winfo_width(), int(canvas.cget("height"))
        if width <= 1:
            return
        chosen = index == self.selected
        ground = (
            pal.panel_selected if chosen else pal.panel_hover if index == self.hovered else None
        )
        if ground is not None:
            edge = pal.border_strong if chosen and self.focused else ground
            rounded_rect(canvas, 0, 0, width - 1, height - 1, 8, fill=ground, outline=edge)
        middle = height / 2
        small = kit.px(12)

        x = 10
        if row.lead:
            canvas.create_text(
                x + 16, middle, text=row.lead, anchor="e", fill=pal.faint, font=kit.fm(SIZE_TINY)
            )
            x += 26
        if row.icon:
            kit.draw_tile(canvas, x, middle - 13, 26, row.icon, lit=chosen)
            x += 38

        right = width - 10
        if chosen and row.actions:
            right = self._draw_actions(canvas, row.actions, right, middle, ground or pal.panel)
        else:
            if row.meta:
                canvas.create_text(
                    right, middle, text=row.meta, anchor="e", fill=pal.faint, font=small
                )
                right -= kit.measure(small, row.meta) + 12
            if row.keys:
                right = draw_keys(canvas, row.keys, right, middle, pal, kit.px(11), kit.measure)
                right -= 10
            if row.when:
                canvas.create_text(
                    right, middle, text=row.when, anchor="e", fill=pal.faint, font=small
                )
                right -= kit.measure(small, row.when) + 17
                icons.paint(canvas, "clock", right, middle - 6, 12, pal.faint)
                right -= 10
            for tag in reversed(row.tags):
                tag_width = kit.measure(kit.px(11), tag) + 12
                rounded_rect(
                    canvas, right - tag_width, middle - 9, right, middle + 9, 4, fill=pal.keycap
                )
                canvas.create_text(
                    right - tag_width / 2, middle, text=tag, fill=pal.muted, font=kit.px(11)
                )
                right -= tag_width + 6

        title_font = kit.semi(13)
        note_room = kit.measure(small, row.note) + 10 if row.note else 0
        room = right - x - 8 - (14 if row.dot else 0) - note_room
        title = elide_text(kit.measure, row.title, title_font, room)
        title_y = middle - 8 if row.detail else middle
        ink = pal.faint if row.dimmed else pal.fg
        canvas.create_text(x, title_y, text=title, anchor="w", fill=ink, font=title_font)
        after = x + kit.measure(title_font, title) + 8
        if row.dot:
            canvas.create_oval(
                after, title_y - 3, after + 6, title_y + 3, fill=pal.highlight, outline=""
            )
            after += 14
        if row.note:
            canvas.create_text(
                after, title_y, text=row.note, anchor="w", fill=pal.faint, font=small
            )
        if row.detail:
            detail_font = kit.fm(SIZE_TINY) if self.mono_detail else small
            detail = elide_text(kit.measure, row.detail, detail_font, right - x - 8)
            canvas.create_text(
                x, middle + 9, text=detail, anchor="w",
                fill=pal.faint if row.dimmed else pal.muted, font=detail_font,
            )  # fmt: skip

    def _draw_actions(
        self,
        canvas: tk.Canvas,
        actions: Sequence[RowAction],
        right: float,
        middle: float,
        ground: str,
    ) -> float:
        """The selected row's buttons, right to left; returns the space left."""
        kit, pal = self.kit, self.pal
        for number, action in enumerate(reversed(list(actions))):
            font = kit.semi(12) if action.kind == "primary" else kit.px(12)
            label_width = kit.measure(font, action.label) if action.label else 0
            width = 28 if not action.label else label_width + 22 + (20 if action.icon else 0)
            left = right - width
            tag = f"action{number}"
            if action.kind == "primary":
                fill, ink = pal.accent, pal.on_accent
            else:
                fill, ink = ground, pal.danger if action.kind == "danger" else pal.muted
            # Filled even when it matches the row, so the whole button takes the click.
            rounded_rect(canvas, left, middle - 14, right, middle + 14, 6, fill=fill, tags=tag)
            x = left + (11 if action.label else 7)
            if action.icon:
                icons.paint(canvas, action.icon, x, middle - 7, 14, ink, tags=tag)
                x += 20
            if action.label:
                canvas.create_text(
                    x, middle, text=action.label, anchor="w", fill=ink, font=font, tags=tag
                )
            canvas.tag_bind(tag, "<ButtonRelease-1>", lambda _e, a=action: a.command())
            canvas.tag_bind(tag, "<Enter>", lambda _e: canvas.configure(cursor="hand2"))
            canvas.tag_bind(tag, "<Leave>", lambda _e: canvas.configure(cursor=""))
            right = left - 4
        return right - 8

    # ── behaviour ────────────────────────────────────────────────────────
    def _bind_wheel(self, widget: tk.Misc) -> None:
        def wheel(event: tk.Event) -> str:
            if self.bar.first > 0 or self.bar.last < 1:
                self.canvas.yview_scroll(wheel_steps(event), "units")
            return "break"  # keep an enclosing scroll area still

        for sequence in WHEEL_EVENTS:
            widget.bind(sequence, wheel)

    def _select(self, index: int, notify: bool) -> None:
        previous, self.selected = self.selected, index
        self._paint(previous)
        self._paint(index)
        self.see(index)
        if notify and self.on_select is not None and previous != index:
            self.on_select(index)

    def _hover(self, index: int) -> None:
        previous, self.hovered = self.hovered, index
        if previous != index:
            self._paint(previous)
            self._paint(index)

    def _unhover(self, index: int) -> None:
        if self.hovered == index:
            self.hovered = None
            self._paint(index)

    def _click(self, index: int) -> None:
        self.canvas.focus_set()
        self._select(index, notify=True)

    def _activate(self, index: int | None = None) -> str:
        if index is not None:
            self._select(index, notify=True)
        if self.selected is not None and self.on_activate is not None:
            self.on_activate(self.selected)
        return "break"

    def _focus(self, on: bool) -> None:
        self.focused = on
        self._paint(self.selected)

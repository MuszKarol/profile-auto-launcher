"""The manager window: everything the CLI can do, with a mouse.

Five pages: **Launch** (run a profile or one app by name), **Profiles**
(create, edit, record, validate), **Sync** (git and rsync), **Activity** (run
history, step timings and the log) and **Settings** (every option, the
credential store and the paths). The options people change often are open on
the Settings page; logging, sync targets, secrets, hotkeys and files fold
under "More", so the page shows a dozen controls instead of thirty.

Long-running actions (running a profile, syncing, recording) happen on a
worker thread and stream into the output pane at the bottom, which opens by
itself when there is something to read. Tk is single-threaded, so workers
only ever push text onto a queue that the UI thread drains.
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from collections.abc import Callable
from typing import Any

from launcher import icons, ui
from launcher import panel_model as model
from launcher.panel_model import SECTIONS
from launcher.ui import Kit, ListRow, RowAction

# One icon per navigation entry. Page headers carry none: the entry beside
# them already shows it.
NAV_ICONS = {
    "Launch": "play",
    "Profiles": "layers",
    "Sync": "sync",
    "Activity": "activity",
    "Settings": "sliders",
}

# Settings groups shown open, and the column each sits in. The others fold
# under "More".
OPEN_GROUPS = {"Appearance": 0, "Behaviour": 1}
FOLD_ICONS = {"Logging and history": "file", "Sync": "sync"}


def _keys(combo: str) -> tuple[str, ...]:
    """'<ctrl>+<alt>+d' → ('Ctrl', 'Alt', 'D'), one key cap each."""
    return tuple(part for part in ui.pretty_keys(combo).split("+") if part) if combo else ()


def _steps_text(count: int) -> str:
    return f"{count} step" if count == 1 else f"{count} steps"


class _Panel:
    def __init__(self, parent: tk.Misc | None = None) -> None:
        self.kit = Kit()
        self.pal = self.kit.pal
        self.font = self.kit.font
        self.mono = self.kit.mono
        self.m = self.kit.m
        self.messages: queue.Queue[str] = queue.Queue()
        self.finished: queue.Queue[tuple[str, str, Callable[[], None] | None]] = queue.Queue()
        self.widgets: dict[str, tuple[Any, model.Field]] = {}
        self.section = SECTIONS[0]
        self.busy = False

        self.parent = parent
        self.root = ui.new_window(parent)
        self.kit.chrome(self.root, "Profile Auto Launcher")
        self.root.geometry("1040x720")
        self.root.minsize(880, 600)

        self._build()
        self._show(self.section)
        self.root.after(80, self._drain)

    # ── chrome ───────────────────────────────────────────────────────────
    def _build(self) -> None:
        kit, pal = self.kit, self.pal
        shell = kit.frame(self.root)
        shell.pack(fill="both", expand=True)

        nav = tk.Frame(shell, bg=pal.panel, width=200, padx=10, pady=14)
        nav.pack(side="left", fill="y")
        nav.pack_propagate(False)
        tk.Frame(shell, bg=pal.border, width=1).pack(side="left", fill="y")

        brand = tk.Frame(nav, bg=pal.panel, padx=6)
        brand.pack(fill="x", pady=(0, 18))
        mark = tk.Canvas(
            brand, width=26, height=26, bg=pal.panel, highlightthickness=0, borderwidth=0
        )
        kit.draw_tile(mark, 0, 0, 26, "terminal", ink=pal.fg)
        mark.pack(side="left", padx=(0, 10))
        tk.Label(brand, text="palaunch", bg=pal.panel, fg=pal.fg, font=kit.semi(14)).pack(
            side="left"
        )

        self.nav_buttons: dict[str, tk.Canvas] = {}
        for name in SECTIONS:
            item = self._nav_item(nav, name, NAV_ICONS.get(name, ""), lambda n=name: self._show(n))
            item.pack(fill="x", pady=(0, 2))
            self.nav_buttons[name] = item
        launcher = self._nav_item(
            nav, "Launcher", "search", self._open_launcher, keys=_keys(model.settings.load().hotkey)
        )
        launcher.pack(side="bottom", fill="x")

        main = kit.frame(shell)
        main.pack(side="left", fill="both", expand=True)

        # Bottom-anchored chrome is packed first: whatever is packed last gets
        # squeezed off the window when a page is taller than the frame.
        bar = tk.Frame(main, bg=pal.bg, height=40)
        bar.pack(fill="x", side="bottom")
        bar.pack_propagate(False)
        self.status = tk.Label(
            bar, text="Ready", bg=pal.bg, fg=pal.muted, font=kit.px(12), anchor="w"
        )
        self.status.pack(side="left", fill="x", expand=True, padx=(28, 0))
        self.console_toggle = kit.button(
            bar, "Output", self._toggle_console, kind="quiet", icon="chevron-up", pack=False
        )
        self.console_toggle.pack(side="right", padx=(0, 14))
        self.console_clear = kit.button(bar, "Clear", self._clear_console, kind="quiet", pack=False)
        tk.Frame(main, bg=pal.border, height=1).pack(fill="x", side="bottom")

        # The output pane opens by itself when something is written to it, and
        # otherwise stays out of the way of the page above.
        self.console_box = kit.frame(main, padx=28, pady=12)
        self.console = kit.textbox(self.console_box, height=7)
        self.console.pack(fill="both", expand=True)
        self.console_open = False

        self.content = tk.Frame(main, bg=pal.bg, padx=28, pady=24)
        self.content.pack(side="top", fill="both", expand=True)

    def _nav_item(
        self,
        parent: tk.Misc,
        text: str,
        icon: str,
        command: Callable[[], None],
        keys: tuple[str, ...] = (),
    ) -> tk.Canvas:
        """One navigation entry, drawn: a rounded highlight when selected or
        under the pointer, and the selected entry's icon in the highlight."""
        kit, pal = self.kit, self.pal
        item = tk.Canvas(
            parent, height=32, bg=pal.panel, highlightthickness=0, borderwidth=0, cursor="hand2"
        )
        item.state = {"selected": False, "hover": False}  # type: ignore[attr-defined]

        def paint(_event: tk.Event | None = None) -> None:
            item.delete("all")
            width = item.winfo_width()
            if width <= 1:
                return
            selected, hover = item.state["selected"], item.state["hover"]  # type: ignore[attr-defined]
            if selected or hover:
                ground = pal.panel_selected if selected else pal.panel_hover
                ui.rounded_rect(item, 0, 0, width - 1, 31, 6, fill=ground)
            ink = pal.fg if selected or hover else pal.muted
            icons.paint(item, icon, 10, 8, 16, pal.highlight if selected else ink)
            item.create_text(36, 16, text=text, anchor="w", fill=ink, font=kit.px(13))
            if keys:
                ui.draw_keys(item, keys, width - 8, 16, pal, kit.px(11), kit.measure)

        def hover(on: bool) -> None:
            item.state["hover"] = on  # type: ignore[attr-defined]
            paint()

        item.paint = paint  # type: ignore[attr-defined]
        item.bind("<Configure>", paint)
        item.bind("<Enter>", lambda _e: hover(True))
        item.bind("<Leave>", lambda _e: hover(False))
        item.bind("<Button-1>", lambda _e: command())
        return item

    def _toggle_console(self, show: bool | None = None) -> None:
        show = not self.console_open if show is None else show
        if show == self.console_open:
            return
        self.console_open = show
        if show:
            self.console_box.pack(fill="x", side="bottom", before=self.content)
            self.console_clear.pack(side="right", padx=(0, 4))
        else:
            self.console_box.pack_forget()
            self.console_clear.pack_forget()
        caption = self.console_toggle.caption  # type: ignore[attr-defined]
        caption.configure(text="Hide output" if show else "Output")

    def _clear_console(self) -> None:
        self.console.configure(state="normal")
        self.console.delete("1.0", "end")
        self.console.configure(state="disabled")

    def _show(self, name: str) -> None:
        self.section = name
        for key, item in self.nav_buttons.items():
            item.state["selected"] = key == name  # type: ignore[attr-defined]
            item.paint()  # type: ignore[attr-defined]
        for child in self.content.winfo_children():
            child.destroy()
        for sequence in ui.WHEEL_EVENTS:
            self.root.unbind_all(sequence)
        self.widgets.clear()
        {
            "Launch": self._build_launch,
            "Profiles": self._build_profiles,
            "Sync": self._build_sync,
            "Activity": self._build_activity,
            "Settings": self._build_settings,
        }[name]()

    def _open_launcher(self) -> None:
        """Open the launcher as a child of this window, so the process keeps
        the one Tk root it already has."""
        from launcher.config import discover_profiles
        from launcher.hud import pick_and_run

        pick_and_run(discover_profiles(), parent=self.root)

    def _popup(self, entries: list[tuple[str, Callable[[], None]]]) -> None:
        """A small menu at the pointer: the actions a row has no room for."""
        pal = self.pal
        menu = tk.Menu(
            self.root,
            tearoff=0,
            bg=pal.elevated,
            fg=pal.fg,
            activebackground=pal.panel_selected,
            activeforeground=pal.fg,
            font=self.kit.px(12),
            relief="flat",
            borderwidth=1,
            activeborderwidth=0,
        )
        for label, command in entries:
            menu.add_command(label=label, command=command)
        try:
            menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())
        finally:
            menu.grab_release()

    # ── console / worker plumbing ────────────────────────────────────────
    def log(self, message: str) -> None:
        """Append to the console. Safe to call from a worker thread."""
        self.messages.put(message)

    def _drain(self) -> None:
        if not self.root.winfo_exists():
            return
        wrote = False
        while True:
            try:
                message = self.messages.get_nowait()
            except queue.Empty:
                break
            self.console.configure(state="normal")
            self.console.insert("end", message.rstrip() + "\n")
            self.console.configure(state="disabled")
            wrote = True
        if wrote:
            self._toggle_console(True)
            self.console.see("end")
        while True:
            try:
                text, colour, then = self.finished.get_nowait()
            except queue.Empty:
                break
            self._finish(text, colour, then)
        self.root.after(80, self._drain)

    def _set_status(self, text: str, colour: str | None = None) -> None:
        self.status.configure(text=text, fg=colour or self.pal.muted)

    def _work(
        self, label: str, job: Callable[[], Any], then: Callable[[], None] | None = None
    ) -> None:
        """Run `job` off the UI thread, reporting whatever it returns.

        The worker never touches a widget: it pushes text and a completion
        record onto queues that `_drain` empties on the UI thread. Calling into
        Tk from another thread is what makes long-running GUI code crash.
        """
        if self.busy:
            self.log("Another action is still running.")
            return
        self.busy = True
        self._set_status(f"{label}…", self.pal.fg)

        def worker() -> None:
            try:
                result = job()
            except Exception as exc:  # surfaced, never a traceback in the user's face
                self.log(f"FAILED  {label}: {exc}")
                self.finished.put((f"{label} failed", self.pal.danger, then))
                return
            if result:
                for line in str(result).splitlines():
                    self.log(line)
            self.finished.put((f"{label} finished", self.pal.ok, then))

        threading.Thread(target=worker, daemon=True, name="pal-panel").start()

    def _finish(self, text: str, colour: str, then: Callable[[], None] | None) -> None:
        self.busy = False
        self._set_status(text, colour)
        if then is not None and self.root.winfo_exists():
            then()

    # ── Launch ───────────────────────────────────────────────────────────
    def _build_launch(self) -> None:
        kit, pal = self.kit, self.pal
        actions = kit.heading(self.content, "Launch")
        kit.button(
            actions,
            "",
            self._refresh_apps,
            kind="quiet",
            icon="refresh",
            tip="Scan for installed applications again",
            padx=0,
        )

        search = kit.frame(self.content)
        search.pack(fill="x")
        kit.button(
            search,
            "Launch",
            self._launch_selected,
            kind="primary",
            icon="run",
            side="right",
            padx=(8, 0),
        )
        kit.button(
            search, "Dry run", lambda: self._launch_selected(dry=True), side="right", padx=(8, 0)
        )
        self.launch_query = kit.search_field(search, "Search profiles and apps")
        self.launch_query.field.pack(side="left", fill="x", expand=True)  # type: ignore[attr-defined]
        self.launch_query.bind("<KeyRelease>", self._on_launch_key)
        self.launch_query.bind("<Return>", lambda _e: self._launch_selected())
        self.launch_query.bind("<Down>", lambda _e: self.launch_list.move(1))
        self.launch_query.bind("<Up>", lambda _e: self.launch_list.move(-1))
        self.launch_query.focus_set()

        running = kit.card(self.content, pad=10)
        running.pack(fill="x", side="bottom", pady=(12, 0))
        row = running.inner  # type: ignore[attr-defined]
        self.running_dot = tk.Canvas(
            row, width=8, height=8, bg=pal.panel, highlightthickness=0, borderwidth=0
        )
        self.running_dot.pack(side="left", padx=(4, 10))
        self.running_label = tk.Label(row, text="", bg=pal.panel, fg=pal.fg, font=kit.semi(13))
        self.running_label.pack(side="left")
        self.running_count = tk.Label(row, text="", bg=pal.panel, fg=pal.faint, font=kit.px(12))
        self.running_count.pack(side="left", padx=(8, 0))
        kit.button(
            row,
            "Stop",
            self._stop_launch_selection,
            kind="danger",
            icon="stop",
            side="right",
            padx=0,
        )
        kit.button(row, "Stop all", self._stop_everything, kind="quiet", side="right", padx=(0, 4))

        self.launch_list = kit.rows(
            self.content,
            empty="Nothing matches. Try part of a profile or application name.",
            on_activate=lambda _i: self._launch_selected(),
        )
        self.launch_list.pack(fill="both", expand=True, pady=(12, 0))
        self._refresh_launch()

    def _on_launch_key(self, event: tk.Event) -> None:
        if event.keysym not in ("Up", "Down", "Return", "Escape"):
            self._refresh_launch()

    def _refresh_launch(self) -> None:
        query = self.launch_query.var.get().strip()
        self.launch_rows = model.launch_rows(query)
        self.launch_list.set_rows(
            [
                ListRow(
                    title=row["name"],
                    icon=row.get("icon", ""),
                    keys=_keys(row.get("hotkey", "")),
                    when=row.get("when", ""),
                    dot=bool(row.get("running")),
                    meta="App" if row["kind"] == "app" else "",
                )
                for row in self.launch_rows
            ]
        )
        self._refresh_running()

    def _refresh_running(self) -> None:
        from launcher import procs

        try:
            active = procs.active_profiles()
        except Exception:
            active = {}
        pal = self.pal
        names = sorted(active)
        count = sum(len(running) for running in active.values())
        self.running_dot.delete("all")
        self.running_dot.create_oval(
            1, 1, 7, 7, fill=pal.highlight if names else pal.border_strong, outline=""
        )
        if names:
            self.running_label.configure(text=", ".join(names), fg=pal.fg, font=self.kit.semi(13))
            self.running_count.configure(
                text=f"{count} process" if count == 1 else f"{count} processes"
            )
        else:
            self.running_label.configure(text="Nothing running", fg=pal.muted, font=self.kit.px(13))
            self.running_count.configure(text="")

    def _refresh_apps(self) -> None:
        def job() -> str:
            from launcher import apps

            return f"indexed {len(apps.index(refresh=True))} applications"

        self._work("Refresh applications", job, self._refresh_launch)

    def _selected_launch(self) -> dict[str, Any] | None:
        selection = self.launch_list.curselection()
        if not selection or not self.launch_rows:
            self._set_status("Nothing selected.", self.pal.warn)
            return None
        return self.launch_rows[selection[0]]

    def _launch_selected(self, dry: bool = False) -> None:
        row = self._selected_launch()
        if row is None:
            return
        if row["kind"] == "profile":
            self._run_profile(row["name"], dry=dry, then=self._refresh_launch)
            return
        name = row["name"]

        def job() -> str:
            from launcher import apps

            return apps.launch(name)

        self._work(f"Launch {name}", job, self._refresh_launch)

    def _stop_launch_selection(self) -> None:
        row = self._selected_launch()
        if row is None:
            return
        if row["kind"] == "profile":
            self._stop_profile(row["name"], then=self._refresh_launch)
            return

        def job() -> str:
            from launcher import apps

            closed, survived = apps.stop_all()
            return f"{closed} app(s) closed, {survived} survived"

        self._work("Stop launched apps", job, self._refresh_launch)

    def _stop_everything(self) -> None:
        def job() -> str:
            from launcher import procs
            from launcher.config import find_profile
            from launcher.executor import stop_profile

            closed = 0
            for name in list(procs.active_profiles()):
                profile = find_profile(name)
                if profile is None:
                    stopped, _ = procs.stop_profile(name)
                else:
                    _results, stopped, _stubborn = stop_profile(profile)
                closed += stopped
                self.log(f"stopped {name}")
            return f"{closed} process(es) closed"

        self._work("Stop everything", job, self._refresh_launch)

    # ── Profiles ─────────────────────────────────────────────────────────
    def _build_profiles(self) -> None:
        kit = self.kit
        actions = kit.heading(self.content, "Profiles")
        kit.button(
            actions,
            "New profile",
            self._new_profile,
            kind="primary",
            icon="plus",
            side="right",
            padx=0,
        )
        kit.button(
            actions, "Record", self._record_profile, icon="record", side="right", padx=(0, 8)
        )
        for icon, tip, command, gap in (
            ("refresh", "Reload profiles", self._refresh_profiles, 12),
            ("folder", "Open the profiles folder", self._open_profiles_dir, 2),
            ("check", "Validate every profile file", self._validate_all, 2),
        ):
            kit.button(
                actions, "", command, kind="quiet", icon=icon, tip=tip, side="right", padx=(0, gap)
            )

        self.profile_list = kit.rows(
            self.content,
            empty="No profiles yet. Create one with New profile.",
            on_activate=lambda _i: self._edit_selected(),
        )
        self.profile_list.pack(fill="both", expand=True)
        self._refresh_profiles()

    def _profile_actions(self) -> tuple[RowAction, ...]:
        """The buttons the selected profile row carries."""
        return (
            RowAction(self._edit_selected, icon="edit"),
            RowAction(self._stop_selected, icon="stop", kind="danger"),
            RowAction(self._more_for_selected, icon="dots"),
            RowAction(
                lambda: self._run_selected(dry=False), label="Run", icon="run", kind="primary"
            ),
        )

    def _more_for_selected(self) -> None:
        self._popup(
            [
                ("Dry run", lambda: self._run_selected(dry=True)),
                ("Switch to", self._switch_selected),
            ]
        )

    def _refresh_profiles(self) -> None:
        self.profile_rows = model.profile_rows()
        actions = self._profile_actions()
        self.profile_list.set_rows(
            [
                ListRow(
                    title=row["name"],
                    icon=row.get("glyph", "layers"),
                    keys=_keys(row["hotkey"]),
                    when=row.get("when", ""),
                    dot=bool(row["running"]),
                    note="Default" if row["default"] else "",
                    meta=_steps_text(row["steps"]),
                    actions=actions,
                )
                for row in self.profile_rows
            ]
        )

    def _selected_profile(self) -> dict[str, Any] | None:
        selection = self.profile_list.curselection()
        if not selection or not self.profile_rows:
            self._set_status("Select a profile first.", self.pal.warn)
            return None
        return self.profile_rows[selection[0]]

    def _run_profile(self, name: str, dry: bool, then: Callable[[], None] | None = None) -> None:
        def job() -> str:
            from launcher.config import find_profile
            from launcher.executor import dry_run_profile, format_result, run_profile

            profile = find_profile(name)
            if profile is None:
                raise RuntimeError(f"profile '{name}' disappeared")
            if dry:
                for result in dry_run_profile(profile):
                    self.log(format_result(result))
                return ""
            results = run_profile(profile, on_result=lambda r: self.log(format_result(r)))
            failed = sum(1 for r in results if r.counts_as_failure)
            return f"{len(results) - failed} ok, {failed} failed"

        self._work(f"{'Dry run' if dry else 'Run'} {name}", job, then or self._refresh_profiles)

    def _run_selected(self, dry: bool) -> None:
        row = self._selected_profile()
        if row is not None:
            self._run_profile(row["name"], dry=dry)

    def _stop_profile(self, name: str, then: Callable[[], None] | None = None) -> None:
        if model.settings.load().confirm_stop:
            from tkinter import messagebox

            if not messagebox.askyesno("Stop profile", f"Stop {name}?", parent=self.root):
                return

        def job() -> str:
            from launcher import procs
            from launcher.config import find_profile
            from launcher.executor import format_result, stop_profile

            profile = find_profile(name)
            if profile is None:
                stopped, stubborn = procs.stop_profile(name)
            else:
                _results, stopped, stubborn = stop_profile(
                    profile, on_result=lambda r: self.log(format_result(r))
                )
            return f"{stopped} process(es) closed, {stubborn} survived"

        self._work(f"Stop {name}", job, then or self._refresh_profiles)

    def _stop_selected(self) -> None:
        row = self._selected_profile()
        if row is not None:
            self._stop_profile(row["name"])

    def _switch_selected(self) -> None:
        row = self._selected_profile()
        if row is None:
            return
        name = row["name"]

        def job() -> str:
            from launcher import procs
            from launcher.config import find_profile
            from launcher.executor import format_result, run_profile, stop_profile

            for other in list(procs.active_profiles()):
                if other.lower() == name.lower():
                    continue
                running = find_profile(other)
                if running is None:
                    procs.stop_profile(other)
                else:
                    stop_profile(running)
                self.log(f"stopped {other}")
            profile = find_profile(name)
            if profile is None:
                raise RuntimeError(f"profile '{name}' disappeared")
            results = run_profile(profile, on_result=lambda r: self.log(format_result(r)))
            failed = sum(1 for r in results if r.counts_as_failure)
            return f"{len(results) - failed} ok, {failed} failed"

        self._work(f"Switch to {name}", job, self._refresh_profiles)

    def _new_profile(self) -> None:
        from launcher.editor import new_profile_dialog

        path = new_profile_dialog(self.root)
        if path is None:
            return
        self.log(f"created {path}")
        self._refresh_profiles()

    def _edit_selected(self) -> None:
        row = self._selected_profile()
        if row is None or not row["path"]:
            return
        from pathlib import Path

        from launcher.editor import open_editor

        open_editor(Path(row["path"]), parent=self.root)
        self._refresh_profiles()

    def _record_profile(self) -> None:
        from tkinter import simpledialog

        name = simpledialog.askstring(
            "Record a profile", "Name for the new profile:", parent=self.root
        )
        if not name:
            return
        seconds = simpledialog.askinteger(
            "Record a profile",
            "Record for how many seconds?",
            parent=self.root,
            initialvalue=120,
            minvalue=5,
            maxvalue=3600,
        )
        if not seconds:
            return

        def job() -> str:
            from launcher import record
            from launcher.config import profiles_dir

            self.log(f"recording for {seconds}s: open the apps you want in '{name}'")
            candidates = record.observe(
                duration=float(seconds),
                on_tick=lambda remaining, found: None,
            )
            for candidate in candidates:
                self.log(f"  + {candidate.name} ({candidate.exe})")
            path = profiles_dir() / f"{name.lower().replace(' ', '-')}.yaml"
            record.write_profile(name, candidates, path)
            return f"wrote {path}"

        self._work(f"Record {name}", job, self._refresh_profiles)

    def _validate_all(self) -> None:
        def job() -> str:
            from launcher.config import load_profile, profile_files

            paths = profile_files()
            if not paths:
                return "no profile files found"
            errors = 0
            for path in paths:
                try:
                    profile = load_profile(path)
                except Exception as exc:
                    errors += 1
                    self.log(f"  invalid  {path.name}: {exc}")
                    continue
                self.log(f"  valid    {path.name}: '{profile.name}', {len(profile.steps)} steps")
            return f"{len(paths) - errors}/{len(paths)} profiles valid"

        self._work("Validate profiles", job)

    def _open_profiles_dir(self) -> None:
        from launcher.config import profiles_dir

        self._work("Open profiles folder", lambda: model.open_path(profiles_dir()))

    # ── Sync ─────────────────────────────────────────────────────────────
    def _build_sync(self) -> None:
        kit, pal = self.kit, self.pal
        kit.heading(self.content, "Sync")
        stored = model.settings.load()

        cards = kit.frame(self.content)
        cards.pack(fill="x")
        cards.columnconfigure((0, 1), weight=1, uniform="card")
        cards.rowconfigure(0, weight=1)

        git_card = kit.card(cards, pad=18)
        git_card.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        git = git_card.inner  # type: ignore[attr-defined]
        kit.card_title(git, "Git")
        self.sync_remote = self._stacked_entry(
            git, "Remote", stored.sync_remote, "git@github.com:you/profiles.git"
        )
        self.sync_message = self._stacked_entry(git, "Commit message", "", "Update profiles")
        self.sync_push = self._switch_row(git, "Push after commit", True)
        git_buttons = tk.Frame(git, bg=pal.panel)
        git_buttons.pack(fill="x", side="bottom", pady=(16, 0))
        kit.button(git_buttons, "Sync now", self._sync_now, kind="primary", icon="sync")
        kit.button(git_buttons, "Initialise", self._sync_init)

        mirror_card = kit.card(cards, pad=18)
        mirror_card.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        mirror = mirror_card.inner  # type: ignore[attr-defined]
        kit.card_title(mirror, "Mirror")
        self.mirror_target = self._stacked_entry(
            mirror, "Target", stored.sync_mirror, "/media/usb/profiles"
        )
        self.mirror_delete = self._switch_row(mirror, "Delete extra files", True)
        self.mirror_dry = self._switch_row(mirror, "Dry run", False)
        mirror_buttons = tk.Frame(mirror, bg=pal.panel)
        mirror_buttons.pack(fill="x", side="bottom", pady=(16, 0))
        kit.button(
            mirror_buttons, "Push", lambda: self._mirror(pull=False), kind="primary", icon="upload"
        )
        kit.button(mirror_buttons, "Pull", lambda: self._mirror(pull=True), icon="download")
        kit.button(
            mirror_buttons,
            "",
            self._remember_mirror,
            kind="quiet",
            icon="bookmark",
            tip="Remember this target",
            side="right",
            padx=0,
        )

        status = kit.card(self.content, pad=14)
        status.pack(fill="both", expand=True, pady=(14, 0))
        head = tk.Frame(status.inner, bg=pal.panel)  # type: ignore[attr-defined]
        head.pack(fill="x")
        tk.Label(head, text="Status", bg=pal.panel, fg=pal.fg, font=kit.semi(14)).pack(side="left")
        kit.button(
            head,
            "",
            self._sync_status,
            kind="quiet",
            icon="refresh",
            tip="Check again",
            side="right",
            padx=0,
        )
        self.sync_output = kit.textbox(status.inner, height=6)  # type: ignore[attr-defined]
        self.sync_output.configure(highlightthickness=0, padx=2)
        self.sync_output.pack(fill="both", expand=True, pady=(8, 0))
        self._sync_status()

    def _stacked_entry(
        self, parent: tk.Widget, label: str, value: str, placeholder: str = ""
    ) -> tk.Entry:
        """A label over a full-width field: the shape that fits a narrow card."""
        tk.Label(
            parent,
            text=label,
            bg=ui.ground_of(parent),
            fg=self.pal.muted,
            font=self.kit.px(12),
            anchor="w",
        ).pack(fill="x", pady=(0, 6))
        entry = self.kit.entry(parent, value, width=10, placeholder=placeholder)
        entry.pack(fill="x", pady=(0, 14))
        return entry

    def _switch_row(self, parent: tk.Widget, label: str, value: bool) -> tk.Frame:
        """A line with its name at the left and a switch at the right."""
        ground = ui.ground_of(parent)
        row = tk.Frame(parent, bg=ground)
        row.pack(fill="x", pady=3)
        tk.Label(row, text=label, bg=ground, fg=self.pal.fg, font=self.kit.px(13)).pack(side="left")
        switch = self.kit.checkbox(row, value=value, bg=ground)
        switch.pack(side="right")
        return switch

    def _sync_init(self) -> None:
        remote = self.sync_remote.var.get().strip()

        def job() -> str:
            from launcher import sync

            directory = sync.init(remote)
            if remote:
                model.settings.save({"sync_remote": remote})
            return f"initialised {directory}" + (f" -> {remote}" if remote else "")

        self._work("Initialise sync repo", job, self._sync_status)

    def _sync_status(self) -> None:
        from launcher import sync

        try:
            text = sync.status()
        except sync.SyncError as exc:
            text = str(exc)
        self.kit.fill(self.sync_output, text.splitlines())

    def _sync_now(self) -> None:
        message = self.sync_message.var.get().strip()
        push = bool(self.sync_push.var.get())

        def job() -> str:
            from launcher import sync

            return sync.sync(message=message, push=push)

        self._work("Sync profiles", job, self._sync_status)

    def _mirror(self, pull: bool) -> None:
        target = self.mirror_target.var.get().strip()
        delete = bool(self.mirror_delete.var.get())
        dry_run = bool(self.mirror_dry.var.get())

        def job() -> str:
            from launcher import sync

            return sync.mirror(target, pull=pull, delete=delete, dry_run=dry_run)

        self._work("Pull mirror" if pull else "Push mirror", job)

    def _remember_mirror(self) -> None:
        target = self.mirror_target.var.get().strip()
        model.settings.save({"sync_mirror": target})
        self._set_status(
            f"Mirror target saved: {target}" if target else "Mirror target cleared", self.pal.ok
        )

    # ── Activity ─────────────────────────────────────────────────────────
    def _build_activity(self) -> None:
        kit, pal = self.kit, self.pal
        actions = kit.heading(self.content, "Activity")
        kit.button(
            actions, "Clear history", self._clear_history, kind="quiet", side="right", padx=0
        )
        kit.button(
            actions,
            "",
            self._open_log_dir,
            kind="quiet",
            icon="folder",
            tip="Open the log folder",
            side="right",
            padx=(0, 4),
        )

        controls = kit.frame(self.content)
        controls.pack(fill="x", pady=(0, 12))
        self.activity_view = tk.StringVar(value="runs")
        kit.segmented(
            controls,
            (("Runs", "runs"), ("Step timings", "stats"), ("Log", "log")),
            self.activity_view,
            self._refresh_activity,
        ).pack(side="left")
        kit.button(
            controls,
            "",
            self._refresh_activity,
            kind="quiet",
            icon="refresh",
            tip="Refresh",
            side="right",
            padx=0,
        )
        self.activity_limit = kit.choice(
            controls, "30", ("10", "30", "100", "300"), lambda _v: self._refresh_activity(), width=4
        )
        self.activity_limit.pack(side="right", padx=(0, 8))
        tk.Label(controls, text="Last", bg=pal.bg, fg=pal.muted, font=kit.px(12)).pack(
            side="right", padx=(0, 8)
        )

        card = kit.card(self.content, pad=10)
        card.pack(fill="both", expand=True)
        self.activity_output = kit.textbox(card.inner, height=20)  # type: ignore[attr-defined]
        self.activity_output.configure(highlightthickness=0)
        self.activity_output.pack(fill="both", expand=True)
        self._refresh_activity()

    def _refresh_activity(self) -> None:
        try:
            limit = max(1, int(self.activity_limit.var.get()))  # type: ignore[attr-defined]
        except ValueError:
            limit = 30
        output = self.activity_output
        for child in output.winfo_children():
            child.destroy()
        view = self.activity_view.get()
        if view == "runs":
            self._render_runs(limit)
            return
        output.configure(font=self.kit.fm(), tabs=(), spacing1=1, spacing3=1)
        if view == "stats":
            lines, empty = model.stats_rows(limit=limit), "No history yet."
        else:
            from launcher.logging_setup import tail

            lines, empty = tail(limit * 10), "Nothing logged yet."
        self.kit.fill(output, lines, empty)
        output.see("end" if view == "log" else "1.0")

    def _render_runs(self, limit: int) -> None:
        """The run history as a table: a mark, the profile, when, steps, time."""
        kit, pal, output = self.kit, self.pal, self.activity_output
        rows = model.run_rows(limit=limit)
        # Row spacing is the widget's: a line starts with its icon, which
        # carries no tag, so spacing set on a tag would not apply.
        output.configure(
            state="normal",
            font=kit.px(13),
            tabs=("34", "280", "620", "right", "720", "right"),
            spacing1=7,
            spacing3=7,
        )
        output.delete("1.0", "end")
        output.tag_configure("head", font=kit.semi(11), foreground=pal.faint)
        output.tag_configure("quiet", foreground=pal.muted)
        if not rows:
            output.insert("end", "No history yet. Run a profile first.", ("quiet",))
            output.configure(state="disabled")
            return
        output.insert("end", "\tProfile\tWhen\tSteps\tTime\n", ("head",))
        for row in rows:
            mark = tk.Canvas(
                output, width=14, height=14, bg=pal.panel, highlightthickness=0, borderwidth=0
            )
            if row["kind"] != "run":
                icons.paint(mark, "stop", 0, 0, 14, pal.faint)
            elif row["failed"]:
                icons.paint(mark, "close", 0, 0, 14, pal.danger)
            else:
                icons.paint(mark, "check", 0, 0, 14, pal.faint)
            output.window_create("end", window=mark, padx=2, align="center")
            name = row["profile"] + (f"  {row['kind']}" if row["kind"] != "run" else "")
            output.insert(
                "end",
                f"\t{name}",
                ("row",),
                f"\t{row['when']}\t{row['steps']}\t{row['time']}\n",
                ("row", "quiet"),
            )
        output.configure(state="disabled")
        output.see("1.0")

    def _clear_history(self) -> None:
        from tkinter import messagebox

        if not messagebox.askyesno("Clear history", "Delete the run history?", parent=self.root):
            return
        from launcher.state import clear_history

        clear_history()
        self.log("history cleared")
        self._refresh_activity()

    def _open_log_dir(self) -> None:
        from launcher.logging_setup import log_dir

        log_dir().mkdir(parents=True, exist_ok=True)
        self._work("Open log folder", lambda: model.open_path(log_dir()))

    # ── Settings ─────────────────────────────────────────────────────────
    def _build_settings(self) -> None:
        kit, pal = self.kit, self.pal
        actions = kit.heading(self.content, "Settings")
        kit.button(actions, "Save", self._save_settings, kind="primary", side="right", padx=0)
        kit.button(
            actions,
            "Restore defaults",
            self._restore_defaults,
            kind="quiet",
            side="right",
            padx=(0, 4),
        )
        kit.button(
            actions,
            "",
            lambda: self._show("Settings"),
            kind="quiet",
            icon="refresh",
            tip="Reload from settings.yaml",
            side="right",
            padx=(0, 4),
        )
        overridden = model.env_overrides()
        values = model.current_values()

        form = kit.scrollable(self.content, self.root)
        columns = tk.Frame(form, bg=pal.bg)
        columns.pack(fill="x")
        columns.columnconfigure((0, 1), weight=1, uniform="column")
        sides = []
        for index in (0, 1):
            side = tk.Frame(columns, bg=pal.bg)
            side.grid(row=0, column=index, sticky="new", padx=(0, 9) if index == 0 else (9, 0))
            sides.append(side)

        for group in model.GROUPS:
            if group.title in OPEN_GROUPS:
                side = sides[OPEN_GROUPS[group.title]]
                label = kit.section_label(side, group.title)
                label.pack_configure(pady=(0, 8))
                card = self._settings_card(side)
                self._fill_group(card, group, overridden, values)

        label = kit.section_label(sides[0], "More")
        more = self._settings_card(sides[0])
        first = True
        for group in model.GROUPS:
            if group.title in OPEN_GROUPS:
                continue
            self._fold(
                more,
                group.title,
                FOLD_ICONS.get(group.title, "sliders"),
                lambda body, g=group: self._fill_group(body, g, overridden, values),
                first=first,
            )
            first = False
        self._fold(more, "Secrets", "lock", self._build_secrets)
        self._fold(more, "Hotkeys", "keyboard", self._build_hotkeys)
        self._fold(more, "Files and folders", "folder", self._build_paths)
        self._fold(more, "Install and autostart", "package", None, then=self._open_installer)
        tk.Frame(form, bg=pal.bg, height=self.m.gap).pack(fill="x")

    def _settings_card(self, parent: tk.Widget) -> tk.Frame:
        card = self.kit.card(parent, pad=4)
        card.pack(fill="x")
        return card.inner  # type: ignore[attr-defined]

    def _fill_group(
        self,
        card: tk.Widget,
        group: model.Group,
        overridden: dict[str, str],
        values: dict[str, Any],
    ) -> None:
        for position, field in enumerate(group.fields):
            note = ""
            if field.key in overridden:
                note = f"Set by ${overridden[field.key]}; the file value is ignored while it is."
            row = self._settings_row(card, field.label, note, first=position == 0)
            widget = self._field_widget(row, field, values[field.key])
            widget.grid(row=0, column=1, rowspan=2, sticky="e")
            self.widgets[field.key] = (widget, field)

    def _settings_row(
        self, card: tk.Widget, label: str, note: str = "", first: bool = False
    ) -> tk.Frame:
        """One line of a settings card: the name at the left (with a warning
        under it when the environment overrides it) and the control, gridded
        in by the caller at column 1, at the right."""
        pal = self.pal
        if not first:
            tk.Frame(card, bg=pal.border, height=1).pack(fill="x", padx=10)
        row = tk.Frame(card, bg=pal.panel, padx=10, pady=8)
        row.pack(fill="x")
        row.columnconfigure(0, weight=1)
        tk.Label(row, text=label, bg=pal.panel, fg=pal.fg, font=self.kit.px(13), anchor="w").grid(
            row=0, column=0, sticky="w", padx=(0, 12)
        )
        if note:
            tk.Label(
                row,
                text=note,
                bg=pal.panel,
                fg=pal.warn,
                font=self.kit.px(11),
                anchor="w",
                justify="left",
                wraplength=240,
            ).grid(row=1, column=0, sticky="w", padx=(0, 12), pady=(2, 0))
        return row

    def _field_widget(self, parent: tk.Widget, field: model.Field, value: Any) -> tk.Widget:
        kit = self.kit
        if field.kind == "bool":
            return kit.checkbox(parent, value=bool(value), bg=self.pal.panel)
        if field.kind == "choice" and field.key == "theme":
            variable = tk.StringVar(value=str(value))
            return kit.segmented(
                parent, [(choice.capitalize(), choice) for choice in field.choices], variable
            )
        if field.kind == "choice":
            return kit.choice(parent, str(value), field.choices, width=10)
        entry = kit.entry(
            parent, "" if value is None else str(value), width=8 if field.kind == "int" else 20
        )
        if field.kind == "int":
            entry.configure(justify="right")
        return entry

    def _fold(
        self,
        card: tk.Widget,
        title: str,
        icon: str,
        build: Callable[[tk.Frame], None] | None,
        first: bool = False,
        then: Callable[[], None] | None = None,
    ) -> None:
        """A row that opens to show more settings beneath it, or with `then`,
        a row that opens another window.

        The folded content is built straight away, so every setting has its
        widget (Save and Restore defaults read them all) whether it is shown
        or not.
        """
        kit, pal = self.kit, self.pal
        if not first:
            tk.Frame(card, bg=pal.border, height=1).pack(fill="x", padx=10)
        head = tk.Canvas(
            card, height=42, bg=pal.panel, highlightthickness=0, borderwidth=0, cursor="hand2"
        )
        head.pack(fill="x")
        body = tk.Frame(card, bg=pal.panel)
        if build is not None:
            build(body)
        state = {"open": False, "hover": False}

        def paint(_event: tk.Event | None = None) -> None:
            head.delete("all")
            width = head.winfo_width()
            if width <= 1:
                return
            if state["hover"]:
                ui.rounded_rect(head, 2, 2, width - 3, 40, 6, fill=pal.panel_hover)
            icons.paint(head, icon, 12, 13.5, 15, pal.faint)
            head.create_text(38, 21, text=title, anchor="w", fill=pal.fg, font=kit.px(13))
            chevron = "chevron-down" if state["open"] else "chevron-right"
            icons.paint(head, chevron, width - 28, 14, 14, pal.faint)

        def toggle(_event: tk.Event) -> None:
            if then is not None:
                then()
                return
            state["open"] = not state["open"]
            if state["open"]:
                body.pack(fill="x", after=head)
            else:
                body.pack_forget()
            paint()

        def hover(on: bool) -> None:
            state["hover"] = on
            paint()

        head.bind("<Configure>", paint)
        head.bind("<Button-1>", toggle)
        head.bind("<Enter>", lambda _e: hover(True))
        head.bind("<Leave>", lambda _e: hover(False))

    def submitted(self) -> dict[str, Any]:
        """What the settings form currently holds, unvalidated."""
        return {key: widget.var.get() for key, (widget, _field) in self.widgets.items()}

    def _save_settings(self) -> None:
        from tkinter import messagebox

        try:
            diff = model.apply(self.submitted())
        except model.ValidationError as exc:
            messagebox.showerror("Invalid setting", str(exc), parent=self.root)
            self._set_status(str(exc), self.pal.danger)
            return
        if not diff:
            self._set_status("No changes to save.", self.pal.muted)
            return
        for key, value in sorted(diff.items()):
            self.log(f"{key} = {value}")
        self._set_status(f"Saved {len(diff)} change(s).", self.pal.ok)
        ignored = sorted(set(diff) & set(model.env_overrides()))
        if ignored:
            self.log(f"note: {', '.join(ignored)} stays overridden by the environment")
        if "theme" in diff:
            self.log("note: the new theme applies to windows opened from now on")

    def _restore_defaults(self) -> None:
        for key, value in model.defaults().items():
            widget, field = self.widgets[key]
            widget.var.set(value if field.kind == "bool" else str(value))
            select = getattr(widget, "select", None)
            if select is not None:  # a segmented control repaints itself on select
                select(str(value), notify=False)
        self._set_status("Defaults filled in. Press Save to write them.", self.pal.fg)

    # ── Settings ▸ secrets ───────────────────────────────────────────────
    def _build_secrets(self, parent: tk.Frame) -> None:
        kit, pal = self.kit, self.pal
        box = tk.Frame(parent, bg=pal.panel, padx=10, pady=4)
        box.pack(fill="x", pady=(0, 10))
        from launcher import secrets

        if not secrets.available():
            tk.Label(
                box,
                text="Needs the keyring package: pip install profile-auto-launcher[secrets]",
                bg=pal.panel,
                fg=pal.muted,
                font=kit.px(12),
                anchor="w",
                justify="left",
                wraplength=320,
            ).pack(fill="x")
            return
        tk.Label(
            box,
            text="Used as {{ secret.NAME }} in a profile.",
            bg=pal.panel,
            fg=pal.faint,
            font=kit.px(12),
            anchor="w",
        ).pack(fill="x", pady=(0, 8))
        self.secret_list = kit.rows(box, empty="No secrets stored yet.", height=110)
        self.secret_list.pack(fill="x")
        buttons = tk.Frame(box, bg=pal.panel)
        buttons.pack(fill="x", pady=(8, 0))
        kit.button(buttons, "Add secret", self._add_secret, icon="plus")
        kit.button(buttons, "Remove", self._remove_secret, kind="danger", icon="trash")
        self._refresh_secrets()

    def _refresh_secrets(self) -> None:
        from launcher import secrets

        self.secret_names = secrets.list_names()
        self.secret_list.set_rows([ListRow(title=name, icon="lock") for name in self.secret_names])

    def _add_secret(self) -> None:
        from tkinter import simpledialog

        name = simpledialog.askstring("Add secret", "Name:", parent=self.root)
        if not name:
            return
        value = simpledialog.askstring(
            "Add secret", f"Value for '{name}':", show="*", parent=self.root
        )
        if value is None:
            return
        from launcher import secrets

        try:
            secrets.set_secret(name, value)
        except secrets.SecretError as exc:
            self._set_status(str(exc), self.pal.danger)
            return
        self.log(f"stored '{name}': use it as {{{{ secret.{name} }}}}")
        self._refresh_secrets()

    def _remove_secret(self) -> None:
        selection = self.secret_list.curselection()
        if not selection or not self.secret_names:
            self._set_status("Select a secret first.", self.pal.warn)
            return
        name = self.secret_names[selection[0]]
        from launcher import secrets

        try:
            secrets.delete(name)
        except secrets.SecretError as exc:
            self._set_status(str(exc), self.pal.danger)
            return
        self.log(f"removed '{name}'")
        self._refresh_secrets()

    # ── Settings ▸ hotkeys and files ─────────────────────────────────────
    def _build_hotkeys(self, parent: tk.Frame) -> None:
        pal = self.pal
        for position, (combo, action) in enumerate(model.hotkey_pairs()):
            row = self._settings_row(parent, action, first=position == 0)
            self.kit.keycap(row, ui.pretty_keys(combo), bg=pal.panel).grid(
                row=0, column=1, sticky="e"
            )

    def _build_paths(self, parent: tk.Frame) -> None:
        kit, pal = self.kit, self.pal
        box = tk.Frame(parent, bg=pal.panel, padx=10, pady=4)
        box.pack(fill="x", pady=(0, 10))
        for label, value in model.paths_report():
            tk.Label(box, text=label, bg=pal.panel, fg=pal.muted, font=kit.px(12), anchor="w").pack(
                fill="x", pady=(4, 4)
            )
            entry = kit.entry(box, value, width=10)
            entry.configure(state="readonly", fg=pal.muted)
            entry.pack(fill="x", pady=(0, 6))
        buttons = tk.Frame(box, bg=pal.panel)
        buttons.pack(fill="x", pady=(6, 0))
        kit.button(buttons, "Open folder", self._open_config_dir, icon="folder")
        kit.button(buttons, "Write JSON Schema", self._write_schema)

    def _write_schema(self) -> None:
        def job() -> str:
            from launcher import schema

            return f"wrote {schema.write()}"

        self._work("Write JSON Schema", job)

    def _open_config_dir(self) -> None:
        from launcher.config import config_dir

        config_dir().mkdir(parents=True, exist_ok=True)
        self._work("Open config folder", lambda: model.open_path(config_dir()))

    def _open_installer(self) -> None:
        from launcher.installer import open_installer

        open_installer(parent=self.root)

    # ── lifecycle ────────────────────────────────────────────────────────
    def run(self) -> None:
        ui.show_window(self.root, self.parent)


def open_panel(section: str = SECTIONS[0], parent: tk.Misc | None = None) -> int:
    """Open the manager window. Returns a process exit code."""
    try:
        panel = _Panel(parent)
    except tk.TclError as exc:
        print(f"Could not open the manager window: {exc}")
        return 1
    if section in SECTIONS:
        panel._show(section)
    panel.run()
    return 0

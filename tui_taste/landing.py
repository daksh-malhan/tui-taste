"""Retro landing screen for choosing or creating a collage."""

from __future__ import annotations

import os
from pathlib import Path

from rich.console import Group
from rich.panel import Panel
from rich.style import Style
from rich.text import Text
from textual import events, work
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen, Screen
from textual.widgets import Button, Input, Static

from .collage import Collage, add_collage, valid_collage_name
from .convert import convert
from .models import FileId

TASTE_ART = r"""
TTTTTTT    AAAAA    SSSSS   TTTTTTT  EEEEEEE
  TTT     AAA AAA  SSS        TTT    EEE
  TTT     AAAAAAA   SSSS      TTT    EEEEE
  TTT     AAA AAA      SSS    TTT    EEE
  TTT     AAA AAA  SSSSS      TTT    EEEEEEE
""".strip("\n")

HELP_TEXT = """q / Ctrl-C    quit
r             rescan folder
w             add cosmos link
click image   info card
esc           cancel input or close help

Landing:
NEW           create an empty collage
LOAD          open an existing collage
HELP          show this table"""


def _social_row() -> Text:
    row = Text()
    row.append("[ig]", Style(color="magenta", bold=True,
                             link="https://www.instagram.com/daksh._.malhan/"))
    row.append("   ")
    row.append("[gh]", Style(color="cyan", bold=True,
                             link="https://github.com/daksh-malhan"))
    row.append("   ")
    row.append("[co]", Style(color="green", bold=True,
                             link="https://www.cosmos.so/uncdax"))
    return row


class HelpScreen(ModalScreen[None]):
    CSS = """
    HelpScreen {
        align: center middle;
    }
    #help-card {
        width: 58;
        max-width: 90%;
        border: round $accent;
        padding: 1 2;
        background: $surface;
    }
    """

    BINDINGS = [("escape", "dismiss", "Close")]

    def compose(self) -> ComposeResult:
        yield Static(Panel(HELP_TEXT, title="HELP", border_style="cyan"), id="help-card")

    def action_dismiss(self) -> None:
        self.dismiss()


class LandingScreen(Screen[None]):
    """Landing page that defers all collage work until the user picks one."""

    CSS = """
    LandingScreen {
        background: black;
    }
    #landing-root {
        height: 100%;
        width: 100%;
    }
    #landing-left, #landing-right {
        width: 1fr;
        height: 100%;
        padding: 2 3;
    }
    #taste-logo {
        color: $warning;
        text-style: bold;
        margin-bottom: 1;
    }
    #socials {
        margin-bottom: 1;
    }
    #menu {
        margin-top: 1;
        width: 28;
    }
    #new-name {
        display: none;
        margin-top: 1;
        width: 32;
        border: round $accent;
    }
    #new-name.show {
        display: block;
    }
    #load-list {
        display: none;
        margin-top: 1;
        width: 34;
    }
    #load-list.show {
        display: block;
    }
    #shot {
        width: 100%;
        height: 100%;
        content-align: center middle;
    }
    Button {
        width: 28;
        margin-bottom: 1;
    }
    .load-choice {
        width: 32;
    }
    """

    BINDINGS = [
        ("n", "new", "New"),
        ("l", "load", "Load"),
        ("h", "help", "Help"),
        ("escape", "cancel", "Cancel"),
    ]

    def __init__(self, manifest_path: str, collages: list[Collage]) -> None:
        super().__init__()
        self.manifest_path = manifest_path
        self.collages = collages
        self._shot_gen = 0

    def compose(self) -> ComposeResult:
        with Horizontal(id="landing-root"):
            with Vertical(id="landing-left"):
                yield Static(TASTE_ART, id="taste-logo")
                yield Static(_social_row(), id="socials")
                with Vertical(id="menu"):
                    if not self.app.read_only:
                        yield Button("NEW", id="new")
                    yield Button("LOAD", id="load")
                    yield Button("HELP", id="help")
                yield Input(id="new-name", placeholder="collage name")
                with Vertical(id="load-list"):
                    if self.collages:
                        for idx, collage in enumerate(self.collages):
                            yield Button(collage.name, id=f"load-{idx}", classes="load-choice")
                    else:
                        yield Static("no collages yet - press NEW", id="load-empty")
            with Vertical(id="landing-right"):
                yield Static("loading screenshot...", id="shot")

    def on_mount(self) -> None:
        self._request_screenshot()

    def on_resize(self, event: events.Resize) -> None:
        self._request_screenshot()

    def action_new(self) -> None:
        self._open_new_prompt()

    def action_load(self) -> None:
        self._toggle_load_list()

    def action_help(self) -> None:
        self.app.push_screen(HelpScreen())

    def action_cancel(self) -> None:
        inp = self.query_one("#new-name", Input)
        if inp.has_class("show"):
            self._hide_new_prompt()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "new":
            self._open_new_prompt()
            event.stop()
        elif bid == "load":
            self._toggle_load_list()
            event.stop()
        elif bid == "help":
            self.app.push_screen(HelpScreen())
            event.stop()
        elif bid and bid.startswith("load-"):
            idx = int(bid.split("-", 1)[1])
            self._show_collage(self.collages[idx].name)
            event.stop()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "new-name":
            return
        event.stop()
        self._create_new(event.value)

    def _open_new_prompt(self) -> None:
        if self.app.read_only:
            self.app.notify("read-only mode", severity="warning")
            return
        inp = self.query_one("#new-name", Input)
        inp.value = ""
        inp.add_class("show")
        inp.focus()

    def _hide_new_prompt(self) -> None:
        inp = self.query_one("#new-name", Input)
        inp.value = ""
        inp.remove_class("show")

    def _toggle_load_list(self) -> None:
        load = self.query_one("#load-list", Vertical)
        load.toggle_class("show")

    def _create_new(self, raw_name: str) -> None:
        if self.app.read_only:
            self.app.notify("read-only mode", severity="warning")
            return
        name = raw_name.strip()
        if not valid_collage_name(name):
            self.app.notify("enter a simple collage name", severity="warning")
            return
        if any(c.name == name for c in self.app.collages):
            self.app.notify("collage already exists", severity="warning")
            return

        manifest_dir = Path(self.manifest_path).resolve().parent
        rel_folder = f"collages_data/{name}"
        folder = manifest_dir / "collages_data" / name
        preflight = add_collage(self.manifest_path, name, rel_folder, dry_run=True)
        if preflight == "malformed":
            self.app.notify("collages.json is malformed - fix or remove it before creating a collage",
                            severity="error")
            return
        if preflight is False:
            self.app.notify("collage already exists", severity="warning")
            return
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as e:
            self.app.notify(f"could not create folder: {e}", severity="error")
            return

        try:
            result = add_collage(self.manifest_path, name, rel_folder)
        except OSError as e:
            self.app.notify(f"could not write collages.json: {e}", severity="error")
            return
        if result == "malformed":
            self.app.notify("collages.json is malformed - fix or remove it before creating a collage",
                            severity="error")
            return
        if result is False:
            self.app.notify("collage already exists", severity="warning")
            return

        self.app.register_collage(Collage(name, str(folder)))
        self._show_collage(name)

    def _show_collage(self, name: str) -> None:
        if self.app.show_collage(name):
            self.app.pop_screen()

    def _request_screenshot(self) -> None:
        if not self.is_mounted:
            return
        shot = self.query_one("#shot", Static)
        w = max(8, shot.size.width)
        h = max(4, shot.size.height)
        self._shot_gen += 1
        gen = self._shot_gen
        asset = Path(__file__).parent / "assets" / "landing.png"
        fid = FileId.of(str(asset)) if asset.exists() else None
        if fid is None:
            shot.update(Panel("screenshot unavailable", border_style="red"))
            return
        cs = self.app.console.color_system or "standard"
        self._screenshot_worker(fid, w, h, cs, gen)

    @work(thread=True)
    def _screenshot_worker(self, fid: FileId, w: int, h: int, cs: str, gen: int) -> None:
        result = convert(fid, w, h, cs)
        self.app.call_from_thread(self._apply_screenshot, gen, result)

    def _apply_screenshot(self, gen: int, result) -> None:
        if not self.is_mounted or gen != self._shot_gen:
            return
        shot = self.query_one("#shot", Static)
        if result is None:
            shot.update(Panel("screenshot unavailable", border_style="red"))
            return
        renderable, _, _ = result
        shot.update(Panel(Group(renderable), border_style="cyan"))

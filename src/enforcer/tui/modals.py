"""Interactive Textual Modals for Enforcer Harness Native Cockpit."""

from __future__ import annotations

from pathlib import Path

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, OptionList, Static
from textual.widgets.option_list import Option

IGNORED_DIRS = {
    ".git", ".hg", ".svn", ".enforcer", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", ".venv", "venv", "node_modules", ".agents", "dist", "build",
}


class PickerModal(ModalScreen[str | None]):
    """Generic arrow-key + Enter selection modal (Planner, Builder, Theme)."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, title: str, choices: list[tuple[str, str]], subtitle: str = ""):
        super().__init__()
        self._title = title
        self._choices = choices
        self._subtitle = subtitle

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal_box"):
            yield Static(self._title, classes="modal_title")
            if self._subtitle:
                yield Static(self._subtitle, classes="modal_sub")
            yield OptionList(
                *[Option(label, id=key) for key, label in self._choices],
                id="picker_list",
                classes="modal_list",
            )
            with Horizontal(classes="modal_buttons"):
                yield Button("Cancel", id="cancel_btn")

    def on_mount(self) -> None:
        self.query_one("#picker_list", OptionList).focus()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(str(event.option.id) if event.option.id is not None else None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class ModeModal(ModalScreen[dict | None]):
    """Configure Step-by-step, Automatic, or Goal mode."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, mode: str = "", max_rounds: int = 8):
        super().__init__()
        self._mode = mode
        self._max_rounds = max_rounds

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal_box"):
            yield Static("How This Task Runs", classes="modal_title")
            yield OptionList(
                Option("Step-by-step — review and approve every plan", id="manual"),
                Option("Automatic — one unattended pass (plan, build, check)", id="auto"),
                Option("Goal — repeat with failure evidence until check passes", id="goal"),
                id="mode_list",
                classes="modal_list",
            )
            yield Static("Goal max build attempts (1–200):", classes="modal_sub")
            yield Input(value=str(self._max_rounds), id="attempts_in")
            with Horizontal(classes="modal_buttons"):
                yield Button("Cancel", id="cancel_btn")
                yield Button("Apply", id="apply_btn", variant="primary")

    def on_mount(self) -> None:
        ol = self.query_one("#mode_list", OptionList)
        ol.highlighted = {"": 0, "auto": 1, "goal": 2}.get(self._mode, 0)
        ol.focus()

    def _finish(self, chosen_id: str | None = None) -> None:
        ol = self.query_one("#mode_list", OptionList)
        if chosen_id is None:
            idx = ol.highlighted if ol.highlighted is not None else 0
            chosen_id = ["manual", "auto", "goal"][min(max(idx, 0), 2)]
        mode = "" if chosen_id == "manual" else chosen_id
        raw = self.query_one("#attempts_in", Input).value.strip()
        try:
            rounds = max(1, min(200, int(raw)))
        except ValueError:
            rounds = 8
        self.dismiss({"mode": mode, "max_rounds": rounds})

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self._finish(str(event.option.id))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "apply_btn":
            self._finish()
        else:
            self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class CheckEditorModal(ModalScreen[str | None]):
    """Edit the independent check command run by the harness after the build."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, current: str = ""):
        super().__init__()
        self._current = current

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal_box"):
            yield Static("Independent Check Command", classes="modal_title")
            yield Static("Runs in the project folder after the builder stops.", classes="modal_sub")
            yield Input(value=self._current, placeholder="e.g. python -m pytest -q", id="check_in")
            with Horizontal(classes="modal_buttons"):
                yield Button("Cancel", id="cancel_btn")
                yield Button("Save Check", id="save_btn", variant="primary")

    def on_mount(self) -> None:
        self.query_one("#check_in", Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss(event.value.strip())

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "save_btn":
            self.dismiss(self.query_one("#check_in", Input).value.strip())
        else:
            self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class FilePickerModal(ModalScreen[str | None]):
    """Fast fuzzy project file picker triggered by Ctrl+O."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, project_root: Path):
        super().__init__()
        self._root = Path(project_root).resolve()
        self._files: list[str] = []

    def _scan(self) -> list[str]:
        found: list[str] = []
        for p in sorted(self._root.rglob("*")):
            if len(found) >= 300:
                break
            if any(part in IGNORED_DIRS for part in p.relative_to(self._root).parts):
                continue
            if p.is_file():
                found.append(p.relative_to(self._root).as_posix())
        return found

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal_box"):
            yield Static("Insert Project File (@file)", classes="modal_title")
            yield Input(placeholder="Filter by filename…", id="file_filter")
            yield OptionList(id="file_list", classes="modal_list")
            with Horizontal(classes="modal_buttons"):
                yield Button("Cancel", id="cancel_btn")

    def on_mount(self) -> None:
        self._files = self._scan()
        self._refill("")
        self.query_one("#file_filter", Input).focus()

    def _refill(self, query: str) -> None:
        q = query.lower().strip()
        ol = self.query_one("#file_list", OptionList)
        ol.clear_options()
        matches = [f for f in self._files if q in f.lower()][:60]
        ol.add_options([Option(f, id=f) for f in matches])

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "file_filter":
            self._refill(event.value)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(str(event.option.id) if event.option.id is not None else None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class TurnInspectorModal(ModalScreen[None]):
    """Read-only modal displaying the exact prompt and response of an agent turn."""

    BINDINGS = [Binding("escape", "close", "Close"), Binding("q", "close", "Close")]

    def __init__(self, title: str, prompt: str, answer: str, outcome: str = ""):
        super().__init__()
        self._title = title
        self._prompt = prompt
        self._answer = answer
        self._outcome = outcome

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal_box wide"):
            yield Static(self._title, classes="modal_title")
            with VerticalScroll(classes="modal_scroll"):
                yield Static("── Prompt Sent ──", classes="modal_sub")
                yield Static(self._prompt[:12000] or "(empty)")
                yield Static("── Response ──", classes="modal_sub")
                yield Static((self._answer or self._outcome or "(empty)")[:12000])
            with Horizontal(classes="modal_buttons"):
                yield Button("Close", id="close_btn", variant="primary")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)

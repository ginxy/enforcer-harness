"""Interactive Textual modals for Enforcer Harness v2."""
from __future__ import annotations

import json
from pathlib import Path

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, OptionList, Static
from textual.widgets.option_list import Option

IGNORED_DIRS = {
    ".git", ".hg", ".svn", "__pycache__", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", ".venv", "venv", "node_modules", ".agents", "dist", "build",
}


class PickerModal(ModalScreen[str | None]):
    """Generic arrow-key + Enter selection modal."""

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
                yield Static(self._subtitle)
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

    def __init__(self, mode: str = "", max_rounds: int = 8, goal_check: str = ""):
        super().__init__()
        self._mode = mode
        self._max_rounds = max_rounds
        self._goal_check = goal_check

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal_box"):
            yield Static("How This Task Runs", classes="modal_title")
            yield Static("Choose approval mode. Goal mode repeats plan -> build -> check until green.")
            yield OptionList(
                Option("Step by step — you review and approve every plan", id="manual"),
                Option("Automatic — one unattended pass (plan, gate, build, check)", id="auto"),
                Option("Goal — repeat with failure evidence until check & gate pass", id="goal"),
                id="mode_list",
                classes="modal_list",
            )
            yield Static("Goal max build attempts (1–200):")
            yield Input(value=str(self._max_rounds), id="attempts_in")
            yield Static("Optional fixed check command (leave empty for planner to propose):")
            yield Input(value=self._goal_check, placeholder="e.g. python -m pytest -q", id="goal_check_in")
            with Horizontal(classes="modal_buttons"):
                yield Button("Cancel", id="cancel_btn")
                yield Button("Apply", id="apply_btn", variant="primary")

    def on_mount(self) -> None:
        ol = self.query_one("#mode_list", OptionList)
        idx = {"": 0, "auto": 1, "goal": 2}.get(self._mode, 0)
        ol.highlighted = idx
        ol.focus()

    def _finish(self, chosen_id: str | None = None) -> None:
        ol = self.query_one("#mode_list", OptionList)
        if chosen_id is None:
            idx = ol.highlighted if ol.highlighted is not None else 0
            chosen_id = ["manual", "auto", "goal"][min(max(idx, 0), 2)]
        mode = "" if chosen_id == "manual" else chosen_id
        raw_n = self.query_one("#attempts_in", Input).value.strip()
        try:
            rounds = max(1, min(200, int(raw_n)))
        except ValueError:
            rounds = 8
        chk = self.query_one("#goal_check_in", Input).value.strip()
        self.dismiss({"mode": mode, "max_rounds": rounds, "goal_check": chk})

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
            yield Static("Runs in the project folder under your local account after the builder stops. Leave blank to clear.")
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
    """Fast .gitignore-friendly fuzzy project file picker triggered by @ or Ctrl+O."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, project_root: Path):
        super().__init__()
        self._root = Path(project_root)
        self._all_files = self._scan_files()

    def _scan_files(self) -> list[str]:
        found: list[str] = []
        if not self._root.is_dir():
            return found

        def walk(directory: Path, depth: int) -> None:
            if len(found) >= 1500 or depth > 8:
                return
            try:
                entries = sorted(directory.iterdir(), key=lambda p: (not p.is_file(), p.name.lower()))
            except OSError:
                return
            for p in entries:
                if p.name in IGNORED_DIRS:
                    continue
                if p.is_dir():
                    walk(p, depth + 1)
                elif p.is_file():
                    try:
                        found.append(p.relative_to(self._root).as_posix())
                    except ValueError:
                        pass
                    if len(found) >= 1500:
                        return

        walk(self._root, 0)
        return found

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal_box"):
            yield Static(f"Attach Project File ({self._root.name})", classes="modal_title")
            yield Input(placeholder="Filter files (fuzzy match)...", id="file_filter")
            yield OptionList(id="file_list", classes="modal_list")
            with Horizontal(classes="modal_buttons"):
                yield Button("Cancel", id="cancel_btn")

    def on_mount(self) -> None:
        self._populate("")
        self.query_one("#file_filter", Input).focus()

    def _populate(self, query: str) -> None:
        ol = self.query_one("#file_list", OptionList)
        ol.clear_options()
        q = query.lower().strip()
        if not q:
            matches = self._all_files[:80]
        else:
            tokens = q.split()
            matches = [f for f in self._all_files if all(t in f.lower() for t in tokens)][:80]
        for rel in matches:
            ol.add_option(Option(rel, id=rel))
        if matches:
            ol.highlighted = 0

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "file_filter":
            self._populate(event.value)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        ol = self.query_one("#file_list", OptionList)
        if ol.option_count:
            idx = ol.highlighted if ol.highlighted is not None else 0
            opt = ol.get_option_at_index(idx)
            self.dismiss(str(opt.id))
        else:
            self.dismiss(None)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(str(event.option.id))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class TurnInspectorModal(ModalScreen[None]):
    """Displays the full prompt sent and raw reply returned for a single agent turn."""

    BINDINGS = [Binding("escape", "close", "Close"), Binding("q", "close", "Close")]

    def __init__(self, title: str, prompt_text: str, answer_text: str, outcome_text: str = ""):
        super().__init__()
        self._title = title
        self._prompt = prompt_text
        self._answer = answer_text
        self._outcome = outcome_text

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal_box"):
            yield Static(self._title, classes="modal_title")
            with VerticalScroll(classes="scroll_pane"):
                yield Static("What the harness sent:", classes="section_title")
                yield Static(Text(self._prompt or "(empty)"))
                yield Static(
                    "\nWhy it did not finish:" if self._outcome else "\nWhat came back:",
                    classes="section_title",
                )
                yield Static(Text(self._outcome or self._answer or "(nothing yet)"))
            with Horizontal(classes="modal_buttons"):
                yield Button("Close [Esc]", id="close_btn", variant="primary")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)


class DraftWorkbenchModal(ModalScreen[None]):
    """Native Draft / OPA Preview / Monotone-Seal Workbench (replaces Hermes `ehar chat`)."""

    BINDINGS = [Binding("escape", "close", "Close")]

    def __init__(self, client, run: str = "false-green"):
        super().__init__()
        self._client = client
        self._run = run
        self._data: dict = {}
        self._last_draft_id: str = ""

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal_box"):
            yield Static("Configuration & Law Draft Workbench (LiH + OPA)", classes="modal_title")
            with Horizontal(classes="toolbar_row"):
                yield Button("Run: false-green", id="run_fg")
                yield Button("Run: intact", id="run_intact")
                yield Button("Preview Selected Draft", id="preview_btn")
                yield Button("Seal / Approve Draft", id="seal_btn", variant="primary")
            with Horizontal(classes="toolbar_row"):
                yield Input(placeholder="Rule ID (e.g. CHAT-NO-DISCLOSURE)", id="rule_key_in")
                yield Input(placeholder="Add prerequisite ID (monotone tightening)", id="req_add_in")
                yield Button("Save Draft", id="save_draft_btn")
            with VerticalScroll(classes="scroll_pane"):
                yield Static("Loading LiH evidence...", id="draft_body")
            with Horizontal(classes="modal_buttons"):
                yield Button("Close [Esc]", id="close_btn")

    def on_mount(self) -> None:
        self._load_run(self._run)

    def _load_run(self, run_name: str) -> None:
        self._run = run_name
        body = self.query_one("#draft_body", Static)
        try:
            self._data = self._client.get_api(run_name)
        except Exception as exc:
            body.update(f"Could not inspect run '{run_name}': {exc}")
            return
        ctrl = self._data.get("controller") or {}
        rules = self._data.get("rules") or []
        drafts = self._data.get("drafts") or []
        if drafts and not self._last_draft_id:
            self._last_draft_id = drafts[-1].get("id", "")
        lines = [
            f"Run: {run_name}  ·  Phase: {ctrl.get('phase')}  ·  Base Pin: {str(self._data.get('base') or self._data.get('authority_pin') or '')[:20]}…",
            "",
            "Rules:",
        ]
        for r in rules:
            lines.append(f"  - {r.get('id')} [{r.get('status')}] · {r.get('statement')}")
            if r.get("requires"):
                lines.append(f"      requires: {', '.join(r['requires'])}")
        lines.append("")
        lines.append(f"Saved Drafts ({len(drafts)}):")
        for d in drafts[-8:]:
            mark = " <-- active" if d.get("id") == self._last_draft_id else ""
            lines.append(f"  - {d.get('id')} · {d.get('kind')}:{d.get('key')} · {d.get('status', 'draft')}{mark}")
        body.update("\n".join(lines))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        body = self.query_one("#draft_body", Static)
        if bid == "close_btn":
            self.dismiss(None)
        elif bid == "run_fg":
            self._last_draft_id = ""
            self._load_run("false-green")
        elif bid == "run_intact":
            self._last_draft_id = ""
            self._load_run("intact")
        elif bid == "save_draft_btn":
            key = self.query_one("#rule_key_in", Input).value.strip()
            add_req = self.query_one("#req_add_in", Input).value.strip()
            if not key or not add_req:
                body.update("Enter both Rule ID and a prerequisite ID to propose a tightening draft.")
                return
            rule = next((r for r in self._data.get("rules", []) if r.get("id") == key), None)
            if not rule:
                body.update(f"Rule '{key}' not found in run '{self._run}'.")
                return
            reqs = list(rule.get("requires") or [])
            if add_req not in reqs:
                reqs.append(add_req)
            try:
                res = self._client.post_action(
                    "propose",
                    {
                        "kind": "law",
                        "key": key,
                        "base": self._data.get("base") or self._data.get("authority_pin"),
                        "after": {"requires": reqs},
                    },
                    run=self._run,
                )
                draft = res.get("draft") or res
                self._last_draft_id = draft.get("id", self._last_draft_id)
                self._load_run(self._run)
            except Exception as exc:
                body.update(f"Draft save failed: {exc}")
        elif bid == "preview_btn":
            if not self._last_draft_id:
                body.update("No saved draft to preview yet.")
                return
            try:
                res = self._client.post_action(
                    "preview",
                    {"id": self._last_draft_id, "base": self._data.get("base") or self._data.get("authority_pin")},
                    run=self._run,
                )
                body.update("OPA Preview Result:\n" + json.dumps(res, indent=2))
            except Exception as exc:
                body.update(f"Preview failed: {exc}")
        elif bid == "seal_btn":
            if not self._last_draft_id:
                body.update("No saved draft to seal yet.")
                return
            try:
                res = self._client.post_action(
                    "approve",
                    {"id": self._last_draft_id, "base": self._data.get("base") or self._data.get("authority_pin")},
                    run=self._run,
                )
                body.update("Seal Result:\n" + json.dumps(res, indent=2))
            except Exception as exc:
                body.update(f"Seal refused / failed: {exc}")

    def action_close(self) -> None:
        self.dismiss(None)

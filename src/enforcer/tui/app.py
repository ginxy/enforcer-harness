"""Native Textual 6-Tab Terminal Cockpit (`ehar`).

Connects to the single loopback EnforcerDaemon via authenticated REST + SSE (`/events`).
When launched directly without an external daemon (e.g. unit tests), automatically hosts
an ephemeral in-process daemon on port 0 and stops it cleanly on exit.

Tabs (Alt+1..Alt+6):
1 Task & Stream · 2 Diff & Scope · 3 Safeguards & Teeth · 4 Rules/Drafts/MCP · 5 Memory & CPU · 6 Accounts & Audit
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from rich import box
from rich.console import Group
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.events import Key
from textual.message import Message
from textual.widgets import Button, Footer, Input, OptionList, Static, TabbedContent, TabPane
from textual.widgets.option_list import Option

from enforcer import __version__
from enforcer.accounts import LANES, WORKERS
from enforcer.client import CockpitClient
from enforcer.server import EnforcerDaemon
from enforcer.task_guide import task_guide
from enforcer.tui.modals import (
    CheckEditorModal,
    FilePickerModal,
    ModeModal,
    PickerModal,
    TurnInspectorModal,
)
from enforcer.tui.themes import THEME_NAMES, THEMES

SLASH_COMMANDS: list[tuple[str, str]] = [
    ("/auto", "One unattended pass: /auto <request> [--check cmd]"),
    ("/goal", "Bounded retry loop: /goal <request> --check cmd"),
    ("/approve", "Approve ready plan and start builder"),
    ("/revise", "Replan with feedback: /revise <note>"),
    ("/steer", "Stop active turn and replan: /steer <correction>"),
    ("/ask", "Ask read-only question: /ask <question>"),
    ("/allow", "Allow requested program and retry: /allow <prog>"),
    ("/stop", "Stop active turn cleanly"),
    ("/check", "Set check command: /check <cmd>"),
    ("/manual", "Switch task back to step-by-step mode"),
    ("/gate", "Manage sealed rules: /gate require|prepare|attach"),
    ("/planner", "Set planner lane: /planner neon|opus-google|codex|grok|opus"),
    ("/worker", "Set builder lane: /worker neon-worker|opus-google|codex|grok|opus"),
    ("/model", "Override model: /model planner|worker|reviewer <id>"),
    ("/remember", "Store standing note: /remember <note>"),
    ("/theme", "Switch theme: /theme <name>"),
    ("/gui", "Open the synchronized Browser Cockpit GUI"),
    ("/drive", "Continue halted auto/goal task"),
    ("/quit", "Quit cockpit"),
]


class DaemonEvent(Message):
    def __init__(self, event_name: str, payload: dict[str, Any]):
        super().__init__()
        self.event_name = event_name
        self.payload = payload


class EnforcerCockpitApp(App[None]):
    TITLE = f"Enforcer Harness v{__version__}"
    CSS_PATH = "theme.tcss"

    BINDINGS = [
        Binding("alt+1", "tab('tab-task')", "1 Task", show=False, priority=True),
        Binding("alt+2", "tab('tab-diff')", "2 Diff", show=False, priority=True),
        Binding("alt+3", "tab('tab-teeth')", "3 Teeth", show=False, priority=True),
        Binding("alt+4", "tab('tab-rules')", "4 Rules", show=False, priority=True),
        Binding("alt+5", "tab('tab-memory')", "5 Memory", show=False, priority=True),
        Binding("alt+6", "tab('tab-accounts')", "6 Accounts", show=False, priority=True),
        Binding("ctrl+y", "approve_task", "Approve", priority=True),
        Binding("ctrl+x", "stop_task", "Stop", priority=True),
        Binding("ctrl+s", "steer_focus", "Steer", priority=True),
        Binding("ctrl+g", "gate_action", "Gate", priority=True),
        Binding("ctrl+t", "edit_check", "Check", priority=True),
        Binding("ctrl+o", "file_picker", "@File", priority=True),
        Binding("ctrl+b", "open_browser", "Browser", priority=True),
        Binding("ctrl+backslash", "toggle_split", "Split", priority=True),
        Binding("f2", "pick_planner", "Planner"),
        Binding("f3", "pick_builder", "Builder"),
        Binding("f4", "pick_mode", "Mode"),
        Binding("f5", "refresh_all", "Refresh"),
        Binding("f6", "pick_theme", "Theme"),
        Binding("ctrl+q", "quit", "Quit", priority=True),
    ]

    def __init__(
        self,
        project_dir: Path,
        workspace_dir: Path,
        *,
        initial_theme: str = "",
        origin: str = "",
        token: str = "",
    ):
        super().__init__()
        self.project_dir = Path(project_dir).resolve()
        self.workspace_dir = Path(workspace_dir).resolve()
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        self._embedded_daemon: EnforcerDaemon | None = None
        if not origin:
            self._embedded_daemon = EnforcerDaemon(self.project_dir, self.workspace_dir, port=0)
            info = self._embedded_daemon.start()
            origin = info["url"]
            token = info["token"]
        self.client = CockpitClient(origin, token=token)
        self._initial_theme = initial_theme or self._load_saved_theme()
        self._theme_idx = THEME_NAMES.index(self._initial_theme) if self._initial_theme in THEME_NAMES else 0
        self._status: dict[str, Any] = {}
        self._stream_buf: str = ""
        self._last_stream_render: float = 0.0
        self._history: list[str] = []
        self._history_idx = -1
        self._draft = ""
        self._sse_live: bool = False
        self._action_map: dict[str, tuple[str, dict[str, Any]]] = {}

    def _prefs_path(self) -> Path:
        return self.workspace_dir / "ui_prefs.json"

    def _load_saved_theme(self) -> str:
        try:
            data = json.loads(self._prefs_path().read_text(encoding="utf-8"))
            name = str(data.get("theme") or "")
            return name if name in THEMES else "obsidian-iris"
        except (OSError, ValueError):
            return "obsidian-iris"

    def _save_theme(self, name: str) -> None:
        try:
            self._prefs_path().write_text(json.dumps({"theme": name}, indent=2), encoding="utf-8")
        except OSError:
            pass

    def compose(self) -> ComposeResult:
        with Vertical(id="top_bar"):
            with Horizontal(id="brand_row"):
                yield Static(f"⚡ Enforcer Harness v{__version__}", id="brand_title")
                yield Static(str(self.project_dir), id="project_path")
                yield Static("● SSE connecting", id="sse_badge")
            with Horizontal(id="stage_row"):
                yield Static("", id="stage_rail")
                yield Static("", id="lane_badges")

        with Vertical(id="now_banner", classes="tone-you"):
            yield Static("What do you want done?", id="now_title")
            yield Static("Type a request below (or /auto, /goal, /help). Nothing edits files until approved.", id="now_text")
            yield Horizontal(id="now_actions")

        with TabbedContent(initial="tab-task", id="main_tabs"):
            with TabPane("1 Task & Stream", id="tab-task"):
                with Horizontal(id="task_body"):
                    with VerticalScroll(id="task_left"):
                        yield Static("Loading…", id="view-task")
                    with Vertical(id="task_right", classes="hidden"):
                        yield Static("Live Tool & Safeguard Feed", classes="section_title")
                        with VerticalScroll(classes="pane-box"):
                            yield Static("No activity yet.", id="view-ticker")
            with TabPane("2 Diff & Scope", id="tab-diff"):
                with VerticalScroll(classes="pane-box"):
                    yield Static("Press F5 to inspect diff…", id="view-diff")
            with TabPane("3 Safeguards & Teeth", id="tab-teeth"):
                with VerticalScroll(classes="pane-box"):
                    yield Static("Verifying 12/12 teeth…", id="view-teeth")
            with TabPane("4 Rules, Drafts & MCP", id="tab-rules"):
                with VerticalScroll(classes="pane-box"):
                    yield Static("Loading rules, drafts & sealed MCP…", id="view-rules")
            with TabPane("5 Memory & CPU", id="tab-memory"):
                with VerticalScroll(classes="pane-box"):
                    yield Static("Loading standing notes & CPU consultant…", id="view-memory")
            with TabPane("6 Accounts & Audit", id="tab-accounts"):
                with VerticalScroll(classes="pane-box"):
                    yield Static("Loading accounts & audit chain…", id="view-accounts")

        yield OptionList(id="slash_suggestions", classes="hidden")

        with Vertical(id="prompt-bar"):
            yield Input(
                placeholder="Describe a task to plan it, or type / for commands",
                id="cmd-input",
            )
            yield Static(
                "Enter Send · ↑↓ History · / Commands · Ctrl+O File · F4 Mode · F5 Refresh",
                id="composer_hint",
            )
        yield Footer()

    # ---- lifecycle & SSE ---------------------------------------------------------------------

    def on_mount(self) -> None:
        for t in THEMES.values():
            self.register_theme(t)
        self.theme = THEME_NAMES[self._theme_idx]
        self.action_refresh_all()
        self.client.start_sse(self._on_sse_event, self._on_sse_error)
        self.query_one("#cmd-input", Input).focus()

    def on_unmount(self) -> None:
        self.client.stop_sse()
        if self._embedded_daemon is not None:
            self._embedded_daemon.stop()
            self._embedded_daemon = None

    def _on_sse_event(self, event_name: str, payload: dict[str, Any]) -> None:
        try:
            self.post_message(DaemonEvent(event_name, payload))
        except Exception:
            pass

    def _on_sse_error(self, err: str) -> None:
        try:
            self.post_message(DaemonEvent("_sse_error", {"error": err}))
        except Exception:
            pass

    def on_daemon_event(self, msg: DaemonEvent) -> None:
        ev = msg.event_name
        data = msg.payload
        if ev == "hello":
            self._sse_live = True
            self.query_one("#sse_badge", Static).update(Text("● SSE live", style="bold green"))
            return
        if ev == "_sse_error":
            self._sse_live = False
            self.query_one("#sse_badge", Static).update(Text("○ SSE reconnecting", style="bold red"))
            return
        if ev == "state":
            if data.get("project") and "tasks" in data:
                self._status = data
                self._stream_buf = str(data.get("stream") or "")
                self._render_header_and_banner()
                self._render_task_tab()
            else:
                self._refresh_status_only()
            return
        if ev == "task.text":
            if data.get("task_id") and data["task_id"] != (self._status.get("task") or {}).get("task_id"):
                return
            chunk = str(data.get("text") or "")
            if chunk:
                self._stream_buf = (self._stream_buf + chunk)[-8000:]
                now = time.monotonic()
                if now - self._last_stream_render >= 0.12:
                    self._last_stream_render = now
                    self._render_task_tab()
            return
        if ev == "task.event":
            self._refresh_status_only()
            return
        if ev == "task.error":
            self.notify(str(data.get("message") or "Task error")[:160], severity="error")
            self._refresh_status_only()
            return
        if ev in ("memory", "drafts", "models"):
            self._refresh_status_only()

    # ---- rendering helpers (ZERO raw JSON dumps) ---------------------------------------------

    def _refresh_status_only(self) -> None:
        try:
            self._status = self.client.status()
            self._stream_buf = str(self._status.get("stream") or "")
            self._render_header_and_banner()
            self._render_task_tab()
        except Exception as exc:
            self.query_one("#now_text", Static).update(f"Daemon error: {exc}")

    def _render_header_and_banner(self) -> None:
        task = self._status.get("task")
        prefs = self._status.get("prefs") or {}
        planner = (task or {}).get("planner") or prefs.get("planner") or "neon"
        worker = (task or {}).get("worker") or prefs.get("worker") or "neon-worker"
        mode = (task or {}).get("mode") or "manual"
        self.query_one("#lane_badges", Static).update(f"Planner: {planner}  ·  Builder: {worker}  ·  Mode: {mode}")

        # Stage rail
        p = (task or {}).get("phase") or ""
        spec = (task or {}).get("spec")
        has_chk = bool((task or {}).get("check_cmd"))
        stages = [
            ("Plan", "active" if p == "Planning" else "done" if spec else "pending"),
            ("Approve", "active" if (p == "Plan ready" and spec) else "done" if p in ("Executing", "Checking", "Check passed", "Check failed", "Gate DONE", "Gate BLOCKED", "Worker finished") else "pending"),
            ("Build", "active" if p == "Executing" else "bad" if p == "Worker blocked" else "done" if p in ("Checking", "Check passed", "Check failed", "Gate DONE", "Gate BLOCKED", "Worker finished") else "pending"),
        ]
        if has_chk or p in ("Check passed", "Check failed"):
            stages.append(("Check", "active" if p == "Checking" else "bad" if p == "Check failed" else "done" if p in ("Check passed", "Gate DONE") else "pending"))
        rail = Text()
        for idx, (label, st) in enumerate(stages):
            if idx:
                rail.append("  ›  ", style="dim")
            style = {"done": "bold green", "active": "bold cyan", "bad": "bold red"}.get(st, "dim")
            mark = {"done": "✓ ", "active": "● ", "bad": "✗ "}.get(st, "○ ")
            rail.append(mark + label, style=style)
        self.query_one("#stage_rail", Static).update(rail)

        # Now banner
        banner = self.query_one("#now_banner", Vertical)
        for cls in ("tone-you", "tone-work", "tone-done", "tone-bad"):
            banner.remove_class(cls)
        guide = task_guide(task)
        title = guide["question"]
        desc = "Start with a read-only plan. Review the files and steps before approving edits."
        tone = "tone-you"
        buttons: list[tuple[str, str, str, dict[str, Any]]] = []
        if task:
            tid = task["task_id"]
            if p in ("Planning", "Discussing", "Executing", "Checking", "Reviewing"):
                tone = "tone-work"
                title = f"{p} | Round {task.get('round', 0)}"
                desc = {"Executing": "Building within the approved scope.",
                        "Checking": "Running independent verification."}.get(p, "Read-only turn active.")
                desc = guide["progress"][:170] or desc
                buttons.append(("Stop [Ctrl+X]", "stop", "error", {"tid": tid}))
            elif p == "Plan ready":
                tone = "tone-you"
                if self._needs_gate(task):
                    draft = (task.get("auto") or {}).get("gate_draft")
                    title = "Sealed rules required before approval"
                    desc = "Review the checks in Task (Alt+1) before attaching it." if draft else "Prepare a gate to define how this build will be verified."
                    label, action = ("Attach gate", "gate-attach") if draft else ("Prepare gate", "gate-prepare")
                    buttons.append((label, action, "primary", {"tid": tid}))
                else:
                    title = "Review the plan"
                    desc = f"{len((spec or {}).get('files') or [])} file(s) in scope. Ctrl+Y approves and starts the build."
                    buttons.append(("Approve & Build", "approve", "primary", {"tid": tid}))
                buttons.append(("Revise plan", "revise", "default", {"tid": tid}))
            elif p == "Worker finished":
                title = "Build finished · verification pending"
                desc = "Review the changes with Alt+2. Press Ctrl+T to set a check."
                if has_chk:
                    desc = "Review the changes with Alt+2 or run the configured check."
                    buttons.append(("Run check", "check", "primary", {"tid": tid}))
            elif p in ("Check passed", "Gate DONE"):
                tone = "tone-done"
                title = "Automated checks passed" if guide["manual"] else p
                if guide["manual"]:
                    tone = "tone-you"
                desc = f"Check passed: {task.get('check_cmd') or 'sealed gate'}"
                if guide["manual"]:
                    desc = "Manual review remains. See the verification details below."
                if has_chk or task.get("authority_pin"):
                    buttons.append(("Re-run Check", "check", "default", {"tid": tid}))
            elif p in ("Check failed", "Gate BLOCKED", "Worker blocked", "Failed", "Interrupted"):
                tone = "tone-bad"
                title = f"{p} | Round {task.get('round', 0)}"
                desc = str(task.get("blocker") or task.get("error") or "Inspect activity feed.")[:220]
                asked = task.get("asked_programs") or []
                if asked:
                    buttons.append((f"Allow {asked[0]}", "allow-program", "primary", {"tid": tid, "program": asked[0]}))
                buttons.append(("Revise", "revise", "default", {"tid": tid}))
            else:
                title = p or "Task created"
                desc = guide["progress"] or task.get("request", "")
            title = f"{guide['question']}  {title}"
        banner.add_class(tone)
        self.query_one("#now_title", Static).update(title)
        self.query_one("#now_text", Static).update(Text(desc))
        act_row = self.query_one("#now_actions", Horizontal)
        act_row.remove_children()
        self._action_map = {}
        for idx, (lbl, act, var, meta) in enumerate(buttons):
            bid = f"now_act_{idx}"
            self._action_map[bid] = (act, meta)
            act_row.mount(Button(lbl, id=bid, variant=var if var in ("primary", "error", "success", "warning") else "default"))

    def _render_task_tab(self) -> None:
        task = self._status.get("task")
        if not task:
            self.query_one("#view-task", Static).update(
                Panel(
                    "Try a request like 'Find out why the login test fails.'\n\n"
                    "Ctrl+O adds a project file. F4 opens unattended modes.\n"
                    "Ctrl+\\ toggles the live safeguard feed.",
                    title="Start a task", border_style="cyan",
                )
            )
            self.query_one("#view-ticker", Static).update("No activity yet.")
            return

        guide = task_guide(task)
        parts: list[Any] = []
        if task.get("request"):
            parts.append(Text(task["request"], style="bold"))
        if guide["stage"] == 3:
            body = Text(guide["evidence"] or task.get("phase", ""))
            for item in guide["manual"]:
                body.append(f"\nManual review: {item}", style="yellow")
            body.append("\nAlt+2 reviews all working-tree changes.", style="dim")
            parts.append(Panel(body, title="Verification", border_style="cyan"))
        if guide["stage"] == 2 and self._stream_buf.strip() and task.get("phase") in ("Planning", "Discussing", "Executing"):
            parts.append(Panel(Text(self._stream_buf[-1500:]), title="Live output", border_style="bright_cyan"))
        spec = task.get("spec")
        if spec:
            s_tbl = Table.grid(padding=(0, 2))
            s_tbl.add_column(style="bold cyan")
            s_tbl.add_column()
            s_tbl.add_row("Summary", str(spec.get("summary") or ""))
            s_tbl.add_row("Files", ", ".join(spec.get("files") or []) or "none")
            if spec.get("programs"):
                s_tbl.add_row("Programs", ", ".join(spec["programs"]))
            if task.get("check_cmd"):
                s_tbl.add_row("Check", str(task["check_cmd"]))
            steps = "\n".join(f"  {i + 1}. {st}" for i, st in enumerate(spec.get("steps") or []))
            parts.append(Panel(Group(s_tbl, Text(steps, style="dim") if steps else Text("")), title=f"Plan · rev {task.get('revision', 0)}", border_style="magenta"))

        draft = (task.get("auto") or {}).get("gate_draft")
        if draft and self._needs_gate(task):
            details = Text()
            for check in draft.get("checks") or []:
                details.append("Check: " + " | ".join(f"{k}={v}" for k, v in check.items()) + "\n")
            for item in draft.get("manual") or []:
                details.append(f"Manual review: {item}\n")
            details.append(f"SHA-256: {draft.get('pin', '')}", style="dim")
            parts.insert(0, Panel(details, title="Proposed verification", border_style="cyan"))

        # Messages
        msgs = task.get("messages") or []
        if msgs:
            for m in msgs[-18:]:
                role = m.get("role", "Agent")
                color = {"You": "cyan", "Planner": "magenta", "Builder": "green", "Harness": "yellow"}.get(role, "white")
                parts.append(Panel(Text(str(m.get("text") or "")), title=f"{role} · R{m.get('round', 0)}", border_style=color))

        self.query_one("#view-task", Static).update(Group(*parts) if parts else "Waiting for output…")

        # Right ticker
        events = task.get("events") or []
        t_text = Text()
        for e in reversed(events[-30:]):
            msg = str(e.get("message") or "")
            style = "bold red" if msg.startswith(("Refused", "Undone")) else "yellow" if "failed" in msg.lower() else ""
            t_text.append(f"• {msg}\n", style=style)
        self.query_one("#view-ticker", Static).update(t_text if events else "No activity yet.")

    def _render_diff_tab(self) -> None:
        try:
            task = self._status.get("task")
            data = self.client.diff(task["task_id"] if task else None)
            parts: list[Any] = []
            for label, items, col in (
                ("In Scope (Approved)", data.get("in_scope") or [], "green"),
                ("Unscoped", data.get("unscoped") or [], "yellow"),
            ):
                for item in items:
                    diff_txt = item.get("diff") or "(no diff content)"
                    parts.append(Panel(Syntax(diff_txt, "diff", word_wrap=True), title=f"{label}: {item['path']} [{item['status']}]", border_style=col))
            for item in data.get("undone") or []:
                parts.append(Panel(str(item.get("preview") or "")[:1500], title=f"Reverted Undone: {item['path']}", border_style="red"))
            self.query_one("#view-diff", Static).update(Group(*parts) if parts else Panel("Working tree is clean.", border_style="green"))
        except Exception as exc:
            self.query_one("#view-diff", Static).update(f"Diff error: {exc}")

    def _render_teeth_tab(self) -> None:
        try:
            data = self.client.teeth()
            tbl = Table(title=f"Teeth Table ({data['total'] - data['gaps']}/{data['total']} enforced)", box=box.SIMPLE_HEAVY)
            tbl.add_column("ID", style="cyan")
            tbl.add_column("Status")
            tbl.add_column("Rule")
            tbl.add_column("Program", style="dim")
            for t in data.get("teeth") or []:
                st = t["status"]
                col = "green" if st == "pass" else "red"
                tbl.add_row(t["id"], f"[{col}]{st.upper()}[/{col}]", t["rule"], t.get("program") or "GAP")
            self.query_one("#view-teeth", Static).update(tbl)
        except Exception as exc:
            self.query_one("#view-teeth", Static).update(f"Teeth error: {exc}")

    def _render_rules_tab(self) -> None:
        try:
            drafts = self.client.drafts()
            mcp = self.client.mcp()
            d_tbl = Table(title=f"Drafts (pin: {(drafts.get('pin') or 'none')[:12]})", box=box.SIMPLE)
            d_tbl.add_column("ID", style="cyan")
            d_tbl.add_column("Kind:Key")
            d_tbl.add_column("Status")
            d_tbl.add_column("Reason")
            for d in drafts.get("drafts") or []:
                d_tbl.add_row(d["draft_id"], f"{d['kind']}:{d['key']}", d["status"].upper(), d.get("reason") or "")
            m_tbl = Table(title="Single-Server Sealed MCP (eh)", box=box.SIMPLE)
            m_tbl.add_column("Intent", style="cyan")
            m_tbl.add_column("Handler")
            m_tbl.add_column("Sealed")
            for intent, meta in (mcp.get("routes") or {}).items():
                m_tbl.add_row(intent, str(meta.get("handler") or "—"), "YES" if meta.get("sealed") else "NO")
            self.query_one("#view-rules", Static).update(Group(d_tbl, m_tbl))
        except Exception as exc:
            self.query_one("#view-rules", Static).update(f"Rules error: {exc}")

    def _render_memory_tab(self) -> None:
        try:
            mem = self.client.memory("")
            standing = mem.get("standing") or []
            s_tbl = Table(title=f"Tier 1 Standing Notes ({len(standing)}/5 lines)", box=box.SIMPLE)
            s_tbl.add_column("Kind", style="cyan")
            s_tbl.add_column("Note")
            for item in standing:
                s_tbl.add_row(item["kind"], item["text"])
            cpu = mem.get("model") or {}
            c_panel = Panel(
                f"Engine: {cpu.get('engine', '')}\nAvailable: {'READY' if cpu.get('available') else 'NOT FOUND'}\nWeights: {cpu.get('weights') or '—'}",
                title="Local CPU Jev Decision Model",
                border_style="green" if cpu.get("available") else "yellow",
            )
            self.query_one("#view-memory", Static).update(Group(s_tbl, c_panel))
        except Exception as exc:
            self.query_one("#view-memory", Static).update(f"Memory error: {exc}")

    def _render_accounts_tab(self) -> None:
        try:
            accts = self.client.accounts(fresh=False)
            aud = self.client.audit()
            a_tbl = Table(title="Subscription CLI Accounts (Zero API Keys)", box=box.SIMPLE_HEAVY)
            a_tbl.add_column("ID", style="cyan")
            a_tbl.add_column("Provider")
            a_tbl.add_column("Installed")
            a_tbl.add_column("Signed In")
            a_tbl.add_column("Detail / Limits")
            for a in accts.get("accounts") or []:
                signed = "Yes" if a["signed_in"] is True else ("No" if a["signed_in"] is False else "On-Use")
                info = a.get("limits") or a.get("detail") or ""
                a_tbl.add_row(a["id"], a["name"], "Yes" if a["installed"] else "No", signed, info[:140])
            ver = aud.get("verified") or {}
            l_tbl = Table(
                title=f"Audit Chain · {'VERIFIED' if ver.get('ok') else 'BROKEN'} ({ver.get('entries', 0)} entries)",
                box=box.SIMPLE,
            )
            l_tbl.add_column("#", style="dim")
            l_tbl.add_column("Actor", style="cyan")
            l_tbl.add_column("Category")
            l_tbl.add_column("Hash", style="dim")
            for entry in reversed((aud.get("entries") or [])[-12:]):
                l_tbl.add_row(str(entry["seq"]), entry["actor"], entry["category"], (entry.get("entry_sha256") or "")[:12])
            self.query_one("#view-accounts", Static).update(Group(a_tbl, l_tbl))
        except Exception as exc:
            self.query_one("#view-accounts", Static).update(f"Accounts error: {exc}")

    # ---- actions & bindings ------------------------------------------------------------------

    def action_tab(self, tab_id: str) -> None:
        self.query_one("#main_tabs", TabbedContent).active = tab_id

    def action_refresh_all(self) -> None:
        self._refresh_status_only()
        self._refresh_active_tab()

    def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        if event.tabbed_content.id == "main_tabs":
            self._refresh_active_tab()

    def _refresh_active_tab(self) -> None:
        render = {
            "tab-diff": self._render_diff_tab,
            "tab-teeth": self._render_teeth_tab,
            "tab-rules": self._render_rules_tab,
            "tab-memory": self._render_memory_tab,
            "tab-accounts": self._render_accounts_tab,
        }.get(self.query_one("#main_tabs", TabbedContent).active)
        if render:
            render()

    @staticmethod
    def _needs_gate(task: dict) -> bool:
        return bool((task.get("gate_required") or (task.get("spec") or {}).get("requires_gate"))
                    and not task.get("authority"))

    def action_approve_task(self) -> None:
        if self._needs_gate(self._status.get("task") or {}):
            self.notify("Prepare and attach the required gate before approval.", severity="warning")
            return
        self._run_line("/approve")

    def action_stop_task(self) -> None:
        self._run_line("/stop")

    def action_steer_focus(self) -> None:
        inp = self.query_one("#cmd-input", Input)
        inp.value = "/steer "
        inp.focus()

    def action_gate_action(self) -> None:
        self._run_line("/gate prepare")

    def action_toggle_split(self) -> None:
        right = self.query_one("#task_right", Vertical)
        right.toggle_class("hidden")

    def action_open_browser(self) -> None:
        try:
            self.client.open_browser()
            self.notify("Opened Browser Cockpit.")
        except Exception as exc:
            self.notify(str(exc), severity="error")

    def action_pick_planner(self) -> None:
        choices = [(k, f"{lbl} ({cli}:{mdl})") for k, (lbl, cli, mdl) in LANES.items()]

        def done(val: str | None) -> None:
            if val:
                self._run_line(f"/planner {val}")

        self.push_screen(PickerModal("Select Planner Lane", choices), done)

    def action_pick_builder(self) -> None:
        choices = [(k, f"{lbl} ({cli}:{mdl})") for k, (lbl, cli, mdl) in WORKERS.items()]

        def done(val: str | None) -> None:
            if val:
                self._run_line(f"/worker {val}")

        self.push_screen(PickerModal("Select Builder Lane", choices), done)

    def action_pick_mode(self) -> None:
        task = self._status.get("task") or {}

        if not task.get("task_id"):
            def prepare(mode: str | None) -> None:
                if mode is None:
                    return
                inp = self.query_one("#cmd-input", Input)
                draft = inp.value
                for prefix in ("/auto ", "/goal "):
                    if draft.startswith(prefix):
                        draft = draft[len(prefix):]
                        break
                inp.value = ("" if mode == "manual" else f"/{mode} ") + draft
                inp.cursor_position = len(inp.value)
                inp.focus()

            self.push_screen(PickerModal("Start a task", [
                ("manual", "Plan first · wait for approval"),
                ("auto", "Automatic · one unattended pass"),
                ("goal", "Goal · retry until verified (add --check command)"),
            ], "This edits your draft. Press Enter in the prompt to send."), prepare)
            return

        def done(res: dict | None) -> None:
            if res is None:
                return
            if task.get("task_id"):
                try:
                    self.client.task_action(task["task_id"], "mode", res)
                    self.notify(f"Mode set to {res['mode'] or 'manual'}.")
                    self._refresh_status_only()
                except Exception as exc:
                    self.notify(str(exc), severity="error")

        self.push_screen(ModeModal(mode=str(task.get("mode") or ""), max_rounds=int((task.get("auto") or {}).get("max_rounds") or 8)), done)

    def action_edit_check(self) -> None:
        task = self._status.get("task") or {}

        def done(val: str | None) -> None:
            if val is not None and val:
                self._run_line(f"/check {val}")

        self.push_screen(CheckEditorModal(str(task.get("check_cmd") or "")), done)

    def action_file_picker(self) -> None:
        def done(rel: str | None) -> None:
            if rel:
                inp = self.query_one("#cmd-input", Input)
                inp.value = (inp.value + f" @{rel}").strip()
                inp.focus()

        self.push_screen(FilePickerModal(self.project_dir), done)

    def action_pick_theme(self) -> None:
        choices = [(name, name) for name in THEME_NAMES]

        def done(name: str | None) -> None:
            if name and name in THEMES:
                self._set_theme(name)

        self.push_screen(PickerModal("Select Cockpit Theme", choices), done)

    def _set_theme(self, name: str) -> None:
        if name in THEMES:
            self._theme_idx = THEME_NAMES.index(name)
            self.theme = name
            self._save_theme(name)
            self.notify(f"Theme set to {name}")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        info = self._action_map.get(event.button.id or "")
        if not info:
            return
        act, meta = info
        tid = meta.get("tid")
        if not tid:
            return
        try:
            if act == "revise":
                inp = self.query_one("#cmd-input", Input)
                if not inp.value.startswith("/revise "):
                    inp.value = "/revise " + inp.value
                inp.cursor_position = len(inp.value)
                inp.focus()
                return
            body = {"program": meta["program"]} if act == "allow-program" else {}
            result = self.client.task_action(tid, act, body)
            if act == "gate-attach" and not result.get("attached"):
                self.notify("Gate was not attached. Review the checks in Task.", severity="warning")
            else:
                self.notify(f"{act} sent.")
            self._refresh_status_only()
        except Exception as exc:
            self.notify(str(exc), severity="error")

    def on_key(self, event: Key) -> None:
        inp = self.focused
        if not isinstance(inp, Input) or inp.id != "cmd-input":
            return
        menu = self.query_one("#slash_suggestions", OptionList)
        if not menu.has_class("hidden"):
            if event.key == "escape":
                menu.add_class("hidden")
            elif event.key == "tab":
                menu.action_select()
            elif event.key in ("up", "down"):
                menu.action_cursor_up() if event.key == "up" else menu.action_cursor_down()
            else:
                return
        elif event.key in ("up", "down") and self._history:
            if self._history_idx == -1:
                self._draft = inp.value
            delta = 1 if event.key == "up" else -1
            self._history_idx = max(-1, min(len(self._history) - 1, self._history_idx + delta))
            inp.value = self._draft if self._history_idx < 0 else self._history[-1 - self._history_idx]
            inp.cursor_position = len(inp.value)
        else:
            return
        event.stop()
        event.prevent_default()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id != "cmd-input":
            return
        val = event.value
        ol = self.query_one("#slash_suggestions", OptionList)
        if val.startswith("/") and " " not in val:
            matches = [(cmd, desc) for cmd, desc in SLASH_COMMANDS if cmd.startswith(val.lower())]
            if matches:
                ol.clear_options()
                ol.add_options([Option(f"{cmd:<12} {desc}", id=cmd) for cmd, desc in matches])
                ol.highlighted = 0
                ol.remove_class("hidden")
                return
        ol.add_class("hidden")

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option_list.id == "slash_suggestions" and event.option.id:
            inp = self.query_one("#cmd-input", Input)
            inp.value = str(event.option.id) + " "
            inp.cursor_position = len(inp.value)
            event.option_list.add_class("hidden")
            inp.focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "cmd-input":
            return
        text = event.value.strip()
        event.input.value = ""
        self.query_one("#slash_suggestions", OptionList).add_class("hidden")
        if text:
            if not self._history or self._history[-1] != text:
                self._history.append(text)
                del self._history[:-100]
            self._history_idx = -1
            self._run_line(text)

    def _run_line(self, text: str) -> None:
        low = text.strip().lower()
        if low == "/quit":
            self.exit()
            return
        if low == "/gui":
            self.action_open_browser()
            return
        if low.startswith("/theme"):
            _, _, arg = text.strip().partition(" ")
            name = arg.strip()
            if name in THEMES:
                self._set_theme(name)
            elif not name:
                self._theme_idx = (self._theme_idx + 1) % len(THEME_NAMES)
                self._set_theme(THEME_NAMES[self._theme_idx])
            else:
                self.notify(f"Unknown theme '{name}'.", severity="warning")
            return
        try:
            res = self.client.post_prompt(text)
            self.notify(str(res.get("message") or res.get("action") or "OK")[:160])
            self._refresh_status_only()
        except Exception as exc:
            self.notify(str(exc), severity="error")

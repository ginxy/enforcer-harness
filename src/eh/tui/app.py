"""Native Textual Cockpit TUI for Enforcer Harness v2.

Connects directly to the local loopback cockpit server over real-time SSE (/events)
and JSON REST endpoints — eliminating Hermes, startup latency, and polling lag.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from rich import box
from rich.console import Group
from rich.markdown import Markdown
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.widgets import Button, Footer, Input, OptionList, Static, TabbedContent, TabPane
from textual.widgets.option_list import Option

from eh.tui.client import CockpitClient
from eh.tui.themes import CURATED_THEMES, DEFAULT_THEME_NAME, OBSIDIAN_IRIS_THEME, PALETTE
from eh.tui.modals import (
    CheckEditorModal,
    DraftWorkbenchModal,
    FilePickerModal,
    ModeModal,
    PickerModal,
    TurnInspectorModal,
)
from eh.tui.state import (
    MODE_NAMES,
    SLASH_COMMANDS,
    clock_str,
    gate_missing,
    plain_error,
    project_auto,
    project_busy,
    project_gate,
    project_label,
    project_message,
    project_now,
    project_progress,
    project_rounds,
    project_stages,
    project_streams,
)

CONSULTANT_CATALOGS = [
    ("stuck", "Stuck (no matching enforcer row)"),
    ("off-table", "Off-table action refusal"),
    ("handover", "Handover packet completeness"),
    ("memory", "Memory decay admission"),
    ("mcp-miss", "MCP unknown route miss"),
    ("rego-unknown", "Rego UNKNOWN block"),
    ("completion", "Completion claim evidence check"),
    ("session", "Session rotation check"),
    ("split", "Split orchestrator denial"),
    ("lane", "Lane selection"),
    ("draft-seal", "Monotone draft auto-seal"),
]


class StateUpdated(Message):
    """Posted from the background SSE thread when /events delivers a fresh snapshot."""

    def __init__(self, snapshot: dict):
        super().__init__()
        self.snapshot = snapshot


class StreamError(Message):
    def __init__(self, error: str):
        super().__init__()
        self.error = error


class EnforcerTuiApp(App):
    """Purpose-built, zero-Hermes Textual Cockpit for Enforcer Harness v2."""

    CSS_PATH = "theme.tcss"
    TITLE = "Enforcer Harness v2"

    BINDINGS = [
        Binding("ctrl+y", "primary_approve", "Approve/Continue", priority=True),
        Binding("ctrl+g", "gate_action", "Gate", priority=True),
        Binding("ctrl+a", "allow_program", "Allow Prog", priority=True),
        Binding("ctrl+r", "resolve_or_revise", "Fix Plan", priority=True),
        Binding("ctrl+s", "steer_prompt", "Steer", priority=True),
        Binding("ctrl+x", "stop_turn", "Stop", priority=True),
        Binding("ctrl+t", "edit_check", "Check Cmd", priority=True),
        Binding("ctrl+o", "open_file_picker", "@File", priority=True),
        Binding("ctrl+b", "open_browser", "Browser", priority=True),
        Binding("ctrl+backslash", "toggle_side_panel", "Split", priority=True),
        Binding("f2", "pick_planner", "Planner"),
        Binding("f3", "pick_builder", "Builder"),
        Binding("f4", "pick_mode", "Mode"),
        Binding("f5", "run_or_refresh", "Check/Refresh"),
        Binding("f6", "pick_theme", "Theme"),
        Binding("alt+1", "tab_1", "Task", show=False, priority=True),
        Binding("alt+2", "tab_2", "Diff", show=False, priority=True),
        Binding("alt+3", "tab_3", "Safeguards", show=False, priority=True),
        Binding("alt+4", "tab_4", "Rules/LiH", show=False, priority=True),
        Binding("alt+5", "tab_5", "Memory", show=False, priority=True),
        Binding("alt+6", "tab_6", "Accounts", show=False, priority=True),
        Binding("ctrl+q", "quit_app", "Quit", priority=True),
    ]

    def __init__(
        self,
        origin: str,
        *,
        run: str = "intact",
        open_task: str = "",
        initial_planner: str = "",
        initial_worker: str = "",
        initial_theme: str = "",
    ):
        super().__init__()
        self.client = CockpitClient(origin, run=run)
        self.evidence_run = run
        self.selected_task: str = open_task or ""
        self.fresh_task: bool = False
        self.planner: str = initial_planner
        self.worker: str = initial_worker
        self._initial_theme: str = initial_theme or DEFAULT_THEME_NAME
        self.check_cmd: str = ""
        self.observed_plan: str = ""
        self._observed_plan_sig: tuple | None = None
        self._user_edited_check: bool = False
        self.run_mode: str = ""
        self.run_attempts: int = 8
        self.goal_check: str = ""
        self.require_gate: bool = False

        self.state: dict | None = None
        self.diff_data: dict | None = None
        self.inside_data: dict | None = None
        self.accounts_data: dict | None = None
        self.memory_data: dict | None = None
        self.api_data: dict | None = None

        self.voice_filter: str = "all"
        self.only_refused: bool = False
        self.system_notes: list[str] = []
        self.prompt_history: list[str] = []
        self.history_cursor: int = -1
        self.last_error: str = ""
        self._last_diff_sig: tuple | None = None
        self._pending_actions: dict[str, dict] = {}
        self._now_action_seq: int = 0
        self._shutdown_requested: bool = False

    def compose(self) -> ComposeResult:
        with Vertical(id="top_bar"):
            with Horizontal(id="brand_row"):
                yield Static("⚡ Enforcer Harness v2", id="brand_title")
                yield Static("Connecting to cockpit…", id="project_path")
                yield Static("", id="pulse_badge")
            with Horizontal(id="stage_row"):
                yield Static("", id="stage_rail")
                yield Static("", id="lane_badges")

        with Vertical(id="now_banner", classes="tone-you"):
            yield Static("What do you want done?", id="now_title")
            yield Static("Connecting…", id="now_text")
            yield Horizontal(id="now_actions")

        with TabbedContent(id="main_tabs"):
            with TabPane("1 Task & Stream", id="tab_task"):
                with Horizontal(id="filter_row"):
                    yield Button("All", id="flt_all", variant="primary")
                    yield Button("You", id="flt_user")
                    yield Button("Planner", id="flt_agent")
                    yield Button("Builder", id="flt_builder")
                    yield Button("Harness", id="flt_note")
                    yield Button("History", id="btn_history")
                    yield Button("New Task", id="btn_new_task")
                    yield Button("Inspect Turn", id="btn_inspect_turn")
                with Horizontal(id="task_body"):
                    with Vertical(id="task_left"):
                        with VerticalScroll(id="plan_card", classes="hidden"):
                            yield Static("", id="plan_card_body")
                        with VerticalScroll(id="live_stream_box", classes="hidden"):
                            yield Static("", id="live_stream_body")
                        with VerticalScroll(id="conversation_scroll"):
                            yield Static("Ready. Describe your task below.", id="conversation_body")
                    with Vertical(id="task_right"):
                        yield Static("Live Tool & Safeguard Feed", classes="section_title")
                        with VerticalScroll(id="side_ticker_scroll"):
                            yield Static("No activity yet.", id="side_ticker_body")

            with TabPane("2 Diff & Scope", id="tab_diff"):
                with Horizontal(classes="toolbar_row"):
                    yield Button("Refresh Diff [F5]", id="btn_refresh_diff", variant="primary")
                    yield Static("", id="diff_summary_lbl")
                with VerticalScroll(classes="scroll_pane"):
                    yield Static("No file changes recorded yet.", id="diff_body")

            with TabPane("3 Safeguards & Activity", id="tab_safeguards"):
                with Horizontal(classes="toolbar_row"):
                    yield Button("Refresh", id="btn_refresh_inside", variant="primary")
                    yield Button("Only Refused & Undone: OFF", id="btn_toggle_refused")
                    yield Button("Show Agents", id="btn_show_agents")
                with VerticalScroll(classes="scroll_pane"):
                    yield Static("Loading safeguard telemetry…", id="safeguards_body")

            with TabPane("4 Rules, LiH & Drafts", id="tab_rules"):
                with Horizontal(classes="toolbar_row"):
                    yield Button("Require Gate", id="btn_gate_require")
                    yield Button("Prepare Gate [Ctrl+G]", id="btn_gate_prepare")
                    yield Button("Attach Gate", id="btn_gate_attach", variant="primary")
                    yield Button("Draft / Preview / Seal Workbench", id="btn_open_drafts")
                    yield Button("Refresh", id="btn_refresh_rules")
                with VerticalScroll(classes="scroll_pane"):
                    yield Static("Loading sealed rules & teeth table…", id="rules_body")

            with TabPane("5 Memory & Consultant", id="tab_memory"):
                with Horizontal(classes="toolbar_row"):
                    yield Input(placeholder="Search memory or enter text to remember…", id="mem_input")
                    yield Button("Search", id="btn_mem_search", variant="primary")
                    yield Button("Remember", id="btn_mem_add")
                with Horizontal(classes="toolbar_row"):
                    yield Button("Start Node", id="btn_mem_start")
                    yield Button("Probe Qwen3-4B Consultant", id="btn_probe_cpu")
                with VerticalScroll(classes="scroll_pane"):
                    yield Static("Loading 3-tier memory & CPU consultant…", id="memory_body")

            with TabPane("6 Accounts", id="tab_accounts"):
                with Horizontal(classes="toolbar_row"):
                    yield Button("Refresh Status", id="btn_acc_refresh", variant="primary")
                    yield Button("Sign In: agy", id="btn_login_agy")
                    yield Button("Sign In: grok", id="btn_login_grok")
                    yield Button("Sign In: codex", id="btn_login_codex")
                    yield Button("Sign In: claude", id="btn_login_claude")
                with VerticalScroll(classes="scroll_pane"):
                    yield Static("Checking installed subscription CLIs…", id="accounts_body")

        yield OptionList(id="slash_suggestions", classes="hidden", markup=False)

        with Vertical(id="composer_bar"):
            with Horizontal(id="composer_row"):
                yield Input(
                    placeholder="Type your task, feedback, /command, or @file (F2 Planner · F3 Builder · F4 Mode)",
                    id="prompt_input",
                )
                yield Button("Send", id="send_btn", variant="primary")
            yield Static(
                "Enter Send · Up/Down choose /cmd · Click a command · Tab Complete · Ctrl+O @file · Ctrl+Y Approve · F6 Theme",
                id="composer_hint",
            )

        yield Footer()

    # ── Lifecycle & Live SSE Connection ────────────────────────────────────────

    def on_mount(self) -> None:
        self.register_theme(OBSIDIAN_IRIS_THEME)
        target_theme = self._initial_theme or DEFAULT_THEME_NAME
        if target_theme in self.available_themes:
            self.theme = target_theme
        else:
            self.theme = DEFAULT_THEME_NAME
        self._initial_sync()
        self.set_interval(1.0, self._tick_clock)
        self.query_one("#prompt_input", Input).focus()

    def on_unmount(self) -> None:
        self.client.stop_sse()

    def _initial_sync(self) -> None:
        try:
            snap = self.client.get_project(self.selected_task or None, rules=True)
            self._apply_snapshot(snap)
        except Exception as exc:
            self.last_error = str(exc)
            self._render_all()
        self._restart_sse()

    def _restart_sse(self) -> None:
        target_id = None if self.fresh_task else (self.selected_task or None)

        def on_state(snap: dict) -> None:
            self.post_message(StateUpdated(snap))

        def on_err(msg: str) -> None:
            self.post_message(StreamError(msg))

        self.client.start_sse(target_id, on_state, on_err)

    def on_state_updated(self, message: StateUpdated) -> None:
        self.last_error = ""
        self._apply_snapshot(message.snapshot)

    def on_stream_error(self, message: StreamError) -> None:
        self.last_error = f"SSE reconnecting: {message.error}"
        self._render_header_and_now()

    def _tick_clock(self) -> None:
        job = self._job()
        if job and (project_busy(job.get("phase")) or job.get("reply_pending")):
            self._render_header_and_now()

    # ── State & Rendering ──────────────────────────────────────────────────────

    def _job(self) -> dict | None:
        if self.fresh_task or not self.state:
            return None
        return self.state.get("job")

    def _lane_name(self, key: str | None) -> str:
        if not key:
            return "Unassigned"
        if self.state:
            for row in [*(self.state.get("lanes") or []), *(self.state.get("workers") or [])]:
                if row.get("id") == key:
                    return f"{row.get('name')} ({row.get('model')})"
        return key

    def _ensure_default_lanes(self, snap: dict) -> None:
        installed_lanes = [x["id"] for x in (snap.get("lanes") or []) if x.get("installed")]
        installed_workers = [x["id"] for x in (snap.get("workers") or []) if x.get("installed")]
        if not self.planner and installed_lanes:
            self.planner = installed_lanes[0]
        if not self.worker:
            default_w = "neon-worker" if self.planner == "neon" else self.planner
            if default_w in installed_workers:
                self.worker = default_w
            elif installed_workers:
                self.worker = installed_workers[0]

    def _apply_snapshot(self, snap: dict) -> None:
        self.state = snap
        job = self._job()
        # Same task, models already chosen: a mode refresh must not replace them.
        keep_models = bool(
            job
            and self.selected_task
            and job.get("id") == self.selected_task
            and self.planner
            and self.worker
        )
        if not keep_models:
            self._ensure_default_lanes(snap)
        if job:
            self.selected_task = job.get("id") or self.selected_task
            if not keep_models:
                if job.get("lane"):
                    self.planner = job["lane"]
                if job.get("worker"):
                    self.worker = job["worker"]
                elif self.planner and not self.worker:
                    self.worker = "neon-worker" if self.planner == "neon" else self.planner
            plan_sig = (job.get("id"), job.get("plan"), job.get("check_cmd"))
            if job.get("plan") and plan_sig != self._observed_plan_sig:
                if job.get("plan") != self.observed_plan or not self._user_edited_check:
                    self.check_cmd = job.get("check_cmd") or ""
                    self._user_edited_check = False
                self.observed_plan = job["plan"]
                self._observed_plan_sig = plan_sig
            # Auto-refresh diff when phase/revision advances after a build or check
            diff_sig = (job.get("id"), job.get("revision"), job.get("phase"))
            if diff_sig != self._last_diff_sig and job.get("phase") in (
                "Worker finished", "Check passed", "Check failed", "Gate DONE", "Gate BLOCKED", "Stopped", "Worker blocked"
            ):
                self._last_diff_sig = diff_sig
                self._refresh_diff(quiet=True)
        self._render_all()

    def _render_all(self) -> None:
        self._render_header_and_now()
        self._render_task_tab()
        active_tab = self.query_one("#main_tabs", TabbedContent).active
        if active_tab == "tab_diff" and self.diff_data is None:
            self._refresh_diff(quiet=True)
        elif active_tab == "tab_safeguards":
            self._refresh_inside(quiet=True)
        elif active_tab == "tab_rules":
            self._render_rules_tab()
        elif active_tab == "tab_memory" and self.memory_data is None:
            self._refresh_memory(quiet=True)
        elif active_tab == "tab_accounts" and self.accounts_data is None:
            self._refresh_accounts(fresh=False)

    def _render_header_and_now(self) -> None:
        job = self._job()
        progress = project_progress(job)
        auto = project_auto(job)

        proj_str = (self.state or {}).get("project") or "Connecting to cockpit…"
        self.query_one("#project_path", Static).update(proj_str)

        pulse = self.query_one("#pulse_badge", Static)
        if self.last_error:
            pulse.update(Text(f"⚠ {self.last_error}", style=f"bold {PALETTE['error']}"))
        elif progress["active"]:
            style = f"bold {PALETTE['error']}" if progress["stale"] else f"bold {PALETTE['accent']}"
            pulse.update(Text(f"◉ {progress['live']}", style=style))
        else:
            pulse.update(Text("● SSE live", style=PALETTE["success"]))

        # Stage rail
        rail = Text()
        stages = project_stages(job)
        for i, (label, st) in enumerate(stages):
            if i:
                rail.append(" ─── ", style=PALETTE["subtle"])
            icon, style = {
                "done": ("●", f"bold {PALETTE['success']}"),
                "active": ("◉", f"bold {PALETTE['accent']}"),
                "blocked": ("✕", f"bold {PALETTE['error']}"),
                "pending": ("○", PALETTE["muted"]),
            }[st]
            rail.append(f"{icon} {label}", style=style)
        self.query_one("#stage_rail", Static).update(rail)

        mode_str = auto["label"] if auto["on"] else MODE_NAMES.get(self.run_mode, "Step by step")
        lane_txt = Text()
        lane_txt.append("Planner ", style=PALETTE["muted"])
        lane_txt.append(self.planner or "none", style=f"bold {PALETTE['planner']}")
        lane_txt.append("  ·  Builder ", style=PALETTE["muted"])
        lane_txt.append((job.get("worker") if job and job.get("phase") == "Executing" else self.worker) or "none", style=f"bold {PALETTE['builder']}")
        lane_txt.append("  ·  Mode ", style=PALETTE["muted"])
        lane_txt.append(mode_str, style=f"bold {PALETTE['consultant']}" if auto["on"] else PALETTE["secondary"])
        self.query_one("#lane_badges", Static).update(lane_txt)

        # Now banner
        what = project_now(job, progress)
        if progress["active"] and (job or {}).get("cancelled"):
            what = {
                **what,
                "title": "Stopping to replan with your correction…" if job.get("steering") else "Stopping…",
                "actions": [],
            }
        banner = self.query_one("#now_banner", Vertical)
        for cls in ("tone-work", "tone-you", "tone-done", "tone-bad"):
            banner.remove_class(cls)
        banner.add_class(f"tone-{what['tone']}")
        self.query_one("#now_title", Static).update(what["title"])
        detail = what["text"]
        if progress["active"] and progress["operation"]:
            detail = f"Right now: {progress['operation']}\n{detail}" if detail else f"Right now: {progress['operation']}"
        self.query_one("#now_text", Static).update(detail)

        # Rebuild dynamic action buttons only when action signature changes
        act_sig = [(a["id"], a["label"]) for a in what["actions"]]
        cur_sig = [(v["id"], v["label"]) for v in self._pending_actions.values()]
        if act_sig != cur_sig:
            bar = self.query_one("#now_actions", Horizontal)
            bar.remove_children()
            self._pending_actions.clear()
            self._now_action_seq += 1
            for act in what["actions"]:
                bid = f"now_{self._now_action_seq}_{act['id']}"
                self._pending_actions[bid] = act
                bar.mount(Button(act["label"], id=bid, variant="primary" if act.get("primary") else "default"))

    def _render_task_tab(self) -> None:
        job = self._job()
        spec = (job or {}).get("spec")

        # 1. Plan Card
        plan_box = self.query_one("#plan_card", VerticalScroll)
        if spec:
            plan_box.remove_class("hidden")
            waiting = job.get("phase") == "Plan ready"
            title = (
                "The Plan · waiting for your approval"
                if waiting
                else (
                    f"Approved Plan · builder {job['approval'].get('worker')}"
                    if job.get("approval")
                    else "The Plan"
                )
            )
            lines = [f"**Goal:** {spec.get('goal') or ''}", ""]
            steps = spec.get("steps") or []
            if steps:
                lines.append("**Steps:**")
                for idx, step in enumerate(steps, 1):
                    lines.append(f"{idx}. {step}")
                lines.append("")
            files = spec.get("files") or []
            lines.append("**Files the builder may change:** " + (", ".join(f"`{f}`" for f in files) if files else "_None_"))
            obs = spec.get("obligations") or []
            if obs:
                lines.append("**Done when:** " + " · ".join(obs))
            chk = job.get("check_cmd") or self.check_cmd
            lines.append(f"**Independent check:** `{chk}`" if chk else "**Independent check:** _None set (Ctrl+T to add)_")
            lines.append(f"**Sealed rules:** {project_gate(job)}")
            self.query_one("#plan_card_body", Static).update(
                Panel(
                    Markdown("\n".join(lines)),
                    title=title,
                    border_style=PALETTE["warning"] if waiting else PALETTE["success"],
                    box=box.ROUNDED,
                    padding=(0, 1),
                )
            )
        else:
            plan_box.add_class("hidden")

        # 2. Live Streaming Box
        stream_box = self.query_one("#live_stream_box", VerticalScroll)
        streams = project_streams(job)
        if streams or (job and (project_busy(job.get("phase")) or job.get("reply_pending"))):
            stream_box.remove_class("hidden")
            renderables = []
            if streams:
                for label, body in streams:
                    tail = body[-4000:] if len(body) > 4000 else body
                    renderables.append(
                        Panel(
                            Markdown(tail),
                            title=f"◉ {label} · live",
                            border_style=PALETTE["accent"],
                            box=box.ROUNDED,
                            padding=(0, 1),
                        )
                    )
            else:
                who = "Builder" if (job or {}).get("phase") == "Executing" else "Planner"
                renderables.append(Text(f"◉ {who} is working… waiting for first output token.", style=PALETTE["accent"]))
            self.query_one("#live_stream_body", Static).update(Group(*renderables))
            stream_box.scroll_end(animate=False)
        else:
            stream_box.add_class("hidden")

        # 3. Conversation & Rounds Log
        conv_renderables = []
        if job:
            rounds = project_rounds(job)
            if len(rounds) > 1:
                r_txt = Text("Rounds: ", style=f"bold {PALETTE['secondary']}")
                for r in rounds:
                    st = {
                        "done": PALETTE["success"],
                        "active": PALETTE["accent"],
                        "blocked": PALETTE["error"],
                        "pending": PALETTE["warning"],
                    }.get(r["tone"], PALETTE["surface"])
                    r_txt.append(f"[R{r['round']} {r['label']} {r['took']}] ", style=st)
                conv_renderables.append(r_txt)

            msgs = job.get("messages") or []
            for m in msgs:
                fmt = project_message(m, job)
                if self.voice_filter != "all" and fmt["kind"] != self.voice_filter:
                    continue
                stamp = clock_str(m.get("stamp"))
                rd = f" · R{m['round']}" if m.get("round") else ""
                border = {
                    "user": PALETTE["user"],
                    "builder": PALETTE["builder"],
                    "agent": PALETTE["planner"],
                    "note": PALETTE["muted"],
                }.get(fmt["kind"], PALETTE["subtle"])
                if fmt["kind"] == "note":
                    conv_renderables.append(Text(f"  {stamp}{rd} · {fmt['text']}", style=f"italic {PALETTE['muted']}"))
                else:
                    conv_renderables.append(
                        Panel(
                            Markdown(fmt["text"]),
                            title=f"{fmt['who']}{rd} · {stamp}",
                            title_align="left",
                            border_style=border,
                            box=box.ROUNDED,
                            padding=(0, 1),
                        )
                    )
        for note in self.system_notes[-10:]:
            conv_renderables.append(
                Panel(
                    Text(note),
                    title="Terminal",
                    title_align="left",
                    border_style=PALETTE["consultant"],
                    box=box.ROUNDED,
                    padding=(0, 1),
                )
            )

        if not conv_renderables:
            installed = [x["id"] for x in ((self.state or {}).get("lanes") or []) if x.get("installed")]
            welcome = (
                "No messages in this task yet.\n\n"
                "• Type what you want done and press **Enter** — nothing changes until you approve.\n"
                "• Press **Ctrl+O** (or type `@`) to attach project files.\n"
                "• Press **F2** to switch Planner, **F3** to switch Builder, **F4** for Auto/Goal mode.\n"
                "• Type `/help` for all commands or switch tabs (`Alt+2` Diff · `Alt+3` Safeguards · `Alt+4` Rules/LiH · `Alt+5` Memory · `Alt+6` Accounts)."
            )
            if self.state and not installed:
                welcome = "**No subscription CLIs detected on PATH.** Open Tab `[6] Accounts` or install/sign in to `agy`, `grok`, `codex`, or `claude`."
            conv_renderables.append(Markdown(welcome))

        self.query_one("#conversation_body", Static).update(Group(*conv_renderables))

        # 4. Side Live Tool & Safeguard Ticker
        events = (job or {}).get("events") or []
        ticker_lines = Text()
        if not events:
            ticker_lines.append("Waiting for agent tool calls and safeguard events…", style="dim")
        else:
            for ev in reversed(events[-35:]):
                msg = ev.get("message") or ""
                if msg.startswith("Assistant · {"):
                    continue
                t = clock_str(ev.get("stamp"))
                if msg.startswith(("Tool refused", "Undone · ", "Program refused")):
                    badge, style = "⊘ ", f"bold {PALETTE['error']}"
                elif msg.startswith(("Handover integrity", "Independent project check")):
                    badge, style = "✔ ", f"bold {PALETTE['success']}"
                elif msg.startswith("Tool · "):
                    badge, style = "✦ ", PALETTE["accent"]
                elif msg.startswith("Program "):
                    badge, style = "◆ ", PALETTE["warning"]
                else:
                    badge, style = "· ", PALETTE["surface"]
                ticker_lines.append(f"{t} ", style=PALETTE["muted"])
                ticker_lines.append(badge + msg + "\n", style=style)
        self.query_one("#side_ticker_body", Static).update(ticker_lines)

    # ── Secondary Tabs (Diff, Safeguards, Rules/LiH, Memory/CPU, Accounts) ────

    def _refresh_diff(self, quiet: bool = False) -> None:
        try:
            self.diff_data = self.client.get_diff(None if self.fresh_task else (self.selected_task or None))
            self._render_diff_tab()
        except Exception as exc:
            if not quiet:
                self._say(f"Diff error: {exc}")

    def _render_diff_tab(self) -> None:
        data = self.diff_data
        if not data:
            self.query_one("#diff_body", Static).update("Press Refresh Diff [F5] to inspect working-tree changes.")
            return
        s = data.get("summary") or {}
        self.query_one("#diff_summary_lbl", Static).update(
            f"Source: {data.get('source')} · Changed: {s.get('changed_count', 0)} "
            f"(in scope: {s.get('in_scope_count', 0)}, unscoped: {s.get('unscoped_count', 0)}) · "
            f"Undone/Put Back: {s.get('undone_count', 0)} · +{s.get('added_total', 0)} / -{s.get('removed_total', 0)}"
        )
        parts = []
        files = data.get("files") or []
        if files:
            tbl = Table(title="Working-Tree Changes", expand=True)
            tbl.add_column("Status", width=6)
            tbl.add_column("Scope", width=11)
            tbl.add_column("File")
            tbl.add_column("+/-", justify="right", width=12)
            for f in files:
                scope_lbl = f"[{PALETTE['success']}]in scope[/{PALETTE['success']}]" if f["scope"] == "in_scope" else f"[{PALETTE['warning']}]unscoped[/{PALETTE['warning']}]"
                tbl.add_row(f["status"], scope_lbl, f["path"], f"[{PALETTE['success']}]+{f['added']}[/{PALETTE['success']}] [{PALETTE['error']}]-{f['removed']}[/{PALETTE['error']}]")
            parts.append(tbl)
            for f in files:
                if f.get("diff"):
                    parts.append(
                        Panel(
                            Syntax(f["diff"], "diff", theme=PALETTE["syntax_theme"], word_wrap=True),
                            title=f"{f['status']} · {f['path']} ({f['scope']})",
                            title_align="left",
                            border_style=PALETTE["success"] if f["scope"] == "in_scope" else PALETTE["warning"],
                            box=box.ROUNDED,
                        )
                    )
        else:
            parts.append(Text("Working tree is clean relative to last snapshot / HEAD.", style=PALETTE["muted"]))

        undone = data.get("undone") or []
        if undone:
            parts.append(Text("\nPut Back / Undone Unauthorized Edits (kept in undone/):", style=f"bold {PALETTE['error']}"))
            for u in undone:
                parts.append(
                    Panel(
                        Syntax(u.get("diff") or "(binary)", "diff", theme=PALETTE["syntax_theme"], word_wrap=True),
                        title=f"UNDONE · {u['path']} · {u['lane']} ({u['generation']})",
                        title_align="left",
                        border_style=PALETTE["error"],
                        box=box.ROUNDED,
                    )
                )
        self.query_one("#diff_body", Static).update(Group(*parts))

    def _refresh_inside(self, quiet: bool = False) -> None:
        try:
            self.inside_data = self.client.get_inside(None if self.fresh_task else (self.selected_task or None))
            self._render_safeguards_tab()
        except Exception as exc:
            if not quiet:
                self._say(f"Safeguards load failed: {exc}")

    def _render_safeguards_tab(self) -> None:
        data = self.inside_data
        job = self._job()
        parts = []
        if data:
            rules_info = data.get("rules") or {}
            activity = data.get("activity") or {}
            counts = activity.get("counts") or {}
            tbl = Table(title="Three Safeguards in Force", expand=True)
            tbl.add_column("Layer", width=26)
            tbl.add_column("Status")
            for row in rules_info.get("safeguards") or []:
                if isinstance(row, dict):
                    tbl.add_row(str(row.get("name") or row.get("layer") or ""), str(row.get("detail") or row.get("status") or ""))
                elif isinstance(row, (list, tuple)) and len(row) >= 2:
                    tbl.add_row(str(row[0]), str(row[1]))
            if not tbl.row_count:
                tbl.add_row("1. Rules of the turn", f"Mode: {rules_info.get('mode') or 'read'}")
                tbl.add_row("2. PreToolUse hook", str(rules_info.get("hook") or "Self-tested before agy/claude turns"))
                tbl.add_row("3. Out-of-tree snapshot", str(rules_info.get("snapshot") or "Records watched files and restores outside writes"))
            parts.append(tbl)

            parts.append(
                Text(
                    f"\nActivity Counters · Allowed: {counts.get('allowed', 0)} · "
                    f"Refused: {counts.get('refused', 0)} · Put back: {counts.get('undone', 0)} · "
                    f"MCP calls: {counts.get('mcp', 0)}",
                    style="bold cyan",
                )
            )
            mcp_info = data.get("mcp") or {}
            if mcp_info.get("routes"):
                parts.append(Text("Sealed MCP Server (eh): " + ", ".join(r.get("name", str(r)) if isinstance(r, dict) else str(r) for r in mcp_info["routes"]), style="dim"))

        events = (job or {}).get("events") or []
        if self.only_refused:
            events = [e for e in events if re.match(r"^(Tool refused|Undone|Program refused)", e.get("message") or "")]
        ev_txt = Text("\nStep-by-step Log:\n", style="bold")
        for ev in reversed(events[-80:]):
            msg = ev.get("message") or ""
            st = "bold red" if msg.startswith(("Tool refused", "Undone", "Program refused")) else "white"
            ev_txt.append(f"  {clock_str(ev.get('stamp'))}  {msg}\n", style=st)
        parts.append(ev_txt)
        self.query_one("#safeguards_body", Static).update(Group(*parts))

    def _render_rules_tab(self) -> None:
        job = self._job()
        parts = []
        parts.append(Text(f"Task Sealed Gate Status: {project_gate(job)}", style="bold cyan"))
        if job and job.get("authority"):
            parts.append(Text(f"Authority: {job.get('authority')}\nPin (SHA-256): {job.get('pin')}", style="green"))

        # Human-readable proposed gate draft
        if job and job.get("gate_draft") and not job.get("authority"):
            gd = job["gate_draft"]
            tbl = Table(title="Proposed Sealed Rules (Awaiting Your Review & Attach)", expand=True)
            tbl.add_column("Check", width=20)
            tbl.add_column("Target / Details")
            for chk in gd.get("checks") or []:
                tbl.add_row(str(chk.get("kind") or chk.get("id") or "check"), json.dumps(chk))
            parts.append(tbl)
            manual = gd.get("manual") or []
            if manual:
                parts.append(Panel("\n".join(f"• {item}" for item in manual), title="Human Review Checklist", border_style="yellow"))
            parts.append(Text(f"Prepared Folder: {gd.get('authority')}\nComputed Pin: {gd.get('pin')}", style="yellow"))

        # Live rule graph if attached
        rules = (job or {}).get("rules") or {}
        if rules.get("nodes"):
            rt = Table(title="Live Sealed Rule Verdicts", expand=True)
            rt.add_column("Rule ID", width=20)
            rt.add_column("Status", width=16)
            rt.add_column("Statement")
            for node in rules["nodes"]:
                st = str(node.get("status") or "Awaiting evidence")
                color = "green" if st.upper() == "PASS" else "red" if st.upper() in ("FAIL", "BLOCKED") else "yellow"
                rt.add_row(str(node.get("id")), f"[{color}]{st}[/{color}]", str(node.get("statement") or ""))
            parts.append(rt)

        # Gate decision / receipt
        if job and job.get("gate"):
            g = job["gate"]
            parts.append(
                Panel(
                    f"Phase: {g.get('phase')}\nDecision: {g.get('decision') or 'none'}\nReceipt: {g.get('receipt') or 'none (only written on PASS)'}",
                    title="LiH Gate Decision",
                    border_style="green" if g.get("phase") == "DONE" else "red",
                )
            )

        # Teeth table from evidence run
        try:
            if self.api_data is None:
                self.api_data = self.client.get_api(self.evidence_run)
        except Exception:
            self.api_data = None
        if self.api_data and self.api_data.get("teeth"):
            tt = Table(title=f"Enforcer Teeth Table (Evidence Run: {self.evidence_run})", expand=True)
            tt.add_column("Rule Row", width=22)
            tt.add_column("Status", width=12)
            tt.add_column("Enforcing Program")
            for row in self.api_data["teeth"]:
                prog = row.get("program") or "(gap — no refusing program yet)"
                st = row.get("status") or ("enforced" if row.get("program") else "gap")
                color = "green" if row.get("program") else "yellow"
                tt.add_row(str(row.get("id")), f"[{color}]{st}[/{color}]", str(prog))
            parts.append(tt)

        self.query_one("#rules_body", Static).update(Group(*parts))

    def _refresh_memory(self, query: str = "", quiet: bool = False) -> None:
        try:
            self.memory_data = self.client.get_memory(query)
            self.inside_data = self.client.get_inside(None if self.fresh_task else (self.selected_task or None))
            self._render_memory_tab(query)
        except Exception as exc:
            if not quiet:
                self._say(f"Memory load failed: {exc}")

    def _render_memory_tab(self, query: str = "", probe_result: dict | None = None) -> None:
        parts = []
        mem_inside = (self.inside_data or {}).get("memory") or {}
        standing = mem_inside.get("standing") or mem_inside.get("items") or []
        st_tbl = Table(title="1. Standing Notes (Keeper · Top 5 injected into every turn)", expand=True)
        st_tbl.add_column("ID", width=14)
        st_tbl.add_column("Class", width=12)
        st_tbl.add_column("Text")
        for item in standing[:12]:
            if isinstance(item, dict):
                st_tbl.add_row(str(item.get("id", "")), str(item.get("kind", "")), str(item.get("text", "")))
        if not st_tbl.row_count:
            st_tbl.add_row("—", "—", "No standing notes stored yet.")
        parts.append(st_tbl)

        m = self.memory_data or {}
        mode_str = "hybrid RRF (BM25 + embeddings)" if m.get("mode") == "hybrid-rrf" else "keyword BM25"
        status_line = f"OpenSearch Node: {'UP · ' + mode_str if m.get('up') else 'DOWN / starting (turns still run)'}"
        if m.get("waiting"):
            status_line += f" · {m['waiting']} queued in outbox"
        parts.append(Text("\n2. Project Memory (" + status_line + ")", style="bold cyan"))
        hits = m.get("hits") or []
        if hits:
            ht = Table(title=f"Matches for '{query}'" if query else "Recent Project Memories", expand=True)
            ht.add_column("ID", width=16)
            ht.add_column("Kind", width=12)
            ht.add_column("Summary")
            for h in hits[:20]:
                ht.add_row(str(h.get("id", "")), str(h.get("kind", "")), str(h.get("title", "")).replace("\n", " ")[:140])
            parts.append(ht)
        else:
            parts.append(Text("No matching memories stored yet. Use /remember TEXT or the Remember button above.", style="dim"))

        if probe_result:
            parts.append(self._format_consultant_panel(probe_result))
        else:
            parts.append(Text("\n3. CPU Decision Model (Qwen3-4B Jev Consultant): Press 'Probe Qwen3-4B Consultant' above to inspect any of the 11 catalogs.", style="dim"))

        self.query_one("#memory_body", Static).update(Group(*parts))

    def _format_consultant_panel(self, res: dict) -> Panel:
        dec = res.get("decision") or res
        lines = [
            f"Catalog: {dec.get('catalog') or '?'}  ·  Chosen: {dec.get('choice') or dec.get('selected') or 'hold'}  ·  Latency: {dec.get('latency_s', '?')}s",
        ]
        dist = dec.get("distribution") or dec.get("scores") or {}
        if isinstance(dist, dict) and dist:
            lines.append("")
            for opt, val in sorted(dist.items(), key=lambda kv: -float(kv[1])):
                pct = max(0.0, min(1.0, float(val)))
                bar = "█" * int(round(pct * 24)) + "░" * (24 - int(round(pct * 24)))
                lines.append(f"  {opt:<18} {bar} {pct * 100:5.1f}%")
        else:
            lines.append(json.dumps(dec, indent=2))
        return Panel("\n".join(lines), title="Qwen3-4B CPU Decision Model Readout", border_style="magenta")

    def _refresh_accounts(self, fresh: bool = True) -> None:
        try:
            self.accounts_data = self.client.get_accounts(fresh=fresh)
            self._render_accounts_tab()
        except Exception as exc:
            self.query_one("#accounts_body", Static).update(f"Could not read accounts: {exc}")

    def _render_accounts_tab(self) -> None:
        providers = (self.accounts_data or {}).get("providers") or []
        tbl = Table(title="Subscription CLI Accounts (Zero API Keys Stored)", expand=True)
        tbl.add_column("ID", width=10)
        tbl.add_column("Vendor", width=22)
        tbl.add_column("Status", width=18)
        tbl.add_column("Details")
        for p in providers:
            if not p.get("installed"):
                st = "[red]Not installed[/red]"
            elif p.get("signed_in") is True:
                st = "[bold green]Signed in[/bold green]"
            elif p.get("signed_in") is False:
                st = "[yellow]Not signed in[/yellow]"
            else:
                st = "[cyan]Installed[/cyan]"
            tbl.add_row(str(p.get("id")), str(p.get("name")), st, str(p.get("detail") or ""))
        self.query_one("#accounts_body", Static).update(tbl)

    # ── Tab Switching & Button Events ──────────────────────────────────────────

    def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        tid = event.pane.id
        if tid == "tab_diff":
            self._refresh_diff(quiet=True)
        elif tid == "tab_safeguards":
            self._refresh_inside(quiet=True)
        elif tid == "tab_rules":
            self._render_rules_tab()
        elif tid == "tab_memory":
            self._refresh_memory(quiet=True)
        elif tid == "tab_accounts":
            self._refresh_accounts(fresh=False)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id or ""
        if bid in self._pending_actions:
            self._execute_now_action(self._pending_actions[bid])
            return
        if bid == "send_btn":
            inp = self.query_one("#prompt_input", Input)
            self._handle_submit(inp.value)
            inp.value = ""
            self._update_slash_suggestions("")
            inp.focus()
            return
        if bid.startswith("flt_"):
            self.voice_filter = bid.removeprefix("flt_")
            for name in ("all", "user", "agent", "builder", "note"):
                self.query_one(f"#flt_{name}", Button).variant = "primary" if name == self.voice_filter else "default"
            self._render_task_tab()
        elif bid == "btn_history":
            self._open_history_modal()
        elif bid == "btn_new_task":
            self._start_new_task()
        elif bid == "btn_inspect_turn":
            self._open_turn_inspector()
        elif bid == "btn_refresh_diff":
            self._refresh_diff()
        elif bid == "btn_refresh_inside":
            self._refresh_inside()
        elif bid == "btn_toggle_refused":
            self.only_refused = not self.only_refused
            event.button.label = f"Only Refused & Undone: {'ON' if self.only_refused else 'OFF'}"
            self._render_safeguards_tab()
        elif bid == "btn_show_agents":
            self._handle_slash("/agents", "")
        elif bid == "btn_gate_require":
            self._handle_slash("/gate", "require")
        elif bid == "btn_gate_prepare":
            self._handle_slash("/gate", "prepare")
        elif bid == "btn_gate_attach":
            self._handle_slash("/gate", "attach")
        elif bid == "btn_open_drafts":
            self.push_screen(DraftWorkbenchModal(self.client, self.evidence_run))
        elif bid == "btn_refresh_rules":
            self._poll_once()
            self._render_rules_tab()
        elif bid == "btn_mem_search":
            q = self.query_one("#mem_input", Input).value.strip()
            self._refresh_memory(q)
        elif bid == "btn_mem_add":
            txt = self.query_one("#mem_input", Input).value.strip()
            if txt:
                self._handle_slash("/remember", txt)
                self.query_one("#mem_input", Input).value = ""
                self._refresh_memory("")
        elif bid == "btn_mem_start":
            try:
                self.client.post_memory({"action": "start"})
                self._say("Starting OpenSearch memory node in background…")
                self._refresh_memory("")
            except Exception as exc:
                self._say(f"Memory node start failed: {exc}")
        elif bid == "btn_probe_cpu":
            self.push_screen(
                PickerModal("Probe CPU Decision Model (Qwen3-4B)", CONSULTANT_CATALOGS, "Choose a Jev catalog to measure:"),
                self._on_consultant_catalog_picked,
            )
        elif bid == "btn_acc_refresh":
            self._refresh_accounts(fresh=True)
        elif bid.startswith("btn_login_"):
            self._handle_slash("/login", bid.removeprefix("btn_login_"))

    def _on_consultant_catalog_picked(self, catalog: str | None) -> None:
        if not catalog:
            return
        try:
            res = self.client.post_action("decision", {"catalog": catalog}, run=self.evidence_run)
            self._render_memory_tab("", probe_result=res)
        except Exception as exc:
            self._say(f"Consultant probe failed: {exc}")

    # ── Composer Input, Slash Autocomplete & `@` File Picker ───────────────────

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id != "prompt_input":
            return
        val = event.value
        self._update_slash_suggestions(val)
        if val.endswith("@") and (len(val) == 1 or val[-2].isspace()):
            self.action_open_file_picker()

    def _slash_box(self) -> OptionList:
        return self.query_one("#slash_suggestions", OptionList)

    def _slash_list_open(self) -> bool:
        box = self._slash_box()
        return not box.has_class("hidden") and box.option_count > 0

    def _update_slash_suggestions(self, raw: str) -> None:
        box = self._slash_box()
        text = raw.lstrip()
        if not text.startswith("/") or " " in text:
            box.clear_options()
            box.add_class("hidden")
            return
        prefix = text.lower()
        matches = [c for c in SLASH_COMMANDS if c[0].startswith(prefix)]
        if not matches:
            box.clear_options()
            box.add_class("hidden")
            return
        box.clear_options()
        for cmd, args, desc in matches:
            label = cmd + (f" {args}" if args else "") + f"  — {desc}"
            box.add_option(Option(label, id=cmd))
        box.highlighted = 0
        box.remove_class("hidden")

    def _apply_slash_choice(self, cmd: str, args: str, *, run_bare: bool) -> None:
        inp = self.query_one("#prompt_input", Input)
        if args or not run_bare:
            inp.value = cmd + (" " if args else "")
            inp.cursor_position = len(inp.value)
            self._update_slash_suggestions(inp.value)
            return
        inp.value = ""
        self._update_slash_suggestions("")
        self._handle_submit(cmd)

    def _highlighted_slash(self) -> tuple[str, str] | None:
        box = self._slash_box()
        if not self._slash_list_open() or box.highlighted is None:
            return None
        option = box.get_option_at_index(box.highlighted)
        cmd = str(option.id or "")
        match = next((item for item in SLASH_COMMANDS if item[0] == cmd), None)
        if not match:
            return None
        return match[0], match[1]

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option_list.id != "slash_suggestions":
            return
        chosen = next((item for item in SLASH_COMMANDS if item[0] == str(event.option.id or "")), None)
        if chosen:
            self._apply_slash_choice(chosen[0], chosen[1], run_bare=True)

    def on_click(self, event) -> None:
        # The headless test click does not carry the option metadata a real
        # terminal click does. A click on the open list still chooses the highlight.
        widget = getattr(event, "widget", None)
        if getattr(widget, "id", None) != "slash_suggestions":
            return
        if event.style.meta.get("option") is not None:
            return
        if not self._slash_list_open():
            return
        box = self._slash_box()
        if box.highlighted is None:
            box.highlighted = 0
        box.action_select()

    def on_key(self, event) -> None:
        inp = self.query_one("#prompt_input", Input)
        if not inp.has_focus:
            return
        if event.key == "tab" and self._slash_list_open():
            chosen = self._highlighted_slash()
            if chosen:
                self._apply_slash_choice(chosen[0], chosen[1], run_bare=False)
                event.prevent_default()
                event.stop()
        elif event.key in ("up", "down") and self._slash_list_open():
            box = self._slash_box()
            if event.key == "up":
                box.action_cursor_up()
            else:
                box.action_cursor_down()
            event.prevent_default()
            event.stop()
        elif event.key == "up" and self.prompt_history:
            self.history_cursor = max(0, (len(self.prompt_history) - 1) if self.history_cursor < 0 else self.history_cursor - 1)
            inp.value = self.prompt_history[self.history_cursor]
            inp.cursor_position = len(inp.value)
            event.prevent_default()
        elif event.key == "down" and self.history_cursor >= 0:
            self.history_cursor += 1
            if self.history_cursor >= len(self.prompt_history):
                self.history_cursor = -1
                inp.value = ""
            else:
                inp.value = self.prompt_history[self.history_cursor]
                inp.cursor_position = len(inp.value)
            event.prevent_default()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "prompt_input":
            chosen = self._highlighted_slash()
            if chosen:
                self._apply_slash_choice(chosen[0], chosen[1], run_bare=True)
                return
            raw = event.value
            event.input.value = ""
            self._update_slash_suggestions("")
            self._handle_submit(raw)
        elif event.input.id == "mem_input":
            self._refresh_memory(event.value.strip())

    # ── Command Dispatch ───────────────────────────────────────────────────────

    def _say(self, message: str) -> None:
        self.system_notes.append(str(message))
        self.system_notes = self.system_notes[-20:]
        self._render_task_tab()

    def _poll_once(self) -> None:
        try:
            snap = self.client.get_project(None if self.fresh_task else (self.selected_task or None), rules=True)
            self._apply_snapshot(snap)
        except Exception as exc:
            self._say(f"Refresh failed: {exc}")

    def _send_project(self, action: str, extra: dict | None = None) -> dict | None:
        current = self._job()
        payload = {
            "action": action,
            "id": current.get("id") if current else None,
            "revision": current.get("revision") if current else None,
            "lane": self.planner,
            **(extra or {}),
        }
        try:
            res = self.client.post_project(payload)
            if res.get("id"):
                old = self.selected_task
                self.selected_task = res["id"]
                self.fresh_task = False
                if old != self.selected_task:
                    self._restart_sse()
            self._poll_once()
            return res
        except Exception as exc:
            self._say(plain_error(str(exc)))
            return None

    def _execute_now_action(self, act: dict) -> None:
        kind = act.get("action")
        if kind == "execute":
            self._send_project("execute", {"worker": self.worker, "check": self.check_cmd})
        elif kind == "allow":
            cur = self._job() or {}
            self._send_project("execute", {"worker": cur.get("worker") or self.worker, "check": cur.get("check_cmd") or self.check_cmd, "allow": True})
        elif kind == "bind_gate":
            b = act.get("binding") or {}
            self._send_project("bind_gate", {"pin": b.get("pin"), "authority": b.get("authority")})
        elif kind == "prepare_gate":
            self._send_project("prepare_gate")
        elif kind == "stop":
            self._send_project("stop")
        elif kind == "resolve":
            self._send_project("resolve")
        elif kind == "revise":
            self._send_project("revise", {"note": act.get("note", "")})
        elif kind == "check":
            self._send_project("check", {"check": self.check_cmd})
        elif kind == "mode":
            self._send_project("mode", {"mode": act.get("mode", ""), "max_rounds": self.run_attempts, "worker": self.worker, "goal_check": self.goal_check})
        elif kind == "edit_check":
            self.action_edit_check()
        elif kind == "steer_hint":
            self.action_steer_prompt()

    def _handle_submit(self, raw: str) -> None:
        text = raw.strip()
        if not text:
            return
        self.prompt_history.append(text)
        self.history_cursor = -1

        current = self._job()
        parts = text.split(None, 1)
        cmd = parts[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""

        can_approve = bool(
            current
            and current.get("spec")
            and (current.get("phase") == "Plan ready" or (current.get("phase") == "Check failed" and current.get("approval")))
            and not gate_missing(current)
        )
        if can_approve and re.match(r"^(y|yes|approve|go)$", text, re.I):
            self._send_project("execute", {"worker": self.worker, "check": self.check_cmd})
            return

        if cmd.startswith("/"):
            self._handle_slash(cmd, arg)
            return

        # Natural message
        if current and project_busy(current.get("phase")):
            self._send_project("ask", {"note": text})
        elif current:
            action = (
                "revise"
                if current.get("phase") == "Plan needs input"
                or (not current.get("spec") and current.get("phase") in ("Stopped", "Failed", "Interrupted"))
                else "discuss"
            )
            self._send_project(action, {"note": text})
        else:
            if not self.planner:
                self._say("No planner installed. Check Tab [6] Accounts.")
                return
            self._send_project(
                "plan",
                {
                    "task": text,
                    "require_gate": self.require_gate,
                    "mode": self.run_mode,
                    "max_rounds": self.run_attempts,
                    "worker": self.worker,
                    "goal_check": self.goal_check,
                },
            )

    def _handle_slash(self, cmd: str, arg: str) -> None:
        current = self._job()
        if cmd in ("/quit", "/exit"):
            self.action_quit_app()
            return
        if cmd == "/shutdown":
            self._shutdown_requested = True
            try:
                self.client.shutdown_daemon()
            except Exception:
                pass
            self.exit()
            return
        if cmd == "/help":
            lines = ["Slash Commands:"] + [f"  {c:<14} {a:<26} {d}" for c, a, d in SLASH_COMMANDS]
            self._say("\n".join(lines))
            return
        if cmd == "/diff":
            self.query_one("#main_tabs", TabbedContent).active = "tab_diff"
            self._refresh_diff()
            return
        if cmd == "/activity":
            self.query_one("#main_tabs", TabbedContent).active = "tab_safeguards"
            self._refresh_inside()
            return
        if cmd == "/draft":
            self.push_screen(DraftWorkbenchModal(self.client, self.evidence_run))
            return
        if cmd == "/gui" or cmd == "/browser" or cmd == "/cockpit":
            self.action_open_browser()
            return
        if cmd == "/new":
            self._start_new_task()
            return
        if cmd == "/history":
            self._open_history_modal()
            return
        if cmd == "/open":
            history = (self.state or {}).get("history") or []
            try:
                item = history[int(arg or "1") - 1]
            except (ValueError, IndexError):
                self._say("Choose a valid task number from /history.")
                return
            self._select_task(item["id"])
            return
        if cmd in ("/approve", "/execute", "/run"):
            self._send_project("execute", {"worker": self.worker, "check": self.check_cmd})
            return
        if cmd == "/allow":
            self._send_project("execute", {"worker": (current or {}).get("worker") or self.worker, "check": (current or {}).get("check_cmd") or self.check_cmd, "allow": True})
            return
        if cmd == "/stop":
            self._send_project("stop")
            return
        if cmd == "/resolve":
            self._send_project("resolve")
            return
        if cmd == "/steer":
            self._send_project("steer" if project_busy((current or {}).get("phase")) else "revise", {"note": arg})
            return
        if cmd == "/revise":
            self._send_project("steer" if project_busy((current or {}).get("phase")) else "revise", {"note": arg})
            return
        if cmd == "/ask":
            self._send_project("ask", {"note": arg})
            return
        if cmd == "/test":
            self.check_cmd = arg
            self._user_edited_check = True
            self._render_task_tab()
            self._say(f"Check command set to: {arg}" if arg else "Check command cleared.")
            return
        if cmd == "/check":
            if arg:
                self.check_cmd = arg
            self._send_project("check", {"check": self.check_cmd})
            return
        if cmd == "/plan":
            self._say(current["plan"] if current and current.get("plan") else "No plan yet.")
            return
        if cmd == "/status":
            prog = project_progress(current)
            parts = [
                f"Project: {(self.state or {}).get('project')}",
                f"Phase: {project_label((current or {}).get('phase'))}",
                f"Live: {prog['live']}" if prog["live"] else "",
                f"Gate: {project_gate(current)}",
                f"Check: {(current or {}).get('check_cmd') or self.check_cmd or 'None'}",
            ]
            self._say("\n".join(p for p in parts if p))
            return
        if cmd == "/setup":
            self._say(
                f"Project: {(self.state or {}).get('project')}\n"
                f"Workspace: {(self.state or {}).get('workspace')}\n"
                f"Planner: {self._lane_name(self.planner)}\n"
                f"Builder: {self._lane_name(self.worker)}\n"
                f"Gate: {project_gate(current)}"
            )
            return
        if cmd == "/rounds":
            rounds = project_rounds(current)
            if not rounds:
                self._say("No rounds recorded yet.")
            else:
                self._say("\n".join(f"Round {r['round']} · {r['label']} · {r['took']}" + (f" · {r['cause']}" if r["cause"] else "") for r in rounds))
            return
        if cmd in ("/planner", "/orchestrator", "/model"):
            if not arg:
                self.action_pick_planner()
                return
            if current:
                self._send_project("switch", {"lane": arg})
            self.planner = arg
            self._render_header_and_now()
            self._say(f"Planner switched to {self._lane_name(arg)}")
            return
        if cmd in ("/builder", "/worker"):
            if not arg:
                self.action_pick_builder()
                return
            self.worker = arg
            self._render_header_and_now()
            self._say(f"Builder switched to {self._lane_name(arg)}")
            return
        if cmd in ("/auto", "/goal", "/manual"):
            mode = "" if (cmd == "/manual" or arg == "off") else cmd[1:]
            rest = ""
            attempts = self.run_attempts
            check_override = ""
            if mode and arg != "off":
                m = re.match(r"^(\d+)?\s*([\s\S]*)$", arg)
                if m and m.group(1):
                    attempts = max(1, min(200, int(m.group(1))))
                rest = (m.group(2) or "").strip() if m else arg
                if re.match(r"^--check\s+", rest):
                    check_override = re.sub(r"^--check\s+", "", rest).strip()
                    rest = ""
                else:
                    split_chk = re.split(r"\s+--check\s+", rest, maxsplit=1)
                    if len(split_chk) == 2:
                        rest, check_override = split_chk[0].strip(), split_chk[1].strip()
            request = rest
            self.run_mode = mode
            self.run_attempts = attempts
            self.goal_check = check_override
            if request:
                self._send_project(
                    "plan",
                    {
                        "task": request,
                        "require_gate": self.require_gate,
                        "mode": mode,
                        "max_rounds": self.run_attempts,
                        "worker": self.worker,
                        "goal_check": self.goal_check,
                    },
                )
            elif current:
                self._send_project("mode", {"mode": mode, "max_rounds": self.run_attempts, "worker": self.worker, "goal_check": self.goal_check})
            else:
                self._render_header_and_now()
                self._say(f"Mode set to {MODE_NAMES[mode]}" + (f" (max {self.run_attempts} attempts)" if mode == "goal" else ""))
            return
        if cmd == "/theme":
            if not arg:
                self.action_pick_theme()
                return
            if arg in self.available_themes:
                self.theme = arg
                self._say(f"Theme switched to {arg}.")
            else:
                names = ", ".join(k for k, _ in CURATED_THEMES)
                self._say(f"Unknown theme '{arg}'. Available: {names}")
            return
        if cmd == "/gate":
            if not arg:
                self.query_one("#main_tabs", TabbedContent).active = "tab_rules"
                self._render_rules_tab()
                return
            if arg == "prepare":
                self._send_project("prepare_gate")
            elif arg == "review":
                self.query_one("#main_tabs", TabbedContent).active = "tab_rules"
                self._render_rules_tab()
            elif arg == "attach" and current and current.get("gate_draft"):
                gd = current["gate_draft"]
                self._send_project("bind_gate", {"pin": gd["pin"], "authority": gd["authority"]})
            elif arg == "require":
                if current:
                    self._send_project("require_gate")
                else:
                    self.require_gate = True
                    self._say("Sealed rules will be required before the next task starts a builder.")
            else:
                m = re.match(r"^([0-9a-f]{64})\s+(.+)$", arg, re.I)
                if not m or not current:
                    self._say("Use /gate require | prepare | review | attach | <64-hex-pin> <folder>")
                else:
                    self._send_project("bind_gate", {"pin": m.group(1), "authority": m.group(2).strip('"')})
            return
        if cmd == "/accounts":
            self.query_one("#main_tabs", TabbedContent).active = "tab_accounts"
            self._refresh_accounts(fresh=True)
            return
        if cmd == "/login":
            if not arg:
                self._say("Use /login agy | grok | codex | claude")
                return
            try:
                res = self.client.post_login(arg)
                self._say(f"Opened sign-in console: {res.get('started')}. Complete login in browser, then refresh Accounts.")
            except Exception as exc:
                self._say(f"Login launch failed: {exc}")
            return
        if cmd == "/memory":
            self.query_one("#main_tabs", TabbedContent).active = "tab_memory"
            self._refresh_memory(arg)
            return
        if cmd == "/remember":
            if not arg:
                self._say("Use /remember <one-line lesson>")
                return
            try:
                res = self.client.post_memory({"action": "add", "kind": "lesson", "text": arg})
                self._say("Remembered for this project." if res.get("stored") else "Queued in outbox until memory node starts.")
            except Exception as exc:
                self._say(f"Remember failed: {exc}")
            return
        if cmd == "/forget":
            if not arg:
                self._say("Use /forget <id>")
                return
            try:
                res = self.client.post_memory({"action": "forget", "id": arg})
                self._say("Forgotten." if res.get("removed") else "No memory found with that ID.")
            except Exception as exc:
                self._say(f"Forget failed: {exc}")
            return
        if cmd == "/agents":
            agents = (current or {}).get("agents") or []
            lines = [f"Planner: {self._lane_name(self.planner)}", f"Builder: {self._lane_name((current or {}).get('worker') or self.worker)}"]
            for a in agents:
                lines.append(f"  Helper {str(a.get('agent', ''))[:6]} · {a.get('status')} · {a.get('lane')} · {a.get('task')}")
            self._say("\n".join(lines))
            return
        if cmd in ("/laws", "/enforcer"):
            self.query_one("#main_tabs", TabbedContent).active = "tab_rules"
            self._render_rules_tab()
            return
        if cmd == "/decision":
            self.query_one("#main_tabs", TabbedContent).active = "tab_memory"
            self._refresh_memory()
            return
        if cmd == "/mcp":
            self.query_one("#main_tabs", TabbedContent).active = "tab_safeguards"
            self._refresh_inside()
            return
        if cmd in ("/conversation", "/stream"):
            self.query_one("#main_tabs", TabbedContent).active = "tab_task"
            return
        self._say(f"Unknown command '{cmd}'. Type /help.")

    # ── Keybinding Actions ─────────────────────────────────────────────────────

    def _start_new_task(self) -> None:
        self.fresh_task = True
        self.selected_task = ""
        self.check_cmd = ""
        self.require_gate = False
        self.diff_data = None
        self._restart_sse()
        self._render_all()
        self.query_one("#prompt_input", Input).focus()

    def _select_task(self, task_id: str) -> None:
        self.selected_task = task_id
        self.fresh_task = False
        self.diff_data = None
        self._restart_sse()
        self._poll_once()

    def _open_history_modal(self) -> None:
        history = (self.state or {}).get("history") or []
        if not history:
            self._say("No saved tasks in this project yet.")
            return
        choices = [
            (item["id"], f"{i + 1}. [{project_label(item.get('phase'))}] {str(item.get('task', '')).replace(chr(10), ' ')[:72]}")
            for i, item in enumerate(history)
        ]
        self.push_screen(PickerModal("Open Saved Task", choices), lambda tid: self._select_task(tid) if tid else None)

    def _open_turn_inspector(self) -> None:
        job = self._job()
        turns = (job or {}).get("turns") or []
        if not job or not turns:
            self._say("No agent turns recorded in this task yet.")
            return
        choices = [
            (str(t["seq"]), f"Turn #{t['seq']} · R{t.get('round', 1)} · {t.get('kind')} · {t.get('lane')} · {clock_str(t.get('started'))}")
            for t in reversed(turns)
        ]

        def on_pick(seq_str: str | None) -> None:
            if not seq_str:
                return
            try:
                detail = self.client.get_turn(job["id"], int(seq_str))
                self.push_screen(
                    TurnInspectorModal(
                        f"Agent Turn #{seq_str}",
                        detail.get("prompt", ""),
                        detail.get("answer", ""),
                        detail.get("outcome", ""),
                    )
                )
            except Exception as exc:
                self._say(f"Could not load turn: {exc}")

        self.push_screen(PickerModal("Inspect Raw Agent Turn", choices), on_pick)

    def action_primary_approve(self) -> None:
        job = self._job()
        auto = project_auto(job)
        can_approve = bool(
            job
            and job.get("spec")
            and (job.get("phase") == "Plan ready" or (job.get("phase") == "Check failed" and job.get("approval")))
            and not gate_missing(job)
        )
        if auto["on"] and auto["halted"]:
            self._send_project("mode", {"mode": auto["mode"], "max_rounds": self.run_attempts, "worker": self.worker, "goal_check": self.goal_check})
        elif can_approve:
            self._send_project("execute", {"worker": self.worker, "check": self.check_cmd})
        else:
            self._say("No plan waiting for approval right now.")

    def action_gate_action(self) -> None:
        job = self._job()
        if job and job.get("gate_draft") and not job.get("authority"):
            gd = job["gate_draft"]
            self._send_project("bind_gate", {"pin": gd["pin"], "authority": gd["authority"]})
        elif job and job.get("spec"):
            self._send_project("prepare_gate")
        else:
            self.query_one("#main_tabs", TabbedContent).active = "tab_rules"
            self._render_rules_tab()

    def action_allow_program(self) -> None:
        self._handle_slash("/allow", "")

    def action_resolve_or_revise(self) -> None:
        job = self._job()
        if job and (job.get("blocker") or job.get("phase") == "Worker blocked"):
            self._send_project("resolve")
        elif job:
            inp = self.query_one("#prompt_input", Input)
            inp.value = "/revise "
            inp.cursor_position = len(inp.value)
            inp.focus()

    def action_steer_prompt(self) -> None:
        inp = self.query_one("#prompt_input", Input)
        inp.value = "/steer "
        inp.cursor_position = len(inp.value)
        inp.focus()

    def action_stop_turn(self) -> None:
        self._send_project("stop")

    def action_edit_check(self) -> None:
        def on_save(val: str | None) -> None:
            if val is not None:
                self.check_cmd = val
                self._user_edited_check = True
                self._say(f"Check command updated: {val}" if val else "Check command cleared.")
                self._render_task_tab()

        self.push_screen(CheckEditorModal(self.check_cmd), on_save)

    def action_pick_theme(self) -> None:
        choices = [
            (key, f"{label}" + ("  ✓ current" if key == self.theme else ""))
            for key, label in CURATED_THEMES
            if key in self.available_themes
        ]

        def on_pick(key: str | None) -> None:
            if key and key in self.available_themes:
                self.theme = key
                self._say(f"Theme switched to {key}.")

        self.push_screen(PickerModal("Choose Color Theme", choices, "Theme preference is saved across sessions."), on_pick)

    def action_open_file_picker(self) -> None:
        root = Path((self.state or {}).get("project") or ".")

        def on_pick(rel: str | None) -> None:
            inp = self.query_one("#prompt_input", Input)
            if rel:
                cur = inp.value
                if cur.endswith("@"):
                    inp.value = cur + rel + " "
                else:
                    sep = "" if (not cur or cur.endswith(" ")) else " "
                    inp.value = cur + sep + f"@{rel} "
                inp.cursor_position = len(inp.value)
            inp.focus()

        self.push_screen(FilePickerModal(root), on_pick)

    def action_open_browser(self) -> None:
        try:
            res = self.client.open_browser()
            self._say(f"Browser cockpit: {res.get('url')}")
        except Exception as exc:
            self._say(f"Open browser failed: {exc}")

    def action_toggle_side_panel(self) -> None:
        self.query_one("#task_right", Vertical).toggle_class("hidden")

    def action_pick_planner(self) -> None:
        lanes = [x for x in ((self.state or {}).get("lanes") or []) if x.get("installed")]
        if not lanes:
            self._say("No planner CLIs installed on PATH.")
            return
        choices = [(x["id"], f"{x['name']}  ({x['model']})" + ("  ✓ current" if x["id"] == self.planner else "")) for x in lanes]

        def on_pick(key: str | None) -> None:
            if key:
                self._handle_slash("/planner", key)

        self.push_screen(PickerModal("Choose Planner (Read-Only Orchestrator)", choices), on_pick)

    def action_pick_builder(self) -> None:
        workers = [x for x in ((self.state or {}).get("workers") or []) if x.get("installed")]
        if not workers:
            self._say("No builder CLIs installed on PATH.")
            return
        choices = [(x["id"], f"{x['name']}  ({x['model']})" + ("  ✓ current" if x["id"] == self.worker else "")) for x in workers]

        def on_pick(key: str | None) -> None:
            if key:
                self._handle_slash("/worker", key)

        self.push_screen(PickerModal("Choose Builder (Scoped File Editor)", choices), on_pick)

    def action_pick_mode(self) -> None:
        def on_mode(cfg: dict | None) -> None:
            if not cfg:
                return
            self.run_mode = cfg["mode"]
            self.run_attempts = cfg["max_rounds"]
            self.goal_check = cfg["goal_check"]
            if self._job():
                self._send_project("mode", {"mode": self.run_mode, "max_rounds": self.run_attempts, "worker": self.worker, "goal_check": self.goal_check})
            else:
                self._render_header_and_now()
                self._say(f"Next task mode: {MODE_NAMES[self.run_mode]}")

        self.push_screen(ModeModal(self.run_mode, self.run_attempts, self.goal_check), on_mode)

    def action_run_or_refresh(self) -> None:
        active = self.query_one("#main_tabs", TabbedContent).active
        if active == "tab_diff":
            self._refresh_diff()
        elif active == "tab_safeguards":
            self._refresh_inside()
        elif active == "tab_accounts":
            self._refresh_accounts(fresh=True)
        elif active == "tab_memory":
            self._refresh_memory()
        else:
            job = self._job()
            if job and job.get("phase") in ("Worker finished", "Check failed", "Gate ERROR"):
                self._send_project("check", {"check": self.check_cmd})
            else:
                self._poll_once()

    def action_tab_1(self) -> None:
        self.query_one("#main_tabs", TabbedContent).active = "tab_task"

    def action_tab_2(self) -> None:
        self.query_one("#main_tabs", TabbedContent).active = "tab_diff"

    def action_tab_3(self) -> None:
        self.query_one("#main_tabs", TabbedContent).active = "tab_safeguards"

    def action_tab_4(self) -> None:
        self.query_one("#main_tabs", TabbedContent).active = "tab_rules"

    def action_tab_5(self) -> None:
        self.query_one("#main_tabs", TabbedContent).active = "tab_memory"

    def action_tab_6(self) -> None:
        self.query_one("#main_tabs", TabbedContent).active = "tab_accounts"

    def action_quit_app(self) -> None:
        self.exit()

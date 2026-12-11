"""Headless Textual Pilot tests for EnforcerTuiApp (zero Hermes dependency).

Runs the real EnforcerTuiApp against a real loopback cockpit.py server with a
seeded project task, verifying instant zero-blocker startup, Plan Card rendering,
tab navigation across all 6 tabs, live Diff & Undone rendering, slash commands,
@file fuzzy picker modal, and Turn Inspector modal.
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from rich.console import Console

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "vendor/lih/src")]

from eh.project_runs import Runs
from eh.snapshot import Snapshot
from eh.tui.app import EnforcerTuiApp
from eh.tui.client import CockpitClient
from eh.tui.modals import DraftWorkbenchModal, FilePickerModal
from eh.tui.state import SLASH_COMMANDS
from textual.widgets import Input, OptionList, Static, TabbedContent


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def live_cockpit(tmp_path):
    project = tmp_path / "proj"
    workspace = tmp_path / "ws"
    project.mkdir()
    (project / "welcome.txt").write_text("old line\n", encoding="utf-8")
    (project / "notes.md").write_text("# Notes\n", encoding="utf-8")

    # Record snapshot then modify welcome.txt so Diff tab shows an in_scope change
    snap = Snapshot(project, workspace / "snapshots")
    snap.take()
    (project / "welcome.txt").write_text("Hello from Enforcer v2\n", encoding="utf-8")

    port = _free_port()
    env = {**os.environ, "EH_MEMDB": "0"}
    proc = subprocess.Popen(
        [
            sys.executable,
            str(ROOT / "scripts/cockpit.py"),
            "--workspace", str(workspace),
            "--project", str(project),
            "--port", str(port),
            "--no-browser",
            "serve",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    origin = f"http://127.0.0.1:{port}"
    client = CockpitClient(origin, run="intact")
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        try:
            if client.get("/health", timeout=1.0).get("service") == "enforcer-harness":
                break
        except Exception:
            time.sleep(0.15)
    else:
        proc.terminate()
        raise AssertionError("Cockpit server failed to start")

    # Seed a realistic Plan-ready task directly in operator.sqlite3 so UI tests run deterministically
    runs = Runs(workspace / "operator.sqlite3", project)
    now = time.time()
    spec = {
        "goal": "Create welcome.txt with Hello from Enforcer v2",
        "steps": ["Update welcome.txt", "Verify content via check command"],
        "files": ["welcome.txt"],
        "obligations": ["welcome.txt contains Hello from Enforcer v2"],
        "check": "python -c \"assert 'Hello' in open('welcome.txt').read()\"",
        "memory": ["Keep welcome.txt UTF-8"],
        "requires_gate": False,
    }
    with runs.db() as db:
        db.execute(
            """INSERT INTO project_runs
               (id, project, task, lane, worker, phase, plan, answer, check_cmd,
                started, updated, pulse, pid, cancelled, revision, error, generation,
                return_phase, gate, spec, round)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                "task-tui-1", str(project.resolve()), "Update welcome.txt", "neon", "neon-worker",
                "Plan ready", "Goal: Update welcome.txt", "", spec["check"],
                now - 5, now, now, 0, 0, 2, "", "gen1", "", "", json.dumps(spec), 1,
            ),
        )
        db.execute(
            "INSERT INTO project_messages (id, role, text, channel, round, stamp) VALUES (?,?,?,?,?,?)",
            ("task-tui-1", "You", "Update welcome.txt", "", 1, now - 5),
        )
        db.execute(
            "INSERT INTO project_events (id, stamp, message) VALUES (?,?,?)",
            ("task-tui-1", now - 2, "Tool · read_file welcome.txt"),
        )
        db.execute(
            "INSERT INTO project_events (id, stamp, message) VALUES (?,?,?)",
            ("task-tui-1", now - 1, "Tool refused · write_file notes.md (outside approved scope)"),
        )
        db.execute(
            "INSERT INTO project_turns (id, round, kind, lane, prompt, answer, started, finished, outcome) VALUES (?,?,?,?,?,?,?,?,?)",
            ("task-tui-1", 1, "plan", "neon", "Read welcome.txt and propose a plan.", "Proposed updating welcome.txt.", now - 5, now - 1, ""),
        )

    yield origin, project, workspace
    try:
        client.shutdown_daemon()
    except Exception:
        pass
    if proc.poll() is None:
        proc.terminate()
        proc.wait(timeout=5)


def test_tui_cockpit_full_navigation_and_modals(live_cockpit):
    origin, project, _ = live_cockpit

    async def scenario():
        app = EnforcerTuiApp(origin, run="intact", open_task="task-tui-1")
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause(0.3)

            # 1. Instant non-blocking boot: composer focused, Plan Card visible, Now Banner shows Plan ready
            inp = app.query_one("#prompt_input", Input)
            assert inp.has_focus
            assert not app.query_one("#plan_card").has_class("hidden")
            assert "Plan ready" in str(app.query_one("#now_title", Static).render())

            # 2. Switch across all 6 tabs via keyboard shortcuts
            tabs = app.query_one("#main_tabs", TabbedContent)
            for key, expected_tab in (
                ("alt+2", "tab_diff"),
                ("alt+3", "tab_safeguards"),
                ("alt+4", "tab_rules"),
                ("alt+5", "tab_memory"),
                ("alt+6", "tab_accounts"),
                ("alt+1", "tab_task"),
            ):
                await pilot.press(key)
                await pilot.pause(0.15)
                assert tabs.active == expected_tab

            # 3. Diff tab has live data showing welcome.txt in_scope
            assert app.diff_data is not None
            assert app.diff_data["summary"]["in_scope_count"] == 1

            # 4. Accounts tab loaded real providers without Hermes
            assert app.accounts_data is not None
            ids = {p["id"] for p in app.accounts_data["providers"]}
            assert {"agy", "grok", "codex", "claude"}.issubset(ids)

            # 5. Slash commands are a selectable list, and /status still runs
            inp.focus()
            box = app.query_one("#slash_suggestions", OptionList)
            inp.value = "/"
            await pilot.pause(0.1)
            assert not box.has_class("hidden")
            assert box.option_count == len(SLASH_COMMANDS)
            inp.value = "/st"
            await pilot.pause(0.1)
            st_matches = [cmd for cmd, _args, _desc in SLASH_COMMANDS if cmd.startswith("/st")]
            assert box.option_count == len(st_matches)
            assert box.get_option_at_index(0).id == "/steer"
            await pilot.press("down")
            await pilot.press("down")
            assert inp.value == "/st"
            assert box.get_option_at_index(box.highlighted).id == "/status"
            await pilot.press("enter")
            await pilot.pause(0.15)
            assert any("Plan ready" in n for n in app.system_notes)
            inp.value = "/status"
            await pilot.press("enter")
            await pilot.pause(0.15)
            assert any("Plan ready" in n for n in app.system_notes)
            inp.value = "/dif"
            await pilot.pause(0.1)
            assert box.option_count == 1
            assert box.get_option_at_index(0).id == "/diff"
            await pilot.click("#slash_suggestions")
            await pilot.pause(0.15)
            assert tabs.active == "tab_diff"
            inp.focus()
            app.prompt_history.append("kept-history")
            app.history_cursor = -1
            inp.value = ""
            await pilot.pause(0.05)
            assert box.has_class("hidden")
            await pilot.press("up")
            assert inp.value == "kept-history"

            # Mode change keeps the planner and builder already selected.
            app.planner = "grok"
            app.worker = "codex"
            held = app.state
            base_job = dict(held.get("job") or {})
            base_job["id"] = app.selected_task
            base_job["lane"] = "neon"
            base_job["worker"] = ""
            app._apply_snapshot({**held, "job": base_job})
            assert app.planner == "grok" and app.worker == "codex"
            base_job["worker"] = "neon-worker"
            app._apply_snapshot({**held, "job": dict(base_job)})
            assert app.planner == "grok" and app.worker == "codex"
            posted = []
            real_post = app.client.post_project

            def spy(payload):
                posted.append(dict(payload))
                if payload.get("action") == "mode":
                    return {"id": app.selected_task}
                return real_post(payload)

            app.client.post_project = spy
            await pilot.press("f4")
            await pilot.pause(0.2)
            app.screen._finish("goal")
            await pilot.pause(0.2)
            mode_posts = [row for row in posted if row.get("action") == "mode"]
            assert mode_posts and mode_posts[-1]["mode"] == "goal"
            assert mode_posts[-1]["worker"] == "codex"
            assert mode_posts[-1]["lane"] == "grok"
            assert app.planner == "grok" and app.worker == "codex"
            app.client.post_project = real_post
            app._poll_once()
            assert app.planner == "grok" and app.worker == "codex"

            # 6. @file fuzzy picker modal opens and attaches file
            await pilot.press("ctrl+o")
            await pilot.pause(0.15)
            assert isinstance(app.screen, FilePickerModal)
            await pilot.press("enter")
            await pilot.pause(0.15)
            assert "@" in inp.value

            # 7. Toggle side live tool ticker panel cleanly
            side = app.query_one("#task_right")
            assert not side.has_class("hidden")
            await pilot.press("ctrl+backslash")
            await pilot.pause(0.1)
            assert side.has_class("hidden")

    asyncio.run(scenario())


def _channels(value: str) -> tuple[int, int, int]:
    text = value.removeprefix("#")
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)


def _luminance(value: str) -> float:
    def channel(part: int) -> float:
        unit = part / 255
        if unit <= 0.04045:
            return unit / 12.92
        return ((unit + 0.055) / 1.055) ** 2.4

    red, green, blue = _channels(value)
    return 0.2126 * channel(red) + 0.7152 * channel(green) + 0.0722 * channel(blue)


def _chroma(value: str) -> int:
    red, green, blue = _channels(value)
    return max(red, green, blue) - min(red, green, blue)


def test_cockpit_is_darker_smaller_and_more_saturated():
    themes = (ROOT / "src" / "eh" / "tui" / "themes.py").read_text(encoding="utf-8")
    css = (ROOT / "src" / "eh" / "ui" / "style.css").read_text(encoding="utf-8")
    tcss = (ROOT / "src" / "eh" / "tui" / "theme.tcss").read_text(encoding="utf-8")
    terminal_bg = re.search(r'background="#([0-9a-fA-F]{6})"', themes).group(1)
    terminal_accent = re.search(r'primary="#([0-9a-fA-F]{6})"', themes).group(1)
    page_bg = re.search(r"body\{[^}]*background:#([0-9a-fA-F]{6})", css).group(1)
    browser_accent = re.search(r"button\.primary\{[^}]*background:#([0-9a-fA-F]{6})", css).group(1)
    assert _luminance(terminal_bg) < _luminance("0d1017")
    assert _luminance(page_bg) < _luminance("f4f5f1")
    assert _chroma(terminal_accent) > _chroma("7c8aff")
    assert _chroma(browser_accent) > _chroma("194746")
    assert _chroma(browser_accent) > _chroma("7c8aff")
    for block in tcss.split("}"):
        if "{" not in block:
            continue
        selector, body = block.rsplit("{", 1)
        if "button" not in selector.lower():
            continue
        for height in re.findall(r"height:\s*(\d+)\b", body):
            assert int(height) < 3
    for block in css.split("}"):
        if "{" not in block:
            continue
        selector, body = block.rsplit("{", 1)
        if "button" not in selector.lower():
            continue
        for padding in re.findall(r"padding:\s*([^;]+)", body):
            numbers = [float(part[:-2]) for part in padding.split() if part.endswith("px")]
            if not numbers:
                continue
            vertical = numbers[0]
            horizontal = numbers[1] if len(numbers) > 1 else numbers[0]
            assert vertical < 10
            assert horizontal < 22


def test_tui_inputs_are_unclipped_and_visible():
    class DummyClient:
        def get_project(self, *a, **k):
            return {"project": str(ROOT), "lanes": [], "workers": []}

        def get_api(self, *a, **k):
            return {"rules": [], "drafts": []}

        def get_memory(self, *a, **k):
            return {}

        def get_inside(self, *a, **k):
            return {}

        def start_sse(self, *a, **k):
            pass

        def stop_sse(self):
            pass

    def assert_unclipped(inp: Input) -> None:
        parent = inp.parent.content_region
        assert inp.content_region.height >= 1
        assert inp.content_region.width >= 1
        assert inp.region.y >= parent.y
        assert inp.region.bottom <= parent.bottom
        assert inp.content_region.y >= parent.y
        assert inp.content_region.bottom <= parent.bottom

    async def scenario():
        for size in ((100, 26), (80, 24)):
            app = EnforcerTuiApp("http://127.0.0.1:1")
            app.client = DummyClient()
            async with app.run_test(size=size) as pilot:
                await pilot.pause(0.1)

                # 1. Prompt input is focused, unclipped, and above the hint row
                inp = app.query_one("#prompt_input", Input)
                hint = app.query_one("#composer_hint", Static)
                assert inp.has_focus
                assert_unclipped(inp)
                assert hint.region.y >= inp.region.bottom

                # 2. Typing real keys updates value and renders visibly on screen
                await pilot.press("h", "e", "l", "l", "o")
                await pilot.pause(0.05)
                assert inp.value == "hello"
                buf = io.StringIO()
                console = Console(file=buf, width=size[0], height=size[1], force_terminal=False)
                console.print(app.screen._compositor.render_update(full=True))
                assert "hello" in buf.getvalue()

                # 3. Tab 5 memory search input fits inside its toolbar_row
                await pilot.press("alt+5")
                await pilot.pause(0.1)
                assert_unclipped(app.query_one("#mem_input", Input))

                # 4. DraftWorkbenchModal inputs fit inside their toolbar_row
                app.push_screen(DraftWorkbenchModal(app.client))
                await pilot.pause(0.1)
                assert_unclipped(app.screen.query_one("#rule_key_in", Input))
                assert_unclipped(app.screen.query_one("#req_add_in", Input))
                app.pop_screen()

    asyncio.run(scenario())

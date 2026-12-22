from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from enforcer.accounts import load_model_prefs, resolve_lane, save_model_prefs
from enforcer.autopilot import decide
from enforcer.cli import main as cli_main
from enforcer.project_runs import ProjectRuns
from enforcer.server import EnforcerDaemon
from enforcer.tui.app import EnforcerCockpitApp
from enforcer.types import ContractError


def test_autopilot_table_and_single_active_turn(tmp_path: Path):
    runs = ProjectRuns(tmp_path / "op.sqlite3")
    t1 = runs.create_task(project=str(tmp_path), request="Fix bug", mode="goal", check_cmd="pytest -q")
    with pytest.raises(ContractError):
        runs.create_task(project=str(tmp_path), request="Concurrent task")

    t1 = runs.update(t1["task_id"], phase="Plan ready", spec={"files": ["a.py"]})
    act = decide(t1, now=100.0)
    assert act and act["action"] == "execute"

    # Repeated identical failure halts at SAME_FAILURE_LIMIT (4).
    t1 = runs.update(
        t1["task_id"],
        phase="Check failed",
        error="AssertionError on line 42",
        auto_patch={"attempts": 3, "signatures": ["Check failed|assertionerror on line #"] * 3},
    )
    act2 = decide(t1, now=200.0)
    assert act2 and act2["action"] == "autopilot" and "halted" in act2["patch"]


def test_daemon_bearer_auth_and_endpoints(tmp_path: Path):
    daemon = EnforcerDaemon(tmp_path, tmp_path / ".enforcer", port=0)
    info = daemon.start()
    try:
        base = info["url"]
        with urllib.request.urlopen(f"{base}/api/health", timeout=5) as r:
            assert json.loads(r.read())["ok"] is True

        with urllib.request.urlopen(f"{base}/api/teeth", timeout=5) as r:
            teeth = json.loads(r.read())
            assert teeth["total"] == 12 and teeth["gaps"] == 0

        # POST without token MUST be rejected with 401.
        req_no_auth = urllib.request.Request(
            f"{base}/api/memory/remember",
            data=json.dumps({"text": "hello"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(req_no_auth, timeout=5)
        assert exc.value.code == 401

        # POST with valid per-launch bearer token succeeds.
        req_auth = urllib.request.Request(
            f"{base}/api/memory/remember",
            data=json.dumps({"text": "Use subscription CLIs only", "kind": "instruction"}).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Enforcer-Token": info["token"]},
            method="POST",
        )
        with urllib.request.urlopen(req_auth, timeout=5) as r:
            res = json.loads(r.read())
            assert res["stored"] is True
    finally:
        daemon.stop()


def test_cli_verbs(tmp_path: Path):
    assert cli_main(["--project", str(tmp_path), "teeth"]) == 0
    assert cli_main(["--project", str(tmp_path), "status"]) == 0
    assert cli_main(["--project", str(tmp_path), "remember", "Never use paid API keys"]) == 0
    assert cli_main(["--project", str(tmp_path), "recall", "paid API"]) == 0
    assert cli_main(["--project", str(tmp_path), "audit"]) == 0


def test_selectable_models_override_and_api(tmp_path: Path):
    # Direct cli:model spec and explicit model_override both work.
    _, cli1, mdl1 = resolve_lane("codex:gpt-5.4-high")
    assert (cli1, mdl1) == ("codex", "gpt-5.4-high")
    _, cli2, mdl2 = resolve_lane("neon", model_override="gemini-4-neon-high")
    assert (cli2, mdl2) == ("agy", "gemini-4-neon-high")
    _, cli3, mdl3 = resolve_lane("claude", model_override="sonnet")
    assert (cli3, mdl3) == ("claude", "sonnet")

    # Workspace persistence + CLI verb.
    save_model_prefs(tmp_path / ".enforcer", {"planner_model": "gemini-4-neon-high", "worker_model": "sonnet"})
    prefs = load_model_prefs(tmp_path / ".enforcer")
    assert prefs["planner_model"] == "gemini-4-neon-high" and prefs["worker_model"] == "sonnet"
    assert cli_main(["--project", str(tmp_path), "models", "--set-worker", "gpt-5.4-high"]) == 0
    assert load_model_prefs(tmp_path / ".enforcer")["worker_model"] == "gpt-5.4-high"

    # Daemon GET/POST /api/models.
    daemon = EnforcerDaemon(tmp_path, tmp_path / ".enforcer", port=0)
    info = daemon.start()
    try:
        req = urllib.request.Request(
            f"{info['url']}/api/models",
            data=json.dumps({"planner_model": "grok-4.7-high"}).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Enforcer-Token": info["token"]},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            assert json.loads(r.read())["prefs"]["planner_model"] == "grok-4.7-high"
        with urllib.request.urlopen(f"{info['url']}/api/models", timeout=5) as r:
            data = json.loads(r.read())
            assert "agy" in data["models"] and data["prefs"]["planner_model"] == "grok-4.7-high"
    finally:
        daemon.stop()


@pytest.mark.asyncio
async def test_textual_tui_headless_pilot(tmp_path: Path):
    app = EnforcerCockpitApp(tmp_path, tmp_path / ".enforcer")
    async with app.run_test(size=(100, 30)) as pilot:
        assert app.theme == "obsidian-iris"
        cmd_input = app.query_one("#cmd-input")
        prompt_bar = app.query_one("#prompt-bar")
        assert app.focused is cmd_input
        assert prompt_bar.region.height >= cmd_input.region.height >= 3
        await pilot.press("h", "e", "l", "l", "o")
        await pilot.pause()
        assert cmd_input.value == "hello"
        rendered = app.export_screenshot()
        assert "hello" in rendered
        await pilot.press("f6")
        await pilot.pause()
        await pilot.press("down", "enter")
        await pilot.pause()
        assert app.theme == "tokyo-night"
        await pilot.press("alt+3")
        assert app.query_one("#main_tabs").active == "tab-teeth"
        await pilot.press("alt+1")
        assert app.query_one("#main_tabs").active == "tab-task"

@pytest.mark.asyncio
async def test_prompt_navigation(tmp_path, monkeypatch):
    app = EnforcerCockpitApp(tmp_path, tmp_path / ".enforcer", origin="http://localhost")
    calls = []
    monkeypatch.setattr(app.client, "start_sse", lambda *args: None)
    monkeypatch.setattr(app.client, "status", lambda: {})
    monkeypatch.setattr(app, "_render_diff_tab", lambda: calls.append("diff"))
    monkeypatch.setattr(app, "_run_line", calls.append)
    async with app.run_test(size=(90, 28)) as pilot:
        inp = app.query_one("#cmd-input")
        await pilot.press("a", "enter", "b", "up")
        assert inp.value == "a"
        await pilot.press("down")
        assert inp.value == "b"
        await pilot.press("backspace", "/", "r", "e", "tab")
        assert inp.value == "/revise "
        assert calls == ["a"]
        await pilot.press("alt+2")
        assert calls == ["a", "diff"]
        await pilot.press("alt+1")
        inp.value = "draft"
        inp.focus()
        await pilot.press("f4", "down", "enter")
        assert inp.value == "/auto draft"
        assert calls == ["a", "diff"]
        app._status = {"task": {"task_id": "test", "phase": "Plan ready",
                                "spec": {"requires_gate": True}}}
        app._render_header_and_banner()
        await pilot.press("ctrl+y")
        assert calls == ["a", "diff"]
        assert [act for act, _ in app._action_map.values()] == ["gate-prepare", "revise"]

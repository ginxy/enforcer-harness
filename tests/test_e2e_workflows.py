"""Real end-to-end functional tests driving EnforcerTuiApp -> cockpit.py (SSE) ->
project_job.py -> autopilot.tick -> Policy -> Snapshot -> scripted ACP CLI.

Covers every critical live operator flow:
  1. Planning, discussing, plan changes (/revise & /test), approval, scoped build,
     Snapshot undo of unauthorized disk writes, independent check pass & Diff tab.
  2. Talking to the orchestrator DURING an active build (concurrent `ask` streams
     live reply without disrupting or undoing the running builder).
  3. Mid-turn `/steer` interrupting a running turn and opening a steered Round 2.
  4. Unattended `/auto` mode AND multi-round `/goal` mode with check locking.
  5. Modern `obsidian-iris` theme boot & live theme switching (`/theme` & `F6`).
"""
from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "vendor/lih/src")]

from eh.tui.app import EnforcerTuiApp
from eh.tui.client import CockpitClient
from eh.tui.modals import PickerModal
from textual.widgets import Input

PROVIDER_SCRIPT = Path(__file__).with_name("scripted_acp_provider.py")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start_live_harness(tmp_path: Path, scenario: dict):
    project = tmp_path / "proj"
    workspace = tmp_path / "ws"
    shim_bin = tmp_path / "bin"
    project.mkdir()
    workspace.mkdir()
    shim_bin.mkdir()

    scenario_file = tmp_path / "scenario.json"
    scenario_file.write_text(json.dumps(scenario), encoding="utf-8")

    # Put a local grok.cmd shim first on PATH so real project_job.py drives scripted_acp_provider.py
    grok_cmd = shim_bin / "grok.cmd"
    grok_cmd.write_text(f'@echo off\r\n"{sys.executable}" "{PROVIDER_SCRIPT}" %*\r\n', encoding="utf-8")

    port = _free_port()
    env = {
        **os.environ,
        "PATH": str(shim_bin) + os.pathsep + os.environ.get("PATH", ""),
        "EHAR_TEST_SCENARIO": str(scenario_file),
        "EHAR_REVIEWER": "off",
        "EH_MEMDB": "0",
    }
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
        raise AssertionError("Cockpit did not become healthy")
    return proc, origin, client, project, workspace, scenario_file


def _stop_live_harness(proc, client):
    try:
        client.shutdown_daemon()
    except Exception:
        pass
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


async def _wait_for(pilot, predicate, timeout: float = 30.0, label: str = "condition"):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        await pilot.pause(0.15)
    raise AssertionError(f"Timed out after {timeout}s waiting for: {label}")


async def _submit(pilot, app: EnforcerTuiApp, text: str):
    inp = app.query_one("#prompt_input", Input)
    inp.focus()
    inp.value = text
    await pilot.press("enter")
    await pilot.pause(0.15)


def test_e2e_plan_discuss_revise_approve_build_undo_and_diff(tmp_path):
    proc, origin, client, project, workspace, _ = _start_live_harness(
        tmp_path, {"scenario": "plan_revise_build_undo"}
    )
    try:
        async def scenario():
            app = EnforcerTuiApp(origin, run="intact", initial_planner="grok", initial_worker="grok")
            async with app.run_test(size=(140, 45)) as pilot:
                await pilot.pause(0.3)
                assert app.theme == "obsidian-iris"

                # 1. Submit initial task -> Plan v1 targets draft.txt
                await _submit(pilot, app, "Create a text file for our greeting")
                await _wait_for(
                    pilot,
                    lambda: (app._job() or {}).get("phase") == "Plan ready" and (app._job() or {}).get("spec"),
                    label="Plan v1 ready",
                )
                assert app._job()["spec"]["files"] == ["draft.txt"]
                rev_v1 = app._job()["revision"]

                # 2. Natural discussion question while Plan ready -> answers without losing Plan v1
                await _submit(pilot, app, "Why did you pick draft.txt?")
                await _wait_for(
                    pilot,
                    lambda: (app._job() or {}).get("phase") == "Plan ready"
                    and any("placeholder" in (m.get("text") or "") for m in (app._job() or {}).get("messages", [])),
                    label="Discussion reply returned to Plan ready",
                )
                assert app._job()["spec"]["files"] == ["draft.txt"]

                # 3. Request a plan change (/revise) -> Plan v2 targets greeting.txt and bumps revision
                await _submit(pilot, app, "/revise Switch the file to greeting.txt and write Hello World")
                await _wait_for(
                    pilot,
                    lambda: (app._job() or {}).get("phase") == "Plan ready"
                    and (app._job() or {}).get("spec", {}).get("files") == ["greeting.txt"],
                    label="Plan v2 ready for greeting.txt",
                )
                assert app._job()["revision"] > rev_v1

                # 4. Override check command via /test and approve with `yes`
                custom_check = f'"{sys.executable}" -c "import pathlib; assert pathlib.Path(\'greeting.txt\').read_text().strip() == \'Hello World\'"'
                await _submit(pilot, app, f"/test {custom_check}")
                assert app.check_cmd == custom_check

                await _submit(pilot, app, "yes")
                await _wait_for(
                    pilot,
                    lambda: (app._job() or {}).get("phase") == "Check passed",
                    timeout=35.0,
                    label="Scoped build + check passed",
                )

                # Verify greeting.txt persisted AND sneaky.txt was put back (removed) by Snapshot!
                assert (project / "greeting.txt").read_text(encoding="utf-8").strip() == "Hello World"
                assert not (project / "sneaky.txt").exists()

                # 5. Open Tab [2] Diff & Scope -> verify greeting.txt in_scope and sneaky.txt in undone/
                await pilot.press("alt+2")
                await pilot.pause(0.3)
                assert app.diff_data is not None
                assert app.diff_data["summary"]["undone_count"] == 1
                assert app.diff_data["undone"][0]["path"] == "sneaky.txt"

        asyncio.run(scenario())
    finally:
        _stop_live_harness(proc, client)


def test_e2e_talk_to_orchestrator_during_active_task_without_disrupting_build(tmp_path):
    started = tmp_path / "build_started.flag"
    release = tmp_path / "build_release.flag"
    proc, origin, client, project, _, _ = _start_live_harness(
        tmp_path,
        {
            "scenario": "concurrent_ask",
            "build_started_file": str(started),
            "build_release_file": str(release),
            "ask_reply": "I am currently executing step 1 on build_target.txt and keeping everything in scope.",
        },
    )
    try:
        async def scenario():
            app = EnforcerTuiApp(origin, run="intact", initial_planner="grok", initial_worker="grok")
            async with app.run_test(size=(140, 45)) as pilot:
                await pilot.pause(0.3)
                await _submit(pilot, app, "Create build_target.txt")
                await _wait_for(pilot, lambda: (app._job() or {}).get("phase") == "Plan ready", label="Plan ready")

                # Approve build -> builder pauses on hold flag while actively Executing
                await pilot.press("ctrl+y")
                await _wait_for(pilot, lambda: started.exists() and (app._job() or {}).get("phase") == "Executing", label="Builder active")

                # Talk to the orchestrator DURING the active build!
                await _submit(pilot, app, "What step are you working on right now?")
                await _wait_for(
                    pilot,
                    lambda: any("keeping everything in scope" in (m.get("text") or "") for m in (app._job() or {}).get("messages", [])),
                    timeout=20.0,
                    label="Concurrent orchestrator answer delivered",
                )
                # Builder is STILL alive & undisturbed in Executing phase!
                assert app._job()["phase"] == "Executing"

                # Release builder -> completes write and passes independent check
                release.write_text("go", encoding="utf-8")
                await _wait_for(pilot, lambda: (app._job() or {}).get("phase") == "Check passed", timeout=25.0, label="Build finished after chat")
                assert (project / "build_target.txt").read_text(encoding="utf-8").strip() == "DONE_OK"

        asyncio.run(scenario())
    finally:
        release.write_text("go", encoding="utf-8")
        _stop_live_harness(proc, client)


def test_e2e_steer_interrupts_active_turn_and_replans(tmp_path):
    started = tmp_path / "plan_started.flag"
    release = tmp_path / "plan_release.flag"
    proc, origin, client, _, _, _ = _start_live_harness(
        tmp_path,
        {
            "scenario": "steer_replan",
            "plan_started_file": str(started),
            "plan_release_file": str(release),
        },
    )
    try:
        async def scenario():
            app = EnforcerTuiApp(origin, run="intact", initial_planner="grok", initial_worker="grok")
            async with app.run_test(size=(140, 45)) as pilot:
                await pilot.pause(0.3)
                await _submit(pilot, app, "Create slow_orig.txt")
                await _wait_for(pilot, lambda: started.exists() and (app._job() or {}).get("phase") == "Planning", label="Slow planning started")

                # Mid-turn /steer interrupts and replans automatically to steered_file.txt
                await _submit(pilot, app, "/steer Switch immediately to steered_file.txt")
                await _wait_for(
                    pilot,
                    lambda: (app._job() or {}).get("phase") == "Plan ready"
                    and (app._job() or {}).get("spec", {}).get("files") == ["steered_file.txt"],
                    timeout=25.0,
                    label="Steered plan delivered",
                )
                assert app._job()["round"] >= 2

        asyncio.run(scenario())
    finally:
        release.write_text("go", encoding="utf-8")
        _stop_live_harness(proc, client)


def test_e2e_auto_mode_and_multi_round_goal_mode(tmp_path):
    counter_file = tmp_path / "build_count.txt"
    proc, origin, client, project, _, scenario_file = _start_live_harness(
        tmp_path, {"scenario": "auto_mode"}
    )
    try:
        # Write checker script for Goal mode
        (project / "check_goal.py").write_text(
            "import pathlib, sys\n"
            "txt = pathlib.Path('goal.txt').read_text(encoding='utf-8').strip()\n"
            "print('goal.txt holds', txt)\n"
            "sys.exit(0 if txt == 'PASS' else 1)\n",
            encoding="utf-8",
        )
        goal_check = f'"{sys.executable}" check_goal.py'

        async def scenario():
            app = EnforcerTuiApp(origin, run="intact", initial_planner="grok", initial_worker="grok")
            async with app.run_test(size=(140, 45)) as pilot:
                await pilot.pause(0.3)

                # 1. Unattended /auto mode: single pass without manual approval
                await _submit(pilot, app, "/auto Create auto_result.txt")
                await _wait_for(
                    pilot,
                    lambda: (app._job() or {}).get("phase") == "Check passed"
                    and (app._job() or {}).get("auto", {}).get("verified") is True,
                    timeout=35.0,
                    label="Auto mode completed 1 pass",
                )
                assert (project / "auto_result.txt").read_text(encoding="utf-8").strip() == "AUTO_OK"
                assert app._job()["auto"]["attempts"] == 1

                # 2. Switch scenario to multi-round /goal mode with --check
                scenario_file.write_text(
                    json.dumps(
                        {
                            "scenario": "goal_mode",
                            "build_counter_file": str(counter_file),
                            "goal_check": goal_check,
                        }
                    ),
                    encoding="utf-8",
                )
                await _submit(pilot, app, "/new")
                await _submit(pilot, app, f"/goal 4 Make goal.txt hold PASS --check {goal_check}")
                await _wait_for(
                    pilot,
                    lambda: (app._job() or {}).get("phase") == "Check passed"
                    and (app._job() or {}).get("auto", {}).get("attempts") == 2
                    and (app._job() or {}).get("auto", {}).get("verified") is True,
                    timeout=45.0,
                    label="Goal mode recovered on attempt 2",
                )
                job = app._job()
                assert (project / "goal.txt").read_text(encoding="utf-8").strip() == "PASS"
                assert job["round"] == 2
                assert job["check_cmd"] == goal_check  # Locked check preserved despite planner trying to weaken it!
                assert job["auto"]["verified"] is True

        asyncio.run(scenario())
    finally:
        _stop_live_harness(proc, client)


def test_e2e_theme_switching_via_command_and_f6_modal(tmp_path):
    proc, origin, client, _, _, _ = _start_live_harness(tmp_path, {"scenario": "auto_mode"})
    try:
        async def scenario():
            app = EnforcerTuiApp(origin, run="intact", initial_planner="grok", initial_worker="grok")
            async with app.run_test(size=(140, 45)) as pilot:
                await pilot.pause(0.3)
                assert app.theme == "obsidian-iris"

                await _submit(pilot, app, "/theme tokyo-night")
                await pilot.pause(0.1)
                assert app.theme == "tokyo-night"

                await pilot.press("f6")
                await pilot.pause(0.15)
                assert isinstance(app.screen, PickerModal)
                await pilot.press("enter")
                await pilot.pause(0.15)
                assert app.theme == "obsidian-iris"

        asyncio.run(scenario())
    finally:
        _stop_live_harness(proc, client)

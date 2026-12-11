"""Tests for Enforcer Harness v2 SSE push stream (/events), live diff (/diff),
undone-file diff extraction, draft assistant, and clean daemon shutdown (/shutdown)."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "vendor/lih/src")]

from eh.diff_view import collect_diff
from eh.draft_assist import ask_assistant
from eh.snapshot import Snapshot
from eh.tui.client import CockpitClient


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_diff_view_categorizes_in_scope_unscoped_and_undone(tmp_path):
    project = tmp_path / "proj"
    workspace = tmp_path / "ws"
    project.mkdir()
    workspace.mkdir()

    # Initialize a non-git project watched by Snapshot (proves diff works without project .git!)
    (project / "approved.py").write_text("x = 1\n", encoding="utf-8")
    (project / "secret.py").write_text("ok = True\n", encoding="utf-8")
    snap = Snapshot(project, workspace / "snapshots")
    snap.take()

    # Simulate an edit to an approved file + an edit to an unscoped file
    (project / "approved.py").write_text("x = 2\ny = 3\n", encoding="utf-8")
    (project / "secret.py").write_text("ok = False\n", encoding="utf-8")

    # Simulate an undone file put back by Snapshot
    undone_file = workspace / "project-jobs" / "task-1" / "gen-1" / "session-neon" / "undone" / "secret.py"
    undone_file.parent.mkdir(parents=True)
    undone_file.write_text("ok = 'hacked'\n", encoding="utf-8")

    job = {"id": "task-1", "spec": {"files": ["approved.py"]}}
    data = collect_diff(project, workspace, job)

    assert data["source"] == "snapshot"
    by_path = {f["path"]: f for f in data["files"]}
    assert by_path["approved.py"]["scope"] == "in_scope"
    assert by_path["approved.py"]["added"] >= 2
    assert by_path["secret.py"]["scope"] == "unscoped"
    assert len(data["undone"]) == 1
    assert data["undone"][0]["path"] == "secret.py"
    assert "+ok = 'hacked'" in data["undone"][0]["diff"]
    assert data["summary"]["in_scope_count"] == 1
    assert data["summary"]["unscoped_count"] == 1
    assert data["summary"]["undone_count"] == 1


def test_draft_assist_uses_subscription_invoker_without_hermes(tmp_path):
    class FakeOperator:
        def execute(self, run, action, args):
            assert run == "false-green"
            assert action == "inspect"
            return {
                "run": run,
                "controller": {"phase": "BLOCKED"},
                "authority_pin": "a" * 64,
                "rules": [{"id": "CHAT-FOREIGN", "status": "FAIL", "statement": "Owner check"}],
                "teeth": [{"id": "agent-cannot-pass", "status": "enforced", "program": "agent_cannot_pass"}],
                "routes": {"project.plan": {}},
                "drafts": [],
            }

    seen = {}

    def fake_invoke(lane, prompt, directory):
        seen["lane"] = lane
        seen["prompt"] = prompt
        seen["dir_existed"] = directory.is_dir()
        return "CHAT-FOREIGN failed because ENFORCE_OWNER is False."

    res = ask_assistant(FakeOperator(), "false-green", "Why did false-green block?", invoker=fake_invoke)
    assert res["phase"] == "BLOCKED"
    assert "CHAT-FOREIGN" in res["answer"]
    assert "CHAT-FOREIGN" in seen["prompt"]
    assert seen["dir_existed"] is True


def test_cockpit_sse_diff_and_shutdown(tmp_path):
    project = tmp_path / "proj"
    workspace = tmp_path / "ws"
    project.mkdir()
    (project / "hello.txt").write_text("v1\n", encoding="utf-8")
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
    try:
        # Wait for health
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            try:
                h = client.get("/health", timeout=1.0)
                if h.get("service") == "enforcer-harness":
                    break
            except Exception:
                time.sleep(0.15)
        else:
            raise AssertionError("Cockpit did not become healthy")

        # 1. Verify SSE /events pushes an initial state frame rapidly
        received = []
        ev = threading.Event()

        def on_state(snap):
            received.append(snap)
            ev.set()

        client.start_sse(None, on_state)
        assert ev.wait(timeout=5.0), "Did not receive initial SSE state event"
        assert received[0]["project"] == str(project.resolve())
        client.stop_sse()

        # 2. Verify /diff works cleanly on loopback
        diff_res = client.get_diff()
        assert diff_res["project"] == str(project.resolve())
        assert "summary" in diff_res

        # 3. Verify POST /shutdown exits the server cleanly
        shut = client.shutdown_daemon()
        assert shut.get("stopped") is True
        assert proc.wait(timeout=10) == 0
    finally:
        client.stop_sse()
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)

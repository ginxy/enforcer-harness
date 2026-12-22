"""Tests for unified Enforcer Harness upgrades: OPA pin, agy-first defaults, cross-family reviewer,
rounds/turns/discuss/steer/recheck/allow_program, new daemon routes, CockpitClient SSE, and MCP events.
"""

from __future__ import annotations

import json
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

import enforcer.runner as runner_module
from enforcer.accounts import default_lanes
from enforcer.client import CockpitClient
from enforcer.law_engine import evaluate_contract, find_opa_binary, seal_authority
from enforcer.mcp_entry import MCPEntry
from enforcer.project_runs import ProjectRuns, project_tests
from enforcer.reviewer import choose_reviewer_lane
from enforcer.runner import TaskRunner
from enforcer.server import EnforcerDaemon


def test_find_opa_binary_resolves_local_tools_opa():
    opa = find_opa_binary()
    assert opa is not None
    assert opa.is_file()
    assert ".tools" in opa.parts


def test_opa_contract_evaluation_end_to_end(tmp_path: Path):
    cand = tmp_path / "cand"
    cand.mkdir()
    (cand / "app.py").write_text("x = 1\n", encoding="utf-8")
    auth = tmp_path / "auth"
    contract = {
        "version": 1,
        "rules": [
            {"id": "R1", "statement": "Must pass", "requires": []},
        ],
    }
    rego = """package lih
decision := {"allow": allow, "rules": rules, "blocked_by": blocked} if {
    rules := {"R1": {"status": input.observations.R1.status, "reason": input.observations.R1.reason}}
    blocked := [id | some id; rules[id].status != "PASS"]
    allow := count(blocked) == 0
}
"""
    pin = seal_authority(contract, auth, rego_files={"gate.rego": rego})["authority_sha256"]
    v_pass = evaluate_contract(auth, pin, cand, ["app.py"], {"R1": {"status": "PASS", "reason": "ok"}})
    assert v_pass.allow is True and v_pass.engine == "opa-rego"
    v_fail = evaluate_contract(auth, pin, cand, ["app.py"], {"R1": {"status": "FAIL", "reason": "bad"}})
    assert v_fail.allow is False and "R1" in v_fail.blocked_by


def test_default_lanes_prefers_signed_in_agy():
    only_agy = [
        {"id": "agy", "installed": True, "signed_in": True},
        {"id": "grok", "installed": True, "signed_in": None},
        {"id": "codex", "installed": True, "signed_in": False},
        {"id": "claude", "installed": True, "signed_in": False},
    ]
    assert default_lanes(only_agy) == ("neon", "neon-worker")

    only_codex = [
        {"id": "agy", "installed": True, "signed_in": False},
        {"id": "codex", "installed": True, "signed_in": True},
    ]
    assert default_lanes(only_codex) == ("codex", "codex")


def test_reviewer_falls_back_to_cross_family_agy_not_unsigned_grok(monkeypatch):
    monkeypatch.delenv("EHAR_REVIEWER", raising=False)
    monkeypatch.setattr("enforcer.reviewer.shutil.which", lambda cli: f"/bin/{cli}")
    monkeypatch.setattr("enforcer.reviewer.login_problem", lambda cli: "")
    only_agy = [
        {"id": "agy", "installed": True, "signed_in": True},
        {"id": "grok", "installed": True, "signed_in": None},
        {"id": "codex", "installed": True, "signed_in": False},
        {"id": "claude", "installed": True, "signed_in": False},
    ]
    assert choose_reviewer_lane("neon", accounts=only_agy) == "opus-google"
    assert choose_reviewer_lane("opus-google", accounts=only_agy) == "neon"


def test_project_tests_detection(tmp_path: Path):
    (tmp_path / "pyproject.toml").write_text("[tool.pytest.ini_options]\ntestpaths = ['tests']\n", encoding="utf-8")
    (tmp_path / "package.json").write_text(json.dumps({"scripts": {"test": "vitest"}}), encoding="utf-8")
    detected = project_tests(tmp_path)
    assert "python -m pytest -q" in detected
    assert "npm test" in detected


def test_rounds_turns_discuss_recheck_and_allow_program(tmp_path: Path, monkeypatch):
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "ok.txt").write_text("hi", encoding="utf-8")
    ws = tmp_path / "ws"
    runs = ProjectRuns(ws / "operator.sqlite3")
    runner = TaskRunner(runs, ws)

    class _Fake:
        def __init__(self, cli, model, project, policy, emit, tick, records, **kw):
            self.policy = policy
            self.emit = emit
            self.session_id = "s-test"

        def run(self, prompt: str) -> str:
            if prompt.startswith("You are the planner in Enforcer Harness answering"):
                return "ok.txt contains hi."
            if "You are the planner" in prompt:
                return json.dumps({"summary": "Write ok", "files": ["ok.txt"], "steps": ["write"], "programs": [], "check": ""})
            self.emit("refused", "program 'pytest' is not in the approved programs list")
            return "Updated ok.txt"

    monkeypatch.setattr(runner_module, "open_session", _Fake)
    chk = f'"{sys.executable}" -c "import pathlib,sys; sys.exit(0 if pathlib.Path(\'ok.txt\').read_text()==\'hi\' else 1)"'
    task = runs.create_task(project=str(proj), request="Check ok.txt", planner="neon", worker="neon-worker", check_cmd=chk)
    tid = task["task_id"]

    runner.plan(tid)
    t1 = runs.get(tid)
    assert t1["phase"] == "Plan ready"
    assert len(t1["rounds"]) == 1
    assert len(t1["turns"]) == 1
    turn_detail = runs.get_turn(tid, t1["turns"][0]["seq"])
    assert "Check ok.txt" in turn_detail["prompt"]

    runner.discuss(tid, "What is in ok.txt?")
    t2 = runs.get(tid)
    assert t2["phase"] == "Plan ready"
    assert any(m["role"] == "Planner" and "hi" in m["text"] for m in t2["messages"])

    runner.approve(tid)
    t3 = runs.get(tid)
    assert t3["phase"] == "Check passed"
    assert "pytest" in t3["asked_programs"]

    runner.allow_program(tid, "pytest")
    t4 = runs.get(tid)
    assert "pytest" in t4["spec"]["programs"]

    runner.recheck(tid)
    assert runs.get(tid)["phase"] == "Check passed"


def test_mcp_records_events_to_workspace(tmp_path: Path):
    ws = tmp_path / "ws"
    entry = MCPEntry(project=tmp_path, workspace=ws)
    r1 = entry.call("project.status", {})
    r2 = entry.call("unknown.intent", {})
    assert r1["ok"] is True
    assert r2["ok"] is False and r2["miss"] is True
    log = ws / "mcp_events.jsonl"
    assert log.is_file()
    lines = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert len(lines) == 2
    assert lines[0]["kind"] == "call" and lines[1]["kind"] == "miss"


def test_daemon_unified_routes_ui_assets_and_client_sse(tmp_path: Path):
    proj = tmp_path / "proj"
    proj.mkdir()
    daemon = EnforcerDaemon(proj, tmp_path / "ws", port=0)
    info = daemon.start()
    client = CockpitClient(info["url"], token=info["token"])
    try:
        # Static assets serve cleanly.
        for asset in ("/", "/style.css", "/flow.js", "/app.js"):
            with urllib.request.urlopen(info["url"] + asset, timeout=5) as r:
                assert r.status == 200
                body = r.read().decode("utf-8")
                assert len(body) > 100

        # SSE delivers hello + state.
        seen: list[str] = []
        done = threading.Event()

        def on_ev(name: str, data: dict):
            seen.append(name)
            if "hello" in seen and "state" in seen:
                done.set()

        client.start_sse(on_ev)
        assert done.wait(5.0), f"Expected hello+state SSE events, got {seen}"
        client.stop_sse()

        # Drafts save -> preview -> review round-trip.
        saved = client.draft_save(
            kind="law",
            key="L1",
            base_pin="a" * 64,
            before={"id": "L1", "requires": ["A"]},
            after={"id": "L1", "requires": ["A", "B"]},
        )["draft"]
        prev = client.draft_preview(saved["draft_id"], "a" * 64)
        assert prev["eligible_auto_seal"] is True
        rev = client.draft_review(saved["draft_id"], "a" * 64, operator_override=True)["draft"]
        assert rev["status"] == "sealed"
        assert len(client.drafts()["drafts"]) == 1

        # MCP probe + forget memory round-trip.
        probe = client.mcp_probe(intent="project.status")["result"]
        assert probe["ok"] is True
        assert "routes" in client.mcp()

        rem = client.remember("Keep tests green", kind="instruction")
        assert rem["stored"] is True
        assert client.forget_memory("hybrid", rem["doc_id"])["removed"] is True
    finally:
        client.stop_sse()
        daemon.stop()


def test_gui_slash_command_parser_and_api(tmp_path: Path, monkeypatch):
    from enforcer.operator_prompt import parse_operator_prompt

    assert parse_operator_prompt("/gui").action == "gui"
    assert parse_operator_prompt("/gui extra").action == "error"

    opened: list[str] = []
    monkeypatch.setattr("enforcer.server.webbrowser.open", lambda url: opened.append(url) or True)

    proj = tmp_path / "proj"
    proj.mkdir()
    daemon = EnforcerDaemon(proj, tmp_path / "ws", port=0)
    info = daemon.start()
    client = CockpitClient(info["url"], token=info["token"])
    try:
        res = client.post_prompt("/gui")
        assert res["action"] == "gui"
        assert res["url"].startswith(info["url"])
        assert opened == [res["url"]]
    finally:
        daemon.stop()


@pytest.mark.asyncio
async def test_tui_gui_slash_command_opens_browser(tmp_path: Path, monkeypatch):
    from enforcer.tui.app import EnforcerCockpitApp

    app = EnforcerCockpitApp(tmp_path, tmp_path / ".enforcer")
    called: list[bool] = []
    monkeypatch.setattr(app.client, "open_browser", lambda: called.append(True) or {"url": app.client.origin})
    async with app.run_test(size=(110, 32)) as pilot:
        for ch in "/gui":
            await pilot.press(ch)
        await pilot.press("enter")
        await pilot.pause()
        assert called == [True]

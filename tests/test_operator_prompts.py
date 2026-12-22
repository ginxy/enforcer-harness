"""Every operator prompt, offline: manual waits, auto and goal do not."""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

import enforcer.runner as runner_module
from enforcer.cli import main
from enforcer.memory import Keeper
from enforcer.operator_prompt import parse_operator_prompt, run_operator_prompt
from enforcer.project_runs import ProjectRuns
from enforcer.prompts import build_prompt, gate_prompt, plan_prompt
from enforcer.runner import TaskRunner
from enforcer.server import EnforcerDaemon
from enforcer.types import ContractError

CHECK_OK = f'"{sys.executable}" -c "import pathlib,sys; sys.exit(0 if pathlib.Path(\'ok.txt\').exists() else 1)"'
PLAN_JSON = {"summary": "Create ok.txt", "files": ["ok.txt"], "steps": ["Write ok.txt"], "check": "echo replaced"}


class FakeSession:
    prompts: list[str] = []
    behaviour: dict = {"writes": True}

    def __init__(self, cli, model, project, policy, emit, tick, records):
        self.project, self.policy, self.emit, self.tick = Path(project), policy, emit, tick

    def run(self, prompt: str) -> str:
        FakeSession.prompts.append(prompt)
        self.tick()
        if FakeSession.behaviour.get("hang"):
            while True:
                self.tick()
                time.sleep(0.02)
        if "You are the planner" in prompt:
            self.emit("tool", "Reading project")
            return "```json\n" + json.dumps(PLAN_JSON) + "\n```"
        (self.project / "ok.txt").write_text("ok", encoding="utf-8")
        return "Changed ok.txt."


@pytest.fixture
def fake_cli(monkeypatch):
    FakeSession.prompts = []
    FakeSession.behaviour = {"writes": True}
    monkeypatch.setattr(
        runner_module,
        "open_session",
        lambda cli, model, project, policy, emit, tick, records: FakeSession(
            cli, model, project, policy, emit, tick, records
        ),
    )
    return FakeSession


@pytest.fixture
def env(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    workspace = tmp_path / "ws"
    workspace.mkdir()
    runs = ProjectRuns(workspace / "operator.sqlite3")
    runner = TaskRunner(runs, workspace)
    return project, workspace, runs, runner


def _line(request: str, check: str = CHECK_OK) -> str:
    return f"{request} --check {check}"


def test_plan_and_build_prompts_carry_the_contract():
    plan = plan_prompt(
        request="Add hello",
        check_cmd="pytest -q",
        note="the file was empty",
        standing=["Keep the greeting short."],
        mode="goal",
    )
    assert plan.startswith("You are the planner in Enforcer Harness.")
    assert "Goal mode" in plan
    assert "pytest -q" in plan
    assert "the file was empty" in plan
    assert "Keep the greeting short." in plan
    assert "You never accept" in plan
    built = build_prompt(
        request="Add hello",
        plan="Write app.py",
        files=["app.py"],
        check_cmd="pytest -q",
        standing=["Keep the greeting short."],
    )
    assert built.startswith("You are the builder in Enforcer Harness.")
    assert "You are the planner" not in built
    assert "app.py" in built
    assert "BLOCKED:" in built
    assert "pytest -q" in built
    assert "You never accept" in built
    gate = gate_prompt(request="Add hello", plan="Write app.py", gate_format="Return JSON")
    assert "You are the planner" not in gate
    assert gate.startswith("You are preparing sealed verification rules")


@pytest.mark.parametrize(
    ("line", "action", "mode", "request_text", "check"),
    [
        ("Add hello", "new", "", "Add hello", ""),
        ("Add hello --check pytest -q", "new", "", "Add hello", "pytest -q"),
        ("/auto Add hello", "new", "auto", "Add hello", ""),
        ("/goal Add hello --check pytest -q", "new", "goal", "Add hello", "pytest -q"),
        ("/approve", "approve", "", "", ""),
        ("/revise the check was weak", "revise", "", "", ""),
        ("/stop", "stop", "", "", ""),
        ("/drive", "drive", "", "", ""),
        ("/check pytest -q", "check", "", "", "pytest -q"),
        ("/remember Always run pytest", "remember", "", "", ""),
        ("/theme tokyo-night", "theme", "", "", ""),
        ("/model planner grok-4", "model", "", "", ""),
    ],
)
def test_parse_every_prompt(line, action, mode, request_text, check):
    cmd = parse_operator_prompt(line)
    assert cmd.action == action
    assert cmd.mode == mode
    assert cmd.error == ""
    if request_text:
        assert cmd.request == request_text
    if check:
        assert cmd.check == check
    if action == "revise":
        assert cmd.note == "the check was weak"
    if action == "remember":
        assert cmd.remember == "Always run pytest"
    if action == "theme":
        assert cmd.theme == "tokyo-night"
    if action == "model":
        assert (cmd.model_role, cmd.model_id) == ("planner", "grok-4")


@pytest.mark.parametrize(
    "line",
    ["", "/auto", "/goal", "/check", "/model planner", "/nope", "/approve now", "   "],
)
def test_parse_refuses_incomplete_prompts(line):
    assert parse_operator_prompt(line).action == "error"


def test_manual_prompt_waits_and_approve_builds(env, fake_cli):
    project, workspace, runs, runner = env
    Keeper(workspace / "memory.sqlite3").admit(
        "Keep the greeting short.", {"acted": True, "selected_option": "instruction"}
    )
    result = run_operator_prompt(
        _line("Create ok.txt"), project=project, workspace=workspace, runs=runs, runner=runner, sync=True
    )
    task = runs.get(result["task_id"])
    assert task["phase"] == "Plan ready"
    assert task["mode"] == ""
    assert task["check_cmd"] == CHECK_OK
    assert not (project / "ok.txt").exists()
    assert "You are the planner" in FakeSession.prompts[0]
    assert CHECK_OK in FakeSession.prompts[0]
    assert "Keep the greeting short." in FakeSession.prompts[0]
    assert "Manual mode" in FakeSession.prompts[0]
    run_operator_prompt("/approve", project=project, workspace=workspace, runs=runs, runner=runner, sync=True)
    done = runs.get(result["task_id"])
    assert done["phase"] == "Check passed"
    assert (project / "ok.txt").read_text(encoding="utf-8") == "ok"
    assert "You are the builder" in FakeSession.prompts[1]
    assert "You are the planner" not in FakeSession.prompts[1]


def test_revise_feeds_the_note_into_the_next_plan(env, fake_cli):
    project, workspace, runs, runner = env
    run_operator_prompt(
        _line("Create ok.txt"), project=project, workspace=workspace, runs=runs, runner=runner, sync=True
    )
    run_operator_prompt(
        "/revise the file was empty", project=project, workspace=workspace, runs=runs, runner=runner, sync=True
    )
    assert runs.latest(str(project))["phase"] == "Plan ready"
    assert "the file was empty" in FakeSession.prompts[-1]
    assert not (project / "ok.txt").exists()


def test_auto_prompt_finishes_without_approval(env, fake_cli):
    project, workspace, runs, runner = env
    result = run_operator_prompt(
        "/auto " + _line("Create ok.txt"),
        project=project, workspace=workspace, runs=runs, runner=runner, sync=True,
    )
    task = runs.get(result["task_id"])
    assert task["mode"] == "auto"
    assert task["phase"] == "Check passed"
    assert "Automatic mode" in FakeSession.prompts[0]
    assert any("Automatic mode finished · Check passed" in event["message"] for event in task["events"])


def test_goal_prompt_keeps_the_locked_check(env, fake_cli):
    project, workspace, runs, runner = env
    result = run_operator_prompt(
        "/goal " + _line("Create ok.txt"),
        project=project, workspace=workspace, runs=runs, runner=runner, sync=True,
    )
    task = runs.get(result["task_id"])
    assert task["mode"] == "goal"
    assert task["phase"] == "Check passed"
    assert task["check_cmd"] == CHECK_OK
    assert "Goal mode" in FakeSession.prompts[0]
    assert any("Automatic mode finished · Goal reached" in event["message"] for event in task["events"])
    assert "echo replaced" not in task["check_cmd"]


def test_check_command_can_be_replaced_before_approve(env, fake_cli):
    project, workspace, runs, runner = env
    run_operator_prompt(
        _line("Create ok.txt"), project=project, workspace=workspace, runs=runs, runner=runner, sync=True
    )
    run_operator_prompt(
        "/check pytest -q", project=project, workspace=workspace, runs=runs, runner=runner, sync=True
    )
    assert runs.latest(str(project))["check_cmd"] == "pytest -q"
    with pytest.raises(ContractError):
        run_operator_prompt(
            "/check git push origin main",
            project=project, workspace=workspace, runs=runs, runner=runner, sync=True,
        )


def test_review_concern_replans_then_the_check_still_decides(env, fake_cli):
    project, workspace, runs, runner = env
    seen = {"n": 0}

    def review(request, plan, planner_lane=""):
        seen["n"] += 1
        if seen["n"] == 1:
            return {"ran": True, "concern": True, "detail": "name the file", "lane": "test"}
        return {"ran": True, "concern": False, "detail": "ok", "lane": "test"}

    runner.review_fn = review
    run_operator_prompt(
        "/auto " + _line("Create ok.txt"),
        project=project, workspace=workspace, runs=runs, runner=runner, sync=True,
    )
    task = runs.latest(str(project))
    assert task["phase"] == "Check passed"
    assert seen["n"] >= 2
    assert any("Review concern" in event["message"] for event in task["events"])
    assert sum("You are the planner" in prompt for prompt in FakeSession.prompts) >= 2


def test_drive_continues_a_ready_automatic_plan(env, fake_cli):
    project, workspace, runs, runner = env
    task = runs.create_task(project=str(project), request="Create ok.txt", mode="auto", check_cmd=CHECK_OK)
    runner.plan(task["task_id"])
    assert runs.get(task["task_id"])["phase"] == "Plan ready"
    assert not (project / "ok.txt").exists()
    run_operator_prompt("/drive", project=project, workspace=workspace, runs=runs, runner=runner, sync=True)
    assert runs.get(task["task_id"])["phase"] == "Check passed"
    assert (project / "ok.txt").read_text(encoding="utf-8") == "ok"


def test_stop_prompt_interrupts_a_running_turn(env, fake_cli):
    project, workspace, runs, runner = env
    FakeSession.behaviour = {"hang": True}
    result = run_operator_prompt(
        _line("Create ok.txt"), project=project, workspace=workspace, runs=runs, runner=runner, sync=False
    )
    task_id = result["task_id"]
    deadline = time.time() + 10
    while runs.get(task_id)["phase"] != "Planning" and time.time() < deadline:
        time.sleep(0.02)
    run_operator_prompt("/stop", project=project, workspace=workspace, runs=runs, runner=runner, sync=True)
    for _ in range(500):
        if not runner.is_running(task_id):
            break
        time.sleep(0.02)
    assert runs.get(task_id)["phase"] == "Interrupted"


def test_cli_prompt_manual_waits_then_approve(env, fake_cli):
    project, workspace, _runs, _runner = env
    base = ["--project", str(project), "--workspace", str(workspace), "prompt"]
    assert main(base + [_line("Create ok.txt")]) == 0
    assert not (project / "ok.txt").exists()
    assert main(base + ["/approve"]) == 0
    assert (project / "ok.txt").read_text(encoding="utf-8") == "ok"


@pytest.mark.asyncio
async def test_tui_prompt_sets_theme(tmp_path):
    from enforcer.tui.app import EnforcerCockpitApp

    app = EnforcerCockpitApp(tmp_path, tmp_path / ".enforcer")
    async with app.run_test(size=(110, 32)) as pilot:
        for key in "/theme tokyo-night":
            await pilot.press(key)
        await pilot.press("enter")
        assert app.theme == "tokyo-night"


def test_cli_prompt_refuses_unknown_and_missing_task(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    workspace = tmp_path / "ws"
    base = ["--project", str(project), "--workspace", str(workspace), "prompt"]
    assert main(base + ["/nope"]) == 2
    assert main(base + ["/approve"]) == 2


def test_daemon_prompt_manual_waits_then_approve(tmp_path, fake_cli):
    project = tmp_path / "proj"
    project.mkdir()
    daemon = EnforcerDaemon(project, tmp_path / "ws", port=0)
    info = daemon.start()

    def call(path: str, body: dict, token: str | None = info["token"]):
        headers = {"Content-Type": "application/json", "Origin": info["url"]}
        if token:
            headers["X-Enforcer-Token"] = token
        req = urllib.request.Request(
            info["url"] + path,
            data=json.dumps(body).encode("utf-8"),
            method="POST",
            headers=headers,
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return resp.status, json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read() or b"{}")

    def wait_for(task_id: str, phases: set[str]) -> str:
        deadline = time.time() + 20
        while time.time() < deadline:
            phase = daemon.state.runs.get(task_id)["phase"]
            if phase in phases:
                return phase
            time.sleep(0.05)
        return daemon.state.runs.get(task_id)["phase"]

    try:
        assert call("/api/prompt", {"text": "/approve"}, token="")[0] == 401
        status, created = call("/api/prompt", {"text": _line("Create ok.txt")})
        assert status == 202
        assert "Approve" in created["message"]
        task_id = created["task_id"]
        assert wait_for(task_id, {"Plan ready", "Failed"}) == "Plan ready"
        assert not (project / "ok.txt").exists()
        assert call("/api/prompt", {"text": "/approve"})[0] == 202
        assert wait_for(task_id, {"Check passed", "Check failed", "Failed"}) == "Check passed"
        assert (project / "ok.txt").read_text(encoding="utf-8") == "ok"
        page = urllib.request.urlopen(info["url"] + "/", timeout=5).read().decode("utf-8")
        assert 'id="prompt-line"' in page
        remembered = call("/api/prompt", {"text": "/remember Always run pytest"})
        assert remembered[0] == 200
        assert daemon.state.keeper.startup()["lines"] == ["Always run pytest"]
    finally:
        daemon.stop()

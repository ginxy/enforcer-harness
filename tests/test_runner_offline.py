"""Offline tests for the task runner, policy adapters and guards. No subscription CLI is started here."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

import enforcer.runner as runner_module
from enforcer.os_guard import check_command
from enforcer.policy import Policy
from enforcer.project_runs import ProjectRuns
from enforcer.runner import TaskRunner, parse_plan
from enforcer.types import ContractError


PLAN_JSON = {
    "summary": "Create ok.txt",
    "files": ["ok.txt"],
    "steps": ["Write ok.txt"],
    "check": "",
}
CHECK_OK = f'"{sys.executable}" -c "import pathlib,sys; sys.exit(0 if pathlib.Path(\'ok.txt\').exists() else 1)"'


class FakeSession:
    """Stands in for a live CLI session. The planner returns a JSON plan; the builder writes the approved file."""

    behaviour: dict = {"writes": True}

    def __init__(self, cli, model, project, policy, emit, tick, records):
        self.cli, self.project, self.policy, self.emit, self.tick = cli, Path(project), policy, emit, tick

    def run(self, prompt: str) -> str:
        self.tick()
        if FakeSession.behaviour.get("hang"):
            while True:  # A turn that never finishes until the operator stops it.
                self.tick()
                time.sleep(0.02)
        if "You are the planner" in prompt:
            self.emit("tool", "Reading project")
            return "Here is the plan:\n```json\n" + json.dumps(PLAN_JSON) + "\n```"
        ok, reason = self.policy.write("ok.txt")
        assert ok, reason
        if self.behaviour["writes"]:
            (self.project / "ok.txt").write_text("ok", encoding="utf-8")
        return "Done."


@pytest.fixture
def fake_cli(monkeypatch):
    FakeSession.behaviour = {"writes": True}
    monkeypatch.setattr(runner_module, "open_session", lambda cli, model, project, policy, emit, tick, records:
                        FakeSession(cli, model, project, policy, emit, tick, records))
    return FakeSession


@pytest.fixture
def env(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    workspace = tmp_path / "ws"
    runs = ProjectRuns(workspace / "operator.sqlite3")
    events: list[tuple[str, dict]] = []
    runner = TaskRunner(runs, workspace, publish=lambda kind, data: events.append((kind, data)))
    return project, runs, runner, events


def _task(runs, project, **kw):
    return runs.create_task(project=str(project), request="Create ok.txt", check_cmd=kw.pop("check", CHECK_OK), **kw)


def test_parse_plan_accepts_fenced_and_bare_json():
    fenced = parse_plan("text ```json\n" + json.dumps(PLAN_JSON) + "\n``` more")
    bare = parse_plan(json.dumps(PLAN_JSON))
    assert fenced["files"] == bare["files"] == ["ok.txt"]


@pytest.mark.parametrize("bad", ["../escape.txt", "C:/Windows/x.txt", "/etc/passwd"])
def test_parse_plan_refuses_paths_outside_project(bad):
    with pytest.raises(ValueError):
        parse_plan(json.dumps({"files": [bad]}))


def test_parse_plan_refuses_non_json():
    with pytest.raises(ValueError):
        parse_plan("I think you should change a file.")


def test_manual_plan_then_approve_passes_check(env, fake_cli):
    project, runs, runner, events = env
    task = _task(runs, project)
    runner.plan(task["task_id"])
    planned = runs.get(task["task_id"])
    assert planned["phase"] == "Plan ready"
    assert planned["spec"]["files"] == ["ok.txt"]
    assert planned["check_cmd"] == CHECK_OK  # the operator's check is kept
    runner.approve(task["task_id"])
    done = runs.get(task["task_id"])
    assert done["phase"] == "Check passed"
    assert (project / "ok.txt").read_text(encoding="utf-8") == "ok"


def test_stop_interrupts_a_running_turn(env, fake_cli):
    project, runs, runner, _ = env
    FakeSession.behaviour = {"writes": True, "hang": True}
    task = _task(runs, project)
    runner.background(task["task_id"], runner.plan)
    deadline = time.time() + 10
    while runs.get(task["task_id"])["phase"] != "Planning" and time.time() < deadline:
        time.sleep(0.02)
    runner.stop(task["task_id"])
    for _ in range(500):
        if not runner.is_running(task["task_id"]):
            break
        time.sleep(0.02)
    assert runs.get(task["task_id"])["phase"] == "Interrupted"
    assert any("Stopped by the operator" in e["message"] for e in runs.get(task["task_id"])["events"])


def test_approve_refuses_when_no_plan_is_ready(env, fake_cli):
    project, runs, runner, _ = env
    task = _task(runs, project)
    with pytest.raises(ContractError):
        runner.approve(task["task_id"])


def test_failed_check_is_reported_not_hidden(env, fake_cli):
    project, runs, runner, _ = env
    FakeSession.behaviour = {"writes": False}  # The builder claims success but writes nothing.
    task = _task(runs, project)
    runner.plan(task["task_id"])
    runner.approve(task["task_id"])
    result = runs.get(task["task_id"])
    assert result["phase"] == "Check failed"
    assert result["error"]


def test_auto_mode_drives_to_check_passed(env, fake_cli):
    project, runs, runner, events = env
    task = _task(runs, project, mode="auto")
    runner.drive(task["task_id"])
    done = runs.get(task["task_id"])
    assert done["phase"] == "Check passed"
    assert any("Automatic mode finished" in e["message"] for e in done["events"])


def test_auto_mode_stops_on_failure_without_looping(env, fake_cli):
    project, runs, runner, _ = env
    FakeSession.behaviour = {"writes": False}
    task = _task(runs, project, mode="auto")
    runner.drive(task["task_id"])
    done = runs.get(task["task_id"])
    assert done["phase"] == "Check failed"
    assert any("Automatic mode stopped" in e["message"] for e in done["events"])


def test_recover_releases_orphaned_busy_task(env, fake_cli):
    project, runs, runner, _ = env
    task = _task(runs, project)
    runs.update(task["task_id"], phase="Executing", auto_patch={"owner_pid": 2_147_483_000})
    assert runner.recover() == [task["task_id"]]
    assert runs.get(task["task_id"])["phase"] == "Interrupted"


def test_recover_leaves_live_owner_alone(env, fake_cli):
    import subprocess

    project, runs, runner, _ = env
    task = _task(runs, project)
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        runs.update(task["task_id"], phase="Executing", auto_patch={"owner_pid": child.pid})
        assert runner.recover() == []  # Another live harness process owns this turn.
        assert runs.get(task["task_id"])["phase"] == "Executing"
    finally:
        child.kill()
        child.wait()


# ---- policy adapters ------------------------------------------------------------------------

def test_policy_write_scope(tmp_path):
    pol = Policy(tmp_path, mode="write", files=["ok.txt"])
    assert pol.write("ok.txt") == (True, "")
    allowed, reason = pol.write("other.txt")
    assert not allowed and "not in approved plan scope" in reason


def test_policy_read_mode_refuses_writes(tmp_path):
    pol = Policy(tmp_path, mode="read", files=["ok.txt"])
    allowed, _ = pol.write("ok.txt")
    assert not allowed


def test_policy_acp_read_allowed_edit_scoped(tmp_path):
    pol = Policy(tmp_path, mode="write", files=["ok.txt"])
    assert pol.acp({"kind": "read", "rawInput": {"file_path": "anything.txt"}})[0] is True
    assert pol.acp({"kind": "edit", "rawInput": {"file_path": "ok.txt"}})[0] is True
    assert pol.acp({"kind": "edit", "rawInput": {"file_path": "other.txt"}})[0] is False
    assert pol.acp({"kind": "edit", "rawInput": {}})[0] is False


def test_policy_shell_look_only_and_exact_check(tmp_path):
    pol = Policy(tmp_path, mode="write", files=["ok.txt"], check="python app.py")
    assert pol.shell("python app.py")[0] is True
    assert pol.shell("& python app.py")[0] is True
    assert pol.shell("git status")[0] is True
    assert pol.shell("python other.py")[0] is False


def test_relative_paths_inside_project(tmp_path):
    pol = Policy(tmp_path, mode="read")
    assert pol.relative(str(tmp_path / "src" / "a.py")) == "src/a.py"


def test_codex_change_requires_all_paths_in_scope(tmp_path):
    pol = Policy(tmp_path, mode="write", files=["ok.txt"])
    assert pol.codex_change([{"path": "ok.txt"}])[0] is True
    assert pol.codex_change([{"path": "ok.txt"}, {"path": "x.txt"}])[0] is False
    assert pol.codex_change([{}])[0] is False


# ---- OS guard false positives -----------------------------------------------------------------

@pytest.mark.parametrize("command", ["Get-ChildItem | Format-Table", "Get-Item x | format-list"])
def test_format_cmdlets_are_look_only(command):
    assert check_command(command).allowed


@pytest.mark.parametrize("command", ["format C:", "Clear-Disk -Number 1", "diskpart"])
def test_disk_destroying_commands_still_refused(command):
    assert not check_command(command).allowed


# ---- daemon routes (same runner, reached over loopback HTTP with the per-launch token) ----------

def test_daemon_task_routes_plan_approve_and_stop(tmp_path, fake_cli):
    import time
    import urllib.error
    import urllib.request

    from enforcer.server import EnforcerDaemon

    project = tmp_path / "proj"
    project.mkdir()
    daemon = EnforcerDaemon(project, tmp_path / "ws", port=0)
    info = daemon.start()

    def call(method: str, path: str, body: dict | None = None):
        data = json.dumps(body or {}).encode("utf-8")
        req = urllib.request.Request(
            info["url"] + path, data=data, method=method,
            headers={"Content-Type": "application/json", "X-Enforcer-Token": info["token"], "Origin": info["url"]},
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
        status, created = call("POST", "/api/tasks", {"request": "Create ok.txt", "check_cmd": CHECK_OK,
                                                      "planner": "grok", "worker": "grok", "start": False})
        assert status == 201
        task_id = created["task"]["task_id"]
        assert call("POST", f"/api/tasks/{task_id}/plan", {})[0] == 202
        assert wait_for(task_id, {"Plan ready", "Failed"}) == "Plan ready"
        assert call("POST", f"/api/tasks/{task_id}/approve", {})[0] == 202
        assert wait_for(task_id, {"Check passed", "Check failed", "Failed"}) == "Check passed"
        assert call("POST", f"/api/tasks/{task_id}/stop", {})[0] == 200
        assert call("POST", "/api/tasks/task-doesnotexist/approve", {})[0] == 400
        assert call("POST", f"/api/tasks/{task_id}/approve", {})[0] == 409  # Nothing ready to approve any more.
    finally:
        daemon.stop()


def test_normalize_plan_in_project_abs_programs_and_multiline_check(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    abs_inside = str((proj / "src" / "main.py").resolve())
    spec = runner_module.normalize_plan(
        {
            "summary": "Edit main",
            "files": [abs_inside],
            "steps": ["Update main"],
            "programs": ["Pytest.exe", "npm"],
            "check": "pytest -q",
        },
        project=proj,
    )
    assert spec["files"] == ["src/main.py"]
    assert spec["programs"] == ["npm", "pytest"]
    assert spec["check"] == "pytest -q"

    with pytest.raises(ValueError):
        runner_module.normalize_plan({"files": ["a.py"], "check": "echo hi\necho bye"}, project=proj)

    assert runner_module.check_problem("echo a\necho b")
    assert runner_module.check_problem("git push origin main")
    assert runner_module.check_problem("pytest -q") == ""


def test_runner_build_undoes_unscoped_writes_and_preserves_enforcer(tmp_path, monkeypatch):
    project = tmp_path / "proj"
    project.mkdir()
    workspace = project / ".enforcer"
    workspace.mkdir()
    (project / "ok.txt").write_text("before", encoding="utf-8")
    (project / "rogue.txt").write_text("keep-me", encoding="utf-8")

    class RogueBuilderSession(FakeSession):
        def run(self, prompt: str) -> str:
            if "You are the planner" in prompt:
                return json.dumps(PLAN_JSON)
            (self.project / "ok.txt").write_text("after", encoding="utf-8")
            (self.project / "rogue.txt").write_text("tampered", encoding="utf-8")
            (self.project / "extra_unscoped.txt").write_text("junk", encoding="utf-8")
            return "Done."

    monkeypatch.setattr(
        runner_module,
        "open_session",
        lambda cli, model, proj, policy, emit, tick, records: RogueBuilderSession(
            cli, model, proj, policy, emit, tick, records
        ),
    )

    runs = ProjectRuns(workspace / "operator.sqlite3")
    events: list[tuple[str, dict]] = []
    runner = TaskRunner(runs, workspace, publish=lambda kind, data: events.append((kind, data)))
    task = _task(runs, project)
    runner.plan(task["task_id"])
    runner.approve(task["task_id"])

    assert runs.get(task["task_id"])["phase"] == "Check passed"
    assert (project / "ok.txt").read_text(encoding="utf-8") == "after"
    assert (project / "rogue.txt").read_text(encoding="utf-8") == "keep-me"
    assert not (project / "extra_unscoped.txt").exists()
    assert (workspace / "operator.sqlite3").exists()
    assert any("Undone" in e[1].get("message", "") for e in events if e[0] == "task.event")

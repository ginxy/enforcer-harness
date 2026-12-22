"""Session resume and the sealed-gate path, with no subscription CLI."""

from __future__ import annotations

import json
from pathlib import Path

import enforcer.runner as runner_module
from enforcer.project_runs import ProjectRuns
from enforcer.runner import TaskRunner


PLAN = {"summary": "Create ok.txt", "files": ["ok.txt"], "steps": ["Write ok.txt"], "check": "", "requires_gate": True}
GATE = {
    "eh_gate": {
        "checks": [{"name": "has-hello", "file": "ok.txt", "kind": "contains", "value": "hello"}],
        "manual": ["The wording is for a person to read."],
    }
}


class ResumeSession:
    seen: list[str] = []

    def __init__(self, *args, **kwargs):
        ResumeSession.seen.append(str(kwargs.get("resume") or ""))
        self.session_id = "sess-1"

    def run(self, prompt: str, follow: str | None = None) -> str:
        return json.dumps(PLAN)


def test_later_turn_resumes_and_a_drop_clears_it(tmp_path, monkeypatch):
    ResumeSession.seen = []
    monkeypatch.setattr(runner_module, "open_session", lambda *args, **kwargs: ResumeSession(*args, **kwargs))
    project = tmp_path / "proj"
    project.mkdir()
    runs = ProjectRuns(tmp_path / "operator.sqlite3")
    runner = TaskRunner(runs, tmp_path / "ws")
    task = runs.create_task(project=str(project), request="Create ok.txt")
    runner.plan(task["task_id"])
    runner.plan(task["task_id"], note="say hello")
    assert ResumeSession.seen == ["", "sess-1"]
    assert runs.get(task["task_id"])["auto"]["sessions"]["planner"] == "sess-1"
    runs.update(task["task_id"], auto_patch={"drop_sessions": True})
    runner.plan(task["task_id"])
    assert ResumeSession.seen[-1] == ""
    assert "Dropped saved CLI sessions" in runs.get(task["task_id"])["events"][-3]["message"] or any(
        "Dropped saved CLI sessions" in event["message"] for event in runs.get(task["task_id"])["events"]
    )


class GateSession:
    def __init__(self, *args, **kwargs):
        self.session_id = ""
        self.project = Path(args[2])

    def run(self, prompt: str, follow: str | None = None) -> str:
        if prompt.startswith("You are preparing sealed verification rules"):
            return json.dumps(GATE)
        if "You are the planner" in prompt:
            return json.dumps(PLAN)
        (self.project / "ok.txt").write_text("hello\n", encoding="utf-8")
        return "Wrote ok.txt."


def test_auto_gate_seals_and_the_program_decides(tmp_path, monkeypatch):
    monkeypatch.setattr(runner_module, "open_session", lambda *args, **kwargs: GateSession(*args, **kwargs))
    monkeypatch.setattr(runner_module, "decide_gate_attachment", lambda *args, **kwargs: (True, 1.0, "test attach"))
    project = tmp_path / "proj"
    project.mkdir()
    runs = ProjectRuns(tmp_path / "operator.sqlite3")
    runner = TaskRunner(runs, tmp_path / "ws")
    task = runs.create_task(project=str(project), request="Create ok.txt that contains hello", mode="auto")
    runner.drive(task["task_id"])
    done = runs.get(task["task_id"])
    assert done["phase"] == "Gate DONE"
    assert done["authority_pin"]
    assert (project / "ok.txt").read_text(encoding="utf-8") == "hello\n"
    assert any("Automatic mode finished" in event["message"] for event in done["events"])
    assert any("Sealed gate attached" in event["message"] for event in done["events"])

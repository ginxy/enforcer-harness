"""What the runner may change without the operator seeing it first."""
import json
import time
from pathlib import Path

import pytest

from eh.project_runs import reported_blocker
from test_project_sessions import workspace

PLAN = dict(goal="Write a note", steps=["write"], files=["a.txt"], obligations=["exists"], check="", memory=[])


@pytest.fixture
def job(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import project_job
    return project_job


def insert(store, project, phase, return_phase, **extra):
    fields = dict(id="t", project=str(project), task="Write a note", lane="grok", phase=phase, plan="Reviewed plan",
                  spec=json.dumps(PLAN), started=time.time(), updated=time.time(), pulse=time.time(),
                  generation="g", return_phase=return_phase, **extra)
    with store.db() as db:
        db.execute(f"INSERT INTO project_runs({','.join(fields)}) VALUES ({','.join('?' * len(fields))})",
                   tuple(fields.values()))


def test_a_plan_the_runner_replaced_cannot_be_approved_with_the_old_revision(tmp_path, monkeypatch, job):
    store, project = workspace(tmp_path)
    insert(store, project, "Discussing", "Plan ready")
    seen = store.state("t")["job"]["revision"]
    wider = dict(PLAN, files=["a.txt", "secrets.txt"], requires_gate=True)
    monkeypatch.setattr(job.Turn, "orchestrate", lambda *args: json.dumps(wider))
    job.Turn(store, "t", "g").run()
    current = store.state("t")["job"]
    assert current["phase"] == "Plan ready" and current["spec"]["files"] == wider["files"]
    assert current["revision"] > seen
    assert "Sealed gate: required" in current["plan"]
    monkeypatch.setattr(store, "require_lane", lambda *args: None)
    with pytest.raises(ValueError, match="task changed"):
        store.command(dict(action="execute", id="t", revision=seen, worker="grok", check=""))


def test_a_later_plan_cannot_drop_the_gate_requirement(tmp_path, monkeypatch, job):
    store, project = workspace(tmp_path)
    insert(store, project, "Planning", "")
    monkeypatch.setattr(job.Turn, "orchestrate", lambda *args: json.dumps(dict(PLAN, requires_gate=True)))
    job.Turn(store, "t", "g").run()
    with store.db() as db:
        db.execute("UPDATE project_runs SET phase='Planning', generation='g2' WHERE id='t'")
    monkeypatch.setattr(job.Turn, "orchestrate", lambda *args: json.dumps(dict(PLAN, requires_gate=False)))
    job.Turn(store, "t", "g2").run()
    current = store.state("t")["job"]
    assert current["phase"] == "Plan ready" and current["gate_required"] == "required"
    monkeypatch.setattr(store, "require_lane", lambda *args: None)
    with pytest.raises(ValueError, match="requires a pinned gate"):
        store.command(dict(action="execute", id="t", revision=current["revision"], worker="grok", check=""))


def test_a_failed_message_returns_to_the_failed_check_and_keeps_the_reply(tmp_path, monkeypatch, job):
    store, project = workspace(tmp_path)
    insert(store, project, "Discussing", "Check failed", approval=json.dumps({"worker": "grok", "approved_at": 1}))

    def fails(*args):
        raise ValueError("provider down")

    monkeypatch.setattr(job.Turn, "orchestrate", fails)
    job.Turn(store, "t", "g").run()
    current = store.state("t")["job"]
    assert current["phase"] == "Check failed" and "provider down" in current["error"]

    with store.db() as db:
        db.execute("UPDATE project_runs SET phase='Planning', generation='g2', return_phase='Check failed' WHERE id='t'")
    prose = "I looked at three scenes. None has a spring link. {braces} are not a plan."
    monkeypatch.setattr(job.Turn, "orchestrate", lambda *args: prose)
    job.Turn(store, "t", "g2").run()
    current = store.state("t")["job"]
    assert current["phase"] == "Failed" and "saved in the conversation" in current["error"]
    assert any(m["text"] == prose for m in current["messages"])


def test_plan_json_is_read_out_of_surrounding_prose(job):
    wrapped = "Here is the plan.\n" + json.dumps(PLAN) + "\nNote: check the folder first."
    assert json.loads(job.structured(wrapped)) == PLAN
    assert json.loads(job.structured(json.dumps(PLAN) + "\n\nNote: done.")) == PLAN
    assert job.structured("no object here") == "no object here"


def test_blocker_marker_is_found_behind_a_decoration_line():
    assert reported_blocker("--- a/scene.json\nWORKER BLOCKED: no spring link exists\nDetails") == "no spring link exists"
    assert reported_blocker("All files are ready for verification.\n" * 3) == ""


def test_plan_fields_normalizes_in_project_paths_and_batches_errors(tmp_path, job):
    sub = tmp_path / "sub"
    sub.mkdir()
    abs_inside = str(sub / "a.py")
    spec = job.plan_fields(json.dumps(dict(PLAN, files=[abs_inside, "./sub/a.py"])), tmp_path)
    assert spec["files"] == ["sub/a.py"]

    bad_plan = dict(PLAN, files=["../outside.txt"], check="echo one\necho two")
    with pytest.raises(ValueError) as exc:
        job.plan_fields(json.dumps(bad_plan), tmp_path)
    msg = str(exc.value)
    assert "lies outside the project" in msg
    assert "one line" in msg


def test_reviewer_gets_a_correction_turn_after_structural_retries(tmp_path, monkeypatch, job):
    store, project = workspace(tmp_path)
    insert(store, project, "Planning", "", mode="goal")
    replies = [
        json.dumps(dict(PLAN, files=["../outside.txt"], check="echo ok")),
        json.dumps(dict(PLAN, files=["a.txt"], check="echo one\necho two")),
        json.dumps(dict(PLAN, files=["a.txt"], check="echo ok")),
        json.dumps(dict(PLAN, files=["a.txt"], steps=["write", "verify live"], check="echo ok")),
    ]
    monkeypatch.setattr(job.Turn, "orchestrate", lambda *args: replies.pop(0))
    monkeypatch.setattr(job.reviewer, "pick", lambda lane: "codex")
    monkeypatch.setattr(
        job.reviewer,
        "plan_gaps",
        lambda lane, req, plan: [] if "verify live" in plan else ["Missing live verification step"],
    )
    job.Turn(store, "t", "g").run()
    current = store.state("t")["job"]
    assert current["phase"] == "Plan ready", current["error"]
    assert "verify live" in current["plan"]

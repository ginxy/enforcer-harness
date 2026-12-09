"""Programs a builder may start: listed in the plan, approved by you or by plan and decision model together."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "vendor" / "lih" / "src")]

from eh import policy as policy_module  # noqa: E402
from eh.policy import Policy, named, program_key  # noqa: E402

VIEWER = "D:\\Apps\\Viewer.exe"


def job_module():
    spec = importlib.util.spec_from_file_location("project_job", ROOT / "scripts" / "project_job.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("command", [
    VIEWER + " -batchmode", '& "' + VIEWER + '" -x', "Start-Process -FilePath '" + VIEWER + "' -ArgumentList '-a'",
    'Start-Process -PassThru -NoNewWindow "' + VIEWER + '"',
    'start "" /b viewer.exe scene.json', "viewer"])
def test_a_program_is_known_by_its_file_name(command):
    assert program_key(command) == "viewer"


def test_a_name_must_stand_alone_in_the_plan():
    assert named("viewer", "Try " + VIEWER + " on the three scenes")
    assert not named("view", "Try the viewer") and not named("viewer", "the viewers-guide")


def test_a_listed_program_runs_alone_and_nothing_else_does(tmp_path):
    policy = Policy(tmp_path, "write", programs=[VIEWER])
    assert policy.shell('& "' + VIEWER + '" -scene a.json') == (True, "")
    ok, reason = policy.shell("viewer.exe a.json; del a.json")
    assert not ok and "chains or redirects" in reason
    ok, reason = policy.shell("notepad a.txt")
    assert not ok and "not on the look-only list" in reason and "approved programs: viewer" in reason
    # Before a plan is approved no program starts, listed or not.
    assert not Policy(tmp_path, "read", programs=[VIEWER]).shell("viewer.exe")[0]


def test_looking_at_running_processes_is_look_only(tmp_path):
    assert Policy(tmp_path, "read").shell("Get-Process Viewer -ErrorAction SilentlyContinue | Select-Object Name, Id") == (True, "")


def test_step_by_step_a_program_outside_the_plan_is_asked_not_run(tmp_path):
    log = tmp_path / "grants.jsonl"
    policy = Policy(tmp_path, "write", grant=dict(mode="", task="t", plan="Try viewer", log=str(log)))
    ok, reason = policy.shell("viewer.exe a.json")
    assert not ok and "operator is asked" in reason
    assert json.loads(log.read_text(encoding="utf-8"))["outcome"] == "asked"
    # A program the plan does not name is refused like any other command, and nobody is asked.
    ok, reason = policy.shell("notepad a.txt")
    assert not ok and "look-only" in reason and len(log.read_text(encoding="utf-8").splitlines()) == 1


def test_unattended_a_program_the_plan_does_not_name_is_refused_without_asking_the_model(tmp_path, monkeypatch):
    monkeypatch.setattr(policy_module, "fits", lambda *a: pytest.fail("the model was asked"))
    log = tmp_path / "grants.jsonl"
    policy = Policy(tmp_path, "write", grant=dict(mode="goal", task="Write a page", plan="1. Write page.html", log=str(log)))
    ok, reason = policy.shell("viewer.exe a.json")
    assert not ok and "neither the task nor the approved plan names viewer" in reason
    assert not policy.shell("viewer.exe a.json")[0]  # Decided once for the build.
    assert len(log.read_text(encoding="utf-8").splitlines()) == 1


@pytest.mark.parametrize("agrees", [True, False])
def test_unattended_plan_and_decision_model_must_agree(tmp_path, monkeypatch, agrees):
    asked = []
    monkeypatch.setattr(policy_module, "fits", lambda command, task, plan: (
        asked.append(command) or (agrees, 0.9 if agrees else 0.1, "the model said so")))
    log = tmp_path / "grants.jsonl"
    policy = Policy(tmp_path, "write", grant=dict(mode="auto", task="Make scenes", plan="8. Try " + VIEWER + " on the scenes", log=str(log)))
    policy.save(tmp_path / "policy.json")
    assert policy.shell('& "' + VIEWER + '" a.json')[0] is agrees
    assert policy.shell("viewer.exe b.json")[0] is agrees and len(asked) == 1
    note = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
    assert note["outcome"] == ("allowed" if agrees else "refused") and note["reason"] == "the model said so"
    # The before-tool hook process reads the same decision from the saved policy.
    assert Policy.load(tmp_path / "policy.json").shell("viewer.exe c.json")[0] is agrees


def test_a_model_that_cannot_run_allows_nothing(monkeypatch):
    from eh import model_pass
    monkeypatch.setattr(model_pass, "distribution", lambda *a: (_ for _ in ()).throw(ValueError("no weights")))
    allowed, share, reason = policy_module.fits("viewer.exe", "task", "Try viewer")
    assert not allowed and share == 0.0 and "could not be asked" in reason


def test_fits_averages_both_option_orders_and_ignores_check_and_programs_headers(monkeypatch):
    from eh import model_pass
    calls = []

    def fake_dist(situation, options):
        calls.append((situation, list(options)))
        return {"probabilities": {"allow": 0.8 if options[0] == "allow" else 0.4, "refuse": 0.2 if options[0] == "allow" else 0.6}}

    monkeypatch.setattr(model_pass, "distribution", fake_dist)
    plan = "Goal\n1. Edit a.txt\nPrograms the builder may start: python\nCheck: python -c \"print(1)\""
    allowed, share, _ = policy_module.fits("python script.py", "Edit a.txt", plan)
    assert allowed and abs(share - 0.6) < 1e-9
    assert [opts for _, opts in calls] == [["allow", "refuse"], ["refuse", "allow"]]
    assert "Plan steps naming the program:\nnone\n" in calls[0][0]


def test_a_plan_lists_its_programs_and_shows_them(tmp_path):
    job = job_module()
    plan = dict(goal="Make scenes", steps=["Write a.json", "Try viewer on it"], files=["a.json"], obligations=["a.json parses"],
                memory=[], check="python -c \"print(1)\"", programs=[VIEWER])
    spec = job.plan_fields(json.dumps(plan), tmp_path)
    assert spec["programs"] == [VIEWER]
    assert "Programs the builder may start: " + VIEWER in job.format_plan(spec)
    assert job.plan_fields(json.dumps({**plan, "programs": []}), tmp_path)["programs"] == []
    del plan["programs"]
    assert job.plan_fields(json.dumps(plan), tmp_path)["programs"] == []
    with pytest.raises(ValueError):
        job.plan_fields(json.dumps({**plan, "programs": "viewer"}), tmp_path)


def test_steps_reported_as_not_done_are_read_from_the_reply():
    job = job_module()
    reply = "Files written.\nSTEP NOT DONE: step 8, the viewer was refused\n- STEP NOT DONE: screenshots\nAll steps done otherwise."
    assert job.NOT_DONE.findall(reply) == ["step 8, the viewer was refused", "screenshots"]

"""Unattended runs: the fixed decision table, the goal loop and its guards against derailing."""
import json
import sys
import time
from pathlib import Path

import pytest

from eh import autopilot
from eh.project_runs import BUSY
from test_project_sessions import workspace

CHECKER = "import pathlib,sys\ntext=pathlib.Path('out.txt').read_text().strip()\nprint('out.txt holds', text)\nsys.exit(0 if text=='right' else 1)\n"


@pytest.fixture
def rig(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import project_job

    store, project = workspace(tmp_path)
    (project / "check_goal.py").write_text(CHECKER, encoding="utf-8")
    check = f'"{sys.executable}" check_goal.py'
    monkeypatch.setattr(store, "require_lane", lambda *a: None)
    monkeypatch.setattr(store, "launch", lambda *a: None)
    monkeypatch.setattr(project_job.model_pass, "distribution", lambda *a: (_ for _ in ()).throw(ValueError("no model")))
    script = dict(plans=[], builds=[], prompts=[], check=check)

    def orchestrate(turn, lane, prompt, writing=False, files=None, authorization=None):
        script["prompts"].append(("build" if writing else turn.kind, prompt))
        if writing:
            content = script["builds"].pop(0) if script["builds"] else "wrong"
            if isinstance(content, Exception):
                raise content
            if isinstance(content, tuple):
                (project / "out.txt").write_text(content[0], encoding="utf-8")
                return content[1]
            if content.startswith("WORKER BLOCKED"):
                return content
            (project / "out.txt").write_text(content, encoding="utf-8")
            return "Wrote out.txt."
        reply = script["plans"].pop(0) if script["plans"] else {}
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, str):
            return reply
        return json.dumps(dict(dict(goal="Write out.txt", steps=["Write the file"], files=["out.txt"],
                                    obligations=["out.txt holds right"], check=check, memory=[]), **reply))

    monkeypatch.setattr(project_job.Turn, "_orchestrate", orchestrate)
    clock = [time.time()]

    def drive(identifier, limit=80):
        """Stand in for the runner process and the server's controller thread."""
        for _ in range(limit):
            with store.db() as db:
                row = db.execute("SELECT phase,generation,revision,auto FROM project_runs WHERE id=?", (identifier,)).fetchone()
            if row["phase"] in BUSY:
                token = row["generation"]
                while token:
                    token = project_job.Turn(store, identifier, token).run()
                continue
            auto = json.loads(row["auto"] or "{}")
            if row["revision"] in ((auto.get("halted") or {}).get("revision"), auto.get("reached")):
                return store.state(identifier)["job"]
            clock[0] += 3600
            autopilot.tick(store, clock[0])
        pytest.fail("The unattended run never came to rest.")

    def start(mode, **extra):
        return store.command(dict(action="plan", lane="grok", task="Make out.txt hold right", mode=mode, **extra))["id"]

    return dict(store=store, project=project, script=script, drive=drive, start=start, job=project_job)


def test_goal_mode_repeats_with_the_evidence_until_the_check_passes(rig):
    rig["script"]["builds"] = ["wrong", "right"]
    rig["script"]["plans"] = [{}, {"check": "echo always-green"}]
    job = rig["drive"](rig["start"]("goal", max_rounds=5))
    assert job["phase"] == "Check passed", job["error"]
    assert job["auto"]["attempts"] == 2 and job["auto"]["verified"] and job["round"] == 2
    # The planner tried to swap the failing check for one that always passes. The first check stayed.
    assert job["check_cmd"] == rig["script"]["check"]
    assert any("Check command kept" in e["message"] for e in job["events"])
    second_plan = [p for kind, p in rig["script"]["prompts"] if kind == "plan"][1]
    assert "out.txt holds wrong" in second_plan and "the check failed" in second_plan
    assert job["approval"]["approved_by"] == "automatic mode"
    rounds = job["rounds"]
    assert [r["outcome"] for r in rounds] == ["Check failed", ""] and rounds[1]["cause"].startswith("Attempt 1")
    assert [t["kind"] for t in job["turns"]] == ["plan", "build", "plan", "build"]
    detail = rig["store"].turn_text(job["id"], job["turns"][1]["seq"])
    assert detail["answer"] == "Wrote out.txt." and "out.txt" in detail["prompt"]
    assert {m["round"] for m in job["messages"]} == {1, 2}
    assert job["messages"][-1]["channel"] == "auto" and "Goal reached" in job["messages"][-1]["text"]


def test_a_step_the_builder_left_out_keeps_a_passing_check_from_finishing_the_task(rig):
    rig["script"]["builds"] = [("right", "Wrote out.txt.\nSTEP NOT DONE: step 2, the viewer was refused"), "right"]
    job = rig["drive"](rig["start"]("goal", max_rounds=4))
    assert job["phase"] == "Check passed", job["error"]
    assert job["auto"]["attempts"] == 2
    assert any(e["message"].startswith("Not finished · the check passed, but 1 plan step(s) are not done")
               for e in job["events"])
    assert any(m["role"] == "Harness" and "the viewer was refused" in m["text"] for m in job["messages"])
    second_plan = [p for kind, p in rig["script"]["prompts"] if kind == "plan"][1]
    assert "the viewer was refused" in second_plan
    build = [p for kind, p in rig["script"]["prompts"] if kind == "build"][0]
    assert "STEP NOT DONE: " in build and "LESSON: " in build


def test_the_same_failure_four_times_stops_the_run_instead_of_looping(rig):
    with rig["store"].db() as db:
        db.execute("INSERT INTO project_sessions(id,lane,session) VALUES ('other','grok','keep')")
    identifier = rig["start"]("goal", max_rounds=20)
    job = rig["drive"](identifier)
    assert job["phase"] == "Check failed" and job["auto"]["attempts"] == 4
    assert "same failure came back 4 times" in job["auto"]["halted"]["why"]
    plans = [p for kind, p in rig["script"]["prompts"] if kind == "plan"]
    assert "same failure as in the previous attempt" in plans[2] and "new session" in plans[3]
    # Halted means halted: further ticks change nothing until the operator acts.
    before = job["revision"]
    autopilot.tick(rig["store"], time.time() + 99999)
    assert rig["store"].state(identifier)["job"]["revision"] == before


def test_goal_mode_stops_when_the_attempts_are_used(rig):
    rig["script"]["builds"] = ["one", "two words", "three more words"]
    # Different failures each time, so only the budget can stop it.
    (rig["project"] / "check_goal.py").write_text(
        "import pathlib,sys\nprint(pathlib.Path('out.txt').read_text().replace(' ','-'))\nsys.exit(1)\n", encoding="utf-8")
    job = rig["drive"](rig["start"]("goal", max_rounds=3))
    assert job["auto"]["attempts"] == 3 and "All 3 build attempts are used" in job["auto"]["halted"]["why"]


def test_automatic_mode_is_one_pass(rig):
    job = rig["drive"](rig["start"]("auto"))
    assert job["phase"] == "Check failed" and job["auto"]["attempts"] == 1
    assert "single pass ended" in job["auto"]["halted"]["why"]
    rig["script"]["builds"] = ["right"]
    job = rig["drive"](rig["start"]("auto"))
    assert job["phase"] == "Check passed" and job["auto"]["attempts"] == 1 and job["auto"]["verified"]


def test_a_failed_turn_is_retried_after_a_wait_and_a_question_is_answered_by_the_harness(rig):
    rig["script"]["plans"] = [ValueError("Provider offline."), json.dumps({"needs_input": "Which file name?"}), {}]
    rig["script"]["builds"] = ["right"]
    job = rig["drive"](rig["start"]("goal"))
    assert job["phase"] == "Check passed", job["error"]
    events = [e["message"] for e in job["events"]]
    assert any(m.startswith("Automatic retry in 20 s") for m in events)
    assert any("the harness told it to decide" in m for m in events)
    plans = [p for kind, p in rig["script"]["prompts"] if kind == "plan"]
    assert "Provider offline." in plans[1] and "Which file name?" in plans[2]
    # The retry is a round of its own. The answered question stays in its round.
    assert [r["outcome"] for r in job["rounds"]] == ["Failed", ""]


def test_a_question_that_comes_back_stops_the_run(rig):
    rig["script"]["plans"] = [json.dumps({"needs_input": "The check can never pass. Stop?"})] * 3
    job = rig["drive"](rig["start"]("goal"))
    assert job["phase"] == "Plan needs input" and job["auto"].get("attempts", 0) == 0
    assert "an assumption cannot settle" in job["auto"]["halted"]["why"]
    assert len([p for kind, p in rig["script"]["prompts"] if kind == "plan"]) == 2


def test_goal_mode_refuses_a_plan_without_a_check_and_a_blocked_builder_goes_back_to_the_planner(rig):
    rig["script"]["plans"] = [{"check": ""}, {}, {}]
    rig["script"]["builds"] = ["WORKER BLOCKED: the folder is read-only", "right"]
    job = rig["drive"](rig["start"]("goal"))
    assert job["phase"] == "Check passed", job["error"]
    kinds = [kind for kind, _ in rig["script"]["prompts"]]
    assert kinds == ["plan", "correction", "build", "plan", "build"]
    assert "Goal mode repeats the work until a check passes" in rig["script"]["prompts"][1][1]
    assert "the folder is read-only" in rig["script"]["prompts"][3][1]


def test_stop_pauses_the_mode_and_choosing_it_again_resumes(rig):
    store = rig["store"]
    identifier = rig["start"]("goal", max_rounds=2)
    rig["script"]["builds"] = ["one", "two words"]
    job = rig["drive"](identifier)
    assert "All 2 build attempts" in job["auto"]["halted"]["why"]
    store.command(dict(action="mode", id=identifier, mode="goal", max_rounds=3))
    rig["script"]["builds"] = ["right"]
    job = rig["drive"](identifier)
    assert job["phase"] == "Check passed" and job["auto"]["attempts"] == 1
    # A stop pauses the mode. Choosing the mode again continues from a new plan.
    with store.db() as db:
        db.execute("UPDATE project_runs SET phase='Stopped' WHERE id=?", (identifier,))
        db.execute("UPDATE project_runs SET revision=revision+1 WHERE id=?", (identifier,))
    assert "You stopped the run" in rig["drive"](identifier)["auto"]["halted"]["why"]
    store.command(dict(action="mode", id=identifier, mode="goal", max_rounds=3))
    rig["script"]["builds"] = ["right"]
    job = rig["drive"](identifier)
    assert job["phase"] == "Check passed" and job["rounds"][-1]["cause"] == "You chose to continue after a stop"
    store.command(dict(action="mode", id=identifier, mode=""))
    assert store.state(identifier)["job"]["mode"] == ""
    with pytest.raises(ValueError, match="Choose step by step"):
        store.command(dict(action="mode", id=identifier, mode="forever"))


def test_sealed_rules_are_prepared_and_attached_before_the_build():
    base = dict(mode="auto", auto={"worker": "grok", "max_rounds": 1}, phase="Plan ready", revision=3,
                spec={"files": ["a"], "requires_gate": True}, gate_required="required", authority="", check_cmd="c")
    assert autopilot.decide(dict(base, gate_draft=None), 0)["action"] == "prepare_gate"
    bound = autopilot.decide(dict(base, gate_draft={"authority": "X", "pin": "P"}), 0)
    assert (bound["action"], bound["authority"], bound["pin"]) == ("bind_gate", "X", "P")
    assert autopilot.decide(dict(base, authority="X", gate_draft=None), 0)["action"] == "execute"
    stuck = autopilot.decide(dict(base, gate_draft=None, auto={"gate_tries": 2}), 0)
    assert stuck["action"] == "autopilot" and "sealed rules" in stuck["patch"]["halted"]["why"]
    assert autopilot.decide(dict(base, mode=""), 0) is None
    assert autopilot.decide(dict(base, phase="Executing"), 0) is None


def test_the_projects_own_tests_are_found_and_offered_to_the_planner(rig, tmp_path):
    from eh.project_runs import project_tests

    assert project_tests(rig["project"]) == []
    other = tmp_path / "other"
    (other / "tests").mkdir(parents=True)
    (other / "package.json").write_text(json.dumps({"scripts": {"test": "echo \"Error: no test specified\" && exit 1"}}))
    assert project_tests(other) == []
    (other / "tests" / "test_a.py").write_text("def test_a(): pass\n")
    (other / "Makefile").write_text("build:\n\ttrue\n")
    assert project_tests(other) == ["python -m pytest -q"]
    (rig["project"] / "test_out.py").write_text("def test_out(): pass\n", encoding="utf-8")
    rig["script"]["builds"] = ["right"]
    job = rig["drive"](rig["start"]("auto"))
    plan = [p for kind, p in rig["script"]["prompts"] if kind == "plan"][0]
    assert "project's own test command: python -m pytest -q" in plan
    assert any(e["message"].startswith("Project tests found") for e in job["events"])


@pytest.mark.skipif(sys.platform != "win32", reason="The check runs through cmd.exe only on Windows.")
def test_a_check_that_cannot_start_goes_back_to_the_planner_before_any_build(rig):
    from eh.project_runs import check_problem

    powershell = "if ((Get-Content out.txt) -eq 'right') { exit 0 } else { exit 1 }"
    assert "PowerShell" in check_problem(powershell, rig["project"])
    assert "not a program on this PC" in check_problem("frobnicate-9431 --all", rig["project"])
    for fine in ("", rig["script"]["check"], "type out.txt | findstr right", "if exist out.txt (exit 0) else (exit 1)",
                 'powershell -NoProfile -Command "if (1 -eq 1) {exit 0}"', ".\\build\\app.exe --selftest"):
        assert check_problem(fine, rig["project"]) == "", fine
    # A request typed where the check command belongs is refused, and one stored earlier is not carried on.
    store = rig["store"]
    with pytest.raises(ValueError, match="type it as the request"):
        rig["start"]("goal", goal_check="please-9431 build three more scenes")
    done = rig["start"]("")
    with store.db() as db:
        db.execute("UPDATE project_runs SET phase='Check passed',mode='goal',auto=? WHERE id=?",
                   (json.dumps({"check": "please-9431 build three more scenes", "check_fixed": True}), done))
    with pytest.raises(ValueError, match="type it as the request"):
        store.command(dict(action="mode", id=done, mode="goal", goal_check="please-9431 build more"))
    store.command(dict(action="mode", id=done, mode="goal"))
    assert store.state(done)["job"]["auto"]["check_fixed"] is False
    assert "please" not in store.state(done)["job"]["auto"]["check"]
    with store.db() as db:
        db.execute("DELETE FROM project_runs WHERE id=?", (done,))
    rig["script"]["plans"] = [{"check": powershell}, {}]
    rig["script"]["builds"] = ["right"]
    job = rig["drive"](rig["start"]("auto"))
    assert job["phase"] == "Check passed", job["error"]
    kinds = [kind for kind, _ in rig["script"]["prompts"]]
    assert kinds == ["plan", "correction", "build"] and "cmd.exe" in rig["script"]["prompts"][1][1]


def test_a_plan_that_drops_a_requested_step_goes_back_before_the_build(rig, monkeypatch):
    """The planner is not the only voice on whether the plan covers the request."""
    seen = []

    def plan_gaps(lane, request, plan):
        seen.append((lane, request, plan))
        return [] if "Test it live" in plan else ["The request asks to test it live. The plan assumes that cannot be done."]

    monkeypatch.setattr(rig["job"].reviewer, "pick", lambda lane: "codex")
    monkeypatch.setattr(rig["job"].reviewer, "plan_gaps", plan_gaps)
    monkeypatch.setattr(rig["job"].reviewer, "report_gaps", lambda *a: [])
    rig["script"]["plans"] = [{"steps": ["Assume a live test is not possible", "Write the file"]},
                              {"steps": ["Write the file", "Test it live"]}]
    rig["script"]["builds"] = ["right"]
    job = rig["drive"](rig["start"]("goal", max_rounds=3))
    assert job["phase"] == "Check passed", job["error"]
    assert "Test it live" in job["plan"] and job["auto"]["attempts"] == 1
    kinds = [kind for kind, _ in rig["script"]["prompts"]]
    assert kinds == ["plan", "correction", "build"]
    assert "independent reviewer" in rig["script"]["prompts"][1][1] and "test it live" in rig["script"]["prompts"][1][1]
    assert seen[0][0] == "codex" and "Make out.txt hold right" in seen[0][1]
    assert any(m["role"] == "Harness" and "leaves out" in m["text"] for m in job["messages"])


def test_a_step_the_reviewer_finds_undone_keeps_a_passing_check_from_finishing_the_task(rig, monkeypatch):
    answers = [["Step 2: the program was never started."], []]
    monkeypatch.setattr(rig["job"].reviewer, "pick", lambda lane: "codex")
    monkeypatch.setattr(rig["job"].reviewer, "plan_gaps", lambda *a: [])
    monkeypatch.setattr(rig["job"].reviewer, "report_gaps", lambda *a: answers.pop(0))
    rig["script"]["builds"] = ["right", "right"]
    job = rig["drive"](rig["start"]("goal", max_rounds=4))
    assert job["phase"] == "Check passed", job["error"]
    assert job["auto"]["attempts"] == 2
    second_plan = [p for kind, p in rig["script"]["prompts"] if kind == "plan"][1]
    assert "the program was never started" in second_plan


def test_a_reviewer_that_cannot_answer_stops_nothing_and_says_so(rig, monkeypatch):
    def broken(*a):
        raise ValueError("Codex exited with code 1.")

    monkeypatch.setattr(rig["job"].reviewer, "pick", lambda lane: "codex")
    monkeypatch.setattr(rig["job"].reviewer, "plan_gaps", broken)
    monkeypatch.setattr(rig["job"].reviewer, "report_gaps", broken)
    rig["script"]["builds"] = ["right"]
    job = rig["drive"](rig["start"]("goal", max_rounds=2))
    assert job["phase"] == "Check passed", job["error"]
    assert any("could not be asked" in e["message"] for e in job["events"])


def test_the_reviewer_reply_is_a_list_or_an_error():
    from eh import reviewer
    assert reviewer.listed('Here it is:\n```json\n{"missing": ["a", " b  c "]}\n```') == ["a", "b c"]
    assert reviewer.listed('{"missing": []}') == []
    with pytest.raises(ValueError):
        reviewer.listed("Everything is covered.")


def test_operator_manual_revise_resets_goal_budget_and_unlocks_planner_check(rig):
    store = rig["store"]
    identifier = rig["start"]("goal", max_rounds=2)
    rig["script"]["builds"] = ["one", "two words"]
    (rig["project"] / "check_goal.py").write_text(
        "import pathlib,sys\nprint(pathlib.Path('out.txt').read_text().replace(' ','-'))\nsys.exit(1)\n", encoding="utf-8")
    job = rig["drive"](identifier)
    assert "All 2 build attempts" in job["auto"]["halted"]["why"]
    assert job["auto"]["check"] == rig["script"]["check"] and not job["auto"]["check_fixed"]
    # Operator sends a manual revision: budget resets, halt clears, and planner-set check unlocks.
    new_check = f'"{sys.executable}" -c "import pathlib,sys; sys.exit(0 if pathlib.Path(\'out.txt\').read_text()==\'updated\' else 1)"'
    store.command(dict(action="revise", id=identifier, revision=job["revision"], note="Change out.txt to updated"))
    rig["script"]["plans"] = [{"check": new_check}]
    rig["script"]["builds"] = ["updated"]
    job = rig["drive"](identifier)
    assert job["phase"] == "Check passed", job["error"]
    assert job["check_cmd"] == new_check and job["auto"]["attempts"] == 1


def test_repeated_invalid_plan_halts_in_two_retries_with_fresh_sessions():
    base = dict(mode="goal", phase="Failed", revision=5,
                error="The planner did not deliver a usable plan after three tries. Last problem: missing step",
                auto={"worker": "grok", "max_rounds": 8, "attempts": 0})
    wait_step = autopilot.decide(base, 100)
    assert wait_step["action"] == "autopilot" and wait_step["patch"]["pending_retry"] == 5
    retry_step = autopilot.decide(dict(base, auto={**base["auto"], "pending_retry": 5, "wait_until": 100}), 200)
    assert retry_step["action"] == "revise" and retry_step.get("fresh_sessions") is True
    halted = autopilot.decide(dict(base, auto={**base["auto"], "retries": 2}), 200)
    assert halted["action"] == "autopilot" and "2 times in a row" in halted["patch"]["halted"]["why"]


def test_skipped_steps_stay_in_error_when_check_also_fails(rig):
    rig["script"]["builds"] = [("wrong", "Wrote out.txt.\nSTEP NOT DONE: step 2, live check skipped"), "right"]
    job = rig["drive"](rig["start"]("goal", max_rounds=3))
    assert job["phase"] == "Check passed", job["error"]
    second_plan = [p for kind, p in rig["script"]["prompts"] if kind == "plan"][1]
    assert "out.txt holds wrong" in second_plan and "live check skipped" in second_plan

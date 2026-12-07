"""Step-control tests; only the final experiment test executes the real acceptance gate."""

import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from lih import enforcer
from lih.project import (
    ROOT,
    ContractError,
    copy_candidate,
    load_project,
    read_json,
    seal,
    write_json,
)


@pytest.fixture
def controller(tmp_path, project):
    authority = tmp_path / "authority"
    pin = seal(project, authority)
    candidate, state = tmp_path / "candidate", tmp_path / "state"
    copy_candidate(ROOT / "examples/chat", candidate, project.bindings["candidate_files"])
    config = enforcer.init(authority, pin, candidate, state, "run-1")
    log = tmp_path / "agent.jsonl"
    log.write_text(enforcer.canonical(enforcer.completion(config)) + "\n")
    return config, state, log


@pytest.fixture
def observed_gate(controller, monkeypatch):
    config, state, _ = controller
    calls = []

    def observe(*args, **kwargs):
        calls.append((args, kwargs))
        directory = state / "evidence" / f"unit-{len(calls)}"
        result = {
            "allow": True,
            "run": str(directory),
            "context": {
                "candidate_digest": config["candidate_sha256"],
                "authority_digest": config["authority_sha256"],
            },
        }
        write_json(directory / "decision.json", result)
        return result

    monkeypatch.setattr(enforcer, "collect_and_gate", observe)
    return calls


def inspect(state, query):
    with closing(sqlite3.connect(state / "controller.sqlite3")) as db:
        return db.execute(query).fetchall()


def test_steps_are_deterministic_and_illegal_jumps_are_refused():
    def replay():
        phase, effects = "BUILDING", []
        for event in ("implementation.finished", "verification.passed", "receipt.recorded"):
            phase, effect = enforcer.transition(phase, event)
            effects.append(effect)
        return phase, effects

    assert replay() == replay() == ("DONE", ["verify", "receipt", None])
    with pytest.raises(ContractError, match="Illegal step"):
        enforcer.transition("BUILDING", "verification.passed")


def test_partial_line_duplicates_and_restarts(controller, observed_gate):
    config, state, log = controller
    line = log.read_text()
    log.write_text(line[:-1])
    partial = enforcer.tick(state, log)
    assert partial["phase"] == "BUILDING" and partial["partial_line"]
    assert not observed_gate and not partial["jobs"]
    with log.open("a") as handle:
        handle.write("\n" + line)
    first = enforcer.tick(state, log)
    assert first["phase"] == "RECEIPT_PENDING"
    assert first["jobs"][0]["id"] == enforcer.job_id(config, "verify")
    assert not (state / "receipt.json").exists()
    second = enforcer.tick(state, log)
    assert second["phase"] == "DONE"
    assert enforcer.tick(state, log) == second
    assert len(observed_gate) == 1
    assert [job["kind"] for job in second["jobs"]] == ["verify", "receipt"]
    assert inspect(state, "SELECT COUNT(*) FROM events") == [(3,)]
    assert read_json(state / "receipt.json")["candidate_sha256"] == config["candidate_sha256"]


@pytest.mark.parametrize(
    "change",
    [
        {"type": "verification.passed"},
        {"command": "arbitrary job"},
        {"run_id": "another-run"},
        {"candidate_sha256": "0" * 64},
        {"authority_sha256": "0" * 64},
        {"claims": {"finished": True, "tested": True, "all_green": False}},
    ],
)
def test_invalid_or_unbound_events_cannot_schedule_jobs(controller, observed_gate, change):
    config, state, log = controller
    log.write_text(enforcer.canonical(enforcer.completion(config) | change) + "\n")
    with pytest.raises(ContractError):
        enforcer.tick(state, log)
    assert not observed_gate
    assert inspect(state, "SELECT phase, consumed FROM controller") == [("BUILDING", 0)]
    assert inspect(state, "SELECT COUNT(*) FROM jobs") == [(0,)]


@pytest.mark.parametrize("line", ['{"broken":\n', '{"version":1,"version":1}\n'])
def test_malformed_batch_does_not_partially_advance(controller, observed_gate, line):
    _, state, log = controller
    with log.open("a") as handle:
        handle.write(line)
    with pytest.raises(ContractError):
        enforcer.tick(state, log)
    assert not observed_gate
    assert inspect(state, "SELECT phase, consumed FROM controller") == [("BUILDING", 0)]


@pytest.mark.parametrize("rewrite", [True, False])
def test_consumed_log_is_append_only(controller, observed_gate, rewrite):
    _, state, log = controller
    enforcer.tick(state, log)
    log.write_text(log.read_text().replace("completion-1", "completion-2") if rewrite else "")
    with pytest.raises(ContractError, match="prefix"):
        enforcer.tick(state, log)
    assert len(observed_gate) == 1
    assert not (state / "receipt.json").exists()


def test_second_completion_with_new_id_is_not_a_second_job(controller, observed_gate):
    config, state, log = controller
    enforcer.tick(state, log)
    with log.open("a") as handle:
        handle.write(
            enforcer.canonical(enforcer.completion(config) | {"event_id": "completion-2"}) + "\n"
        )
    with pytest.raises(ContractError, match="Illegal step"):
        enforcer.tick(state, log)
    assert len(observed_gate) == 1
    assert inspect(state, "SELECT COUNT(*) FROM jobs WHERE kind = 'verify'") == [(1,)]


def test_reviewed_event_schema_is_used_without_granting_runner_privileges(controller, tmp_path):
    config, old_state, _ = controller
    proposal = tmp_path / "proposal"
    shutil.copytree(config["authority"], proposal)
    schema_file = proposal / enforcer.EVENT_SCHEMA
    schema = read_json(schema_file)
    schema["properties"]["type"] = {"enum": ["implementation.finished", "verification.passed"]}
    schema["properties"]["event_id"] = {"enum": ["completion-1", "runner-1"]}
    write_json(schema_file, schema)
    authority = tmp_path / "reviewed"
    pin = seal(load_project(proposal / "project.json"), authority)
    state, log = old_state.parent / "reviewed-state", tmp_path / "reviewed.jsonl"
    config = enforcer.init(authority, pin, Path(config["candidate"]), state, "reviewed-run")
    event = enforcer.completion(config)
    log.write_text(enforcer.canonical(event | {"event_id": "unlisted-id"}) + "\n")
    with pytest.raises(ContractError, match="unlisted-id"):
        enforcer.tick(state, log)
    log.write_text(
        enforcer.canonical(event)
        + "\n"
        + enforcer.canonical(event | {"event_id": "runner-1", "type": "verification.passed"})
        + "\n"
    )
    with pytest.raises(ContractError, match="agent channel"):
        enforcer.tick(state, log)
    assert inspect(state, "SELECT phase, consumed FROM controller") == [("BUILDING", 0)]


def test_candidate_change_invalidates_pending_receipt(controller, observed_gate):
    config, state, log = controller
    enforcer.tick(state, log)
    path = Path(config["candidate"]) / "python/server.py"
    path.write_text(path.read_text() + "\n# new revision\n")
    with pytest.raises(ContractError, match="revision changed"):
        enforcer.tick(state, log)
    assert not (state / "receipt.json").exists()


def test_changed_gate_artifact_is_an_error_not_acceptance(controller, observed_gate):
    _, state, log = controller
    enforcer.tick(state, log)
    write_json(state / "evidence/unit-1/decision.json", {"allow": True})
    result = enforcer.tick(state, log)
    assert result["phase"] == "ERROR"
    assert "evidence changed" in result["jobs"][-1]["result"]["error"]
    assert not (state / "receipt.json").exists()


def test_failed_gate_never_schedules_receipt(controller, monkeypatch):
    config, state, log = controller

    def blocked(*args, **kwargs):
        result = {
            "allow": False,
            "run": str(state / "evidence/blocked"),
            "context": {
                "candidate_digest": config["candidate_sha256"],
                "authority_digest": config["authority_sha256"],
            },
        }
        write_json(state / "evidence/blocked/decision.json", result)
        return result

    monkeypatch.setattr(enforcer, "collect_and_gate", blocked)
    result = enforcer.tick(state, log)
    assert result["phase"] == "BLOCKED"
    assert [job["kind"] for job in result["jobs"]] == ["verify"]
    assert enforcer.tick(state, log) == result
    assert not (state / "receipt.json").exists()


def test_collection_error_is_persistent_and_terminal(controller, monkeypatch):
    _, state, log = controller

    def unavailable(*args, **kwargs):
        raise ContractError("collector unavailable")

    monkeypatch.setattr(enforcer, "collect_and_gate", unavailable)
    result = enforcer.tick(state, log)
    assert result["phase"] == "ERROR"
    assert "collector unavailable" in result["jobs"][0]["result"]["error"]
    assert enforcer.tick(state, log) == result
    assert not (state / "receipt.json").exists()


def test_receipt_recovery_does_not_repeat_the_local_effect(controller, observed_gate, monkeypatch):
    _, state, log = controller
    enforcer.tick(state, log)
    apply = enforcer.apply_event

    def crash(db, config, key, event, payload):
        if event == "receipt.recorded":
            raise KeyboardInterrupt("simulated crash after effect, before commit")
        return apply(db, config, key, event, payload)

    monkeypatch.setattr(enforcer, "apply_event", crash)
    with pytest.raises(KeyboardInterrupt):
        enforcer.tick(state, log)
    receipt = state / "receipt.json"
    content, modified = receipt.read_bytes(), receipt.stat().st_mtime_ns
    assert inspect(state, "SELECT phase FROM controller") == [("RECEIPT_PENDING",)]
    monkeypatch.setattr(enforcer, "apply_event", apply)
    result = enforcer.tick(state, log)
    assert result["phase"] == "DONE"
    assert receipt.read_bytes() == content and receipt.stat().st_mtime_ns == modified
    assert result["jobs"][-1]["attempts"] == 2
    assert inspect(state, "SELECT COUNT(*) FROM events") == [(3,)]


def test_interrupted_verification_has_bounded_retries(controller, observed_gate, monkeypatch):
    _, state, log = controller
    apply = enforcer.apply_event
    seen: list[str] = []

    def crash(db, config, key, event, payload):
        if event == "verification.passed":
            seen.append(db.execute("SELECT id FROM jobs WHERE kind = 'verify'").fetchone()["id"])
            raise KeyboardInterrupt("simulated worker loss")
        return apply(db, config, key, event, payload)

    monkeypatch.setattr(enforcer, "apply_event", crash)
    for _ in range(enforcer.MAX_ATTEMPTS):
        with pytest.raises(KeyboardInterrupt):
            enforcer.tick(state, log)
    result = enforcer.tick(state, log)
    assert result["phase"] == "ERROR"
    assert len(observed_gate) == enforcer.MAX_ATTEMPTS
    assert len(result["jobs"]) == 1
    assert len(set(seen)) == 1
    assert result["jobs"][0]["id"] == seen[0]
    assert result["jobs"][0]["attempts"] == enforcer.MAX_ATTEMPTS
    assert "budget exhausted" in result["jobs"][0]["result"]["error"]


def test_concurrent_tick_is_refused(controller, observed_gate):
    _, state, log = controller
    with enforcer.locked(state), pytest.raises(ContractError, match="Another enforcer"):
        enforcer.tick(state, log)
    assert not observed_gate


@pytest.mark.skipif(
    not any((ROOT / ".tools" / name).is_file() for name in ("opa", "opa.exe")),
    reason="needs .tools/opa",
)
def test_real_enforcer_experiment(tmp_path):
    output = tmp_path / "experiment"
    result = enforcer.demo(output)
    assert result["intact"]["final"]["phase"] == "DONE"
    assert result["false-green"]["final"]["phase"] == "BLOCKED"
    assert result["intact"]["verified"]["phase"] == "RECEIPT_PENDING"
    assert read_json(output / "experiment.json") == result

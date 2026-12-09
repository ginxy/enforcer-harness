import json
from pathlib import Path

import pytest

from eh.teeth import judge, load_teeth
from eh.ticker import ContractError, open_run, tick


def _line(event: dict) -> str:
    return json.dumps(event, sort_keys=True) + "\n"


def _append(log: Path, event: dict) -> None:
    with log.open("a", encoding="utf-8") as handle:
        handle.write(_line(event))


def test_one_tick_commits_one_job_and_replay_commits_none(tmp_path: Path):
    state, log = tmp_path / "state", tmp_path / "events.jsonl"
    evidence = tmp_path / "note.txt"
    evidence.write_text("seen", encoding="utf-8")
    open_run(state, "run-1")
    log.write_text(
        _line({"id": "c1", "type": "claim", "claim": "fertig", "path": str(evidence)})
        + _line({"id": "a1", "type": "advance"}),
        encoding="utf-8",
    )
    first = tick(state, log)
    assert first["committed"] == 1
    assert first["life_phase"] == "READING"
    assert [job["kind"] for job in first["jobs"]] == ["READING"]
    second = tick(state, log)
    assert second["committed"] == 1
    assert [job["kind"] for job in second["jobs"]] == ["READING", "READ"]
    replay = tick(state, log)
    assert replay["committed"] == 0
    assert replay["jobs"] == second["jobs"]
    assert replay["life_phase"] == "READ"


def test_red_main_never_reaches_merged_or_closed(tmp_path: Path):
    state, log = tmp_path / "state", tmp_path / "events.jsonl"
    evidence = tmp_path / "note.txt"
    evidence.write_text("seen", encoding="utf-8")
    open_run(state, "run-red")
    log.write_text("", encoding="utf-8")
    events = [
        {"id": "red", "type": "main", "status": "red"},
        {"id": "c1", "type": "claim", "claim": "done", "path": str(evidence)},
        {"id": "a1", "type": "advance"},
        {"id": "a2", "type": "advance"},
        {"id": "a3", "type": "advance"},
        {"id": "a4", "type": "advance"},
    ]
    seen = []
    for event in events:
        _append(log, event)
        seen.append(tick(state, log))
    assert all(item["life_phase"] not in ("MERGED", "CLOSED") for item in seen)
    assert seen[-1]["life_phase"] == "STAMPED"
    assert seen[-1]["uncoupled"] is True
    assert seen[-1]["main"] == "red"


def test_fertig_or_done_without_a_file_does_not_enter_reading(tmp_path: Path):
    state, log = tmp_path / "state", tmp_path / "events.jsonl"
    open_run(state, "run-claim")
    log.write_text(
        _line({"id": "c1", "type": "claim", "claim": "fertig"})
        + _line({"id": "c2", "type": "claim", "claim": "done", "path": str(tmp_path / "missing.txt")}),
        encoding="utf-8",
    )
    result = tick(state, log)
    assert result["life_phase"] == "ENDED"
    assert result["committed"] == 0
    assert result["jobs"] == []
    replay = tick(state, log)
    assert replay["life_phase"] == "ENDED"
    assert replay["committed"] == 0


def test_step_phase_sits_beside_life_and_agent_cannot_pass(tmp_path: Path):
    state, log = tmp_path / "state", tmp_path / "events.jsonl"
    open_run(state, "run-step")
    log.write_text(
        _line({"id": "s1", "type": "step", "event": "implementation.finished"}),
        encoding="utf-8",
    )
    result = tick(state, log)
    assert result["step_phase"] == "VERIFY_PENDING"
    assert result["life_phase"] == "ENDED"
    assert [job["kind"] for job in result["jobs"]] == ["verify"]
    with log.open("a", encoding="utf-8") as handle:
        handle.write(_line({"id": "s2", "type": "step", "event": "verification.passed"}))
    with pytest.raises(ContractError, match="only request verification"):
        tick(state, log)


def test_empty_program_is_a_gap_and_not_a_pass(tmp_path: Path):
    rows = load_teeth()
    assert all("program" in row for row in rows)
    gaps = [judge(row) for row in rows if row["program"].strip() == ""]
    assert gaps
    assert all(item["gap"] is True and item["passed"] is False for item in gaps)
    evidence = tmp_path / "proof.txt"
    evidence.write_text("ok", encoding="utf-8")
    present = judge({"id": "claim-has-file", "program": "eh.teeth.file_named", "path": str(evidence)})
    assert present["gap"] is False and present["passed"] is True
    missing = judge({"id": "claim-has-file", "program": "eh.teeth.file_named", "path": str(tmp_path / "nope")})
    assert missing["passed"] is False and missing["status"] == "fail"


def test_every_shipped_program_holds_and_every_other_row_is_a_gap():
    judged = {row["id"]: judge(row) for row in load_teeth()}
    assert {name for name, item in judged.items() if item["gap"]} == {"os-guard", "one-orchestrator", "secrets-stay-out"}
    assert all(item["status"] == "pass" for item in judged.values() if not item["gap"]), judged

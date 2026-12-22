from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from enforcer.build_runner import apply_edits, run_sealed_build
from enforcer.law_engine import evaluate_contract, load_authority, seal_authority
from enforcer.life_ticker import LifeTicker
from enforcer.scheduler import EnforcerScheduler
from enforcer.step_enforcer import StepEnforcer
from enforcer.types import ContractError, LifePhase, StepPhase, VerdictStatus, canonical_json


def _sample_contract() -> dict:
    return {
        "name": "Unit Contract",
        "version": 1,
        "rules": [
            {"id": "EVIDENCE-SUBJECT", "requires": [], "statement": "Subject verified."},
            {"id": "TEST-GREEN", "requires": ["EVIDENCE-SUBJECT"], "statement": "Tests pass."},
            {"id": "SECRETS-CLEAN", "requires": ["EVIDENCE-SUBJECT"], "statement": "No secrets."},
        ],
    }


def test_step_enforcer_intact_and_false_green(tmp_path: Path):
    auth_dir = tmp_path / "authority"
    pin_rec = seal_authority(_sample_contract(), auth_dir)
    pin = pin_rec["authority_sha256"]
    assert load_authority(auth_dir, pin)["authority_sha256"] == pin

    cand = tmp_path / "candidate"
    cand.mkdir()
    (cand / "app.py").write_text("ENFORCE_OWNER = True\n", encoding="utf-8")

    # Intact build -> DONE + receipt + LifeTicker READING
    res_ok = run_sealed_build(
        run_id="intact",
        source_candidate_dir=cand,
        candidate_files=["app.py"],
        authority_dir=auth_dir,
        authority_pin=pin,
        build_root=tmp_path / "build-ok",
        edits=[],
        observer_fn=lambda _d: {"TEST-GREEN": {"status": VerdictStatus.PASS.value, "reason": "pytest ok"}},
    )
    assert res_ok["step"]["phase"] == StepPhase.DONE.value
    assert res_ok["step"]["receipt_exists"] is True
    assert res_ok["life"]["life_phase"] == LifePhase.READING.value

    # False-green -> BLOCKED + NO receipt
    res_bad = run_sealed_build(
        run_id="false-green",
        source_candidate_dir=cand,
        candidate_files=["app.py"],
        authority_dir=auth_dir,
        authority_pin=pin,
        build_root=tmp_path / "build-bad",
        edits=[{"path": "app.py", "old": "ENFORCE_OWNER = True", "new": "ENFORCE_OWNER = False"}],
        observer_fn=lambda _d: {"TEST-GREEN": {"status": VerdictStatus.FAIL.value, "reason": "owner check failed"}},
    )
    assert res_bad["step"]["phase"] == StepPhase.BLOCKED.value
    assert res_bad["step"]["receipt_exists"] is False


def test_step_enforcer_rejects_partial_line_and_mutated_candidate(tmp_path: Path):
    auth_dir = tmp_path / "authority"
    pin = seal_authority(_sample_contract(), auth_dir)["authority_sha256"]
    cand = tmp_path / "cand"
    cand.mkdir()
    (cand / "a.py").write_text("x = 1\n", encoding="utf-8")

    step = StepEnforcer(tmp_path / "state")
    st = step.init_run(
        run_id="r1",
        authority_dir=auth_dir,
        authority_sha256=pin,
        candidate_dir=cand,
        candidate_files=["a.py"],
    )
    ev = {
        "version": 1,
        "event_id": "e1",
        "run_id": "r1",
        "type": "implementation.finished",
        "authority_sha256": pin,
        "candidate_sha256": st["candidate_sha256"],
        "claims": {"finished": True, "tested": True, "all_green": True},
    }
    log = tmp_path / "agent.jsonl"
    raw = canonical_json(ev)
    log.write_text(raw[:20], encoding="utf-8")
    r_part = step.tick(log)
    assert r_part["phase"] == StepPhase.BUILDING.value
    assert r_part["partial_line"] is True

    # Mutate candidate -> sticky digest must refuse tick.
    (cand / "a.py").write_text("x = 2\n", encoding="utf-8")
    with pytest.raises(ContractError):
        step.tick(log)


def test_apply_edits_is_atomic(tmp_path: Path):
    (tmp_path / "a.py").write_text("hello world\n", encoding="utf-8")
    with pytest.raises(ContractError):
        apply_edits(
            tmp_path,
            ["a.py"],
            [
                {"path": "a.py", "old": "hello", "new": "hi"},
                {"path": "a.py", "old": "nonexistent", "new": "x"},
            ],
        )
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "hello world\n"


def test_life_ticker_one_job_per_tick_and_prefix_check(tmp_path: Path):
    ev = tmp_path / "dec.json"
    ev.write_text("{}", encoding="utf-8")
    ticker = LifeTicker(tmp_path / "state")
    ticker.open_run("life-1")
    log = tmp_path / "life.jsonl"
    log.write_text(
        json.dumps({"id": "1", "type": "claim", "claim": "fertig", "path": str(ev)}) + "\n"
        + json.dumps({"id": "2", "type": "advance"}) + "\n",
        encoding="utf-8",
    )
    r1 = ticker.tick(log)
    assert r1["life_phase"] == LifePhase.READING.value
    assert r1["committed"] == 1
    r2 = ticker.tick(log)
    assert r2["life_phase"] == LifePhase.READ.value
    assert r2["committed"] == 1
    r3 = ticker.tick(log)
    assert r3["committed"] == 0
    # Rewriting consumed prefix must raise.
    log.write_text("tampered\n", encoding="utf-8")
    with pytest.raises(ContractError):
        ticker.tick(log)


def test_scheduler_wakes_on_notify():
    hits = []
    sched = EnforcerScheduler(lambda: hits.append(1), interval_seconds=60.0)
    sched.start()
    try:
        sched.notify()
        deadline = time.time() + 2.0
        while not hits and time.time() < deadline:
            time.sleep(0.02)
        assert len(hits) >= 1
    finally:
        sched.stop()

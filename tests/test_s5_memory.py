from pathlib import Path

import pytest

from eh.memory import DECAY, InjectError, accept_handoff, inject, lean_ctx_binary, recall


def test_six_line_inject_fails_and_leaves_the_lines_intact():
    lines = ["one", "two", "three", "four", "five", "six"]
    snapshot = list(lines)
    with pytest.raises(InjectError, match="6 lines"):
        inject(lines)
    assert lines == snapshot
    assert inject(snapshot[:5]) == snapshot[:5]
    assert inject(snapshot[:5]) is not snapshot[:5]


def test_incomplete_handoff_does_not_change_phase():
    phase = "BUILDING"
    held = accept_handoff(
        {"phase": "READING", "obligations": ["verify"], "next_job": "verify", "digest": "abc"},
        phase,
    )
    assert held["started"] is False
    assert held["phase"] == phase
    assert "evidence_path" in held["missing"]
    started = accept_handoff(
        {
            "phase": "READING",
            "obligations": ["verify"],
            "evidence_path": "note.txt",
            "next_job": "verify",
            "digest": "abc",
        },
        phase,
    )
    assert started["started"] is True
    assert started["phase"] == "READING"


def test_decay_classes():
    assert DECAY["instruction"] == "never"
    assert DECAY["decision"] == "slow"
    assert DECAY["lesson"] == "slow"
    assert DECAY["state"] == "hours"


def test_recall_reads_through_lean_ctx():
    binary = lean_ctx_binary()
    if binary is None:
        pytest.skip("lean-ctx is not installed")
    source = Path(__file__).resolve().parents[1] / "src" / "eh" / "memory.py"
    text = recall(source)
    assert "def recall" in text
    assert "lean-ctx" in binary

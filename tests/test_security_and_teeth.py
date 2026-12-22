from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from enforcer.audit import AuditLedger
from enforcer.lane_health import LaneHealthTracker
from enforcer.lease import OrchestratorLease
from enforcer.os_guard import check_command, unwrap_command
from enforcer.secrets_guard import assert_no_secrets, redact_text, scan_text
from enforcer.teeth import evaluate_teeth
from enforcer.types import ContractError, SecurityViolation


def test_secrets_guard_blocks_and_redacts():
    raw = "export OPENAI_API_KEY=sk-proj-1234567890abcdefghijklmnop"
    findings = scan_text(raw)
    assert findings
    with pytest.raises(SecurityViolation):
        assert_no_secrets({"payload": raw})
    redacted = redact_text(raw)
    assert "sk-proj-" not in redacted
    assert "[REDACTED:" in redacted
    # SHA-256 hex digest must NOT trigger false positive.
    assert_no_secrets({"authority_sha256": "a" * 64})


def test_audit_ledger_detects_tampering(tmp_path: Path):
    db = tmp_path / "audit.sqlite3"
    ledger = AuditLedger(db)
    ledger.append("op", "test", {"k": "v1"})
    ledger.append("op", "test", {"k": "v2", "secret": "ghp_1234567890abcdefghijklmno"})
    assert ledger.verify()["entries"] == 2
    tail = ledger.tail(5)
    assert "ghp_" not in str(tail)
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE audit_chain SET payload_json = '{\"k\":\"evil\"}' WHERE seq = 1")
    with pytest.raises(ContractError):
        ledger.verify()


def test_os_guard_blocks_dangerous_git_and_archives():
    assert not check_command("git push origin main").allowed
    assert not check_command("git -C repo reset --hard HEAD~1").allowed
    assert not check_command('powershell -NoProfile -Command "git rebase main"').allowed
    assert not check_command("tar -czf out.tar.gz src/").allowed
    assert check_command("git status").allowed
    assert unwrap_command('powershell -Command "git status"') == "git status"


def test_one_orchestrator_lease(tmp_path: Path):
    lease = OrchestratorLease(tmp_path / "lease.sqlite3")
    lease.acquire("effort-a", "neon")
    with pytest.raises(SecurityViolation):
        lease.acquire("effort-a", "grok")
    lease.acquire("effort-a", "grok", sealed_allowed_orchestrators=("grok",), sealed_law_sha256="b" * 64)
    assert len(lease.active("effort-a")) == 2
    lease.release("effort-a", "grok")
    lease.release("effort-a", "neon")
    assert lease.active("effort-a") == []


def test_lane_health_circuit_breaker():
    t = LaneHealthTracker()
    assert t.is_open("neon", now=100.0)
    wait = t.record_failure("neon", "rate limit 429", is_quota=True, now=100.0)
    assert wait == 60.0
    assert not t.is_open("neon", now=120.0)
    assert t.is_open("neon", now=170.0)
    t.record_success("neon", latency_s=1.2)
    assert t.snapshot(now=170.0)["neon"]["consecutive_failures"] == 0


def test_all_twelve_teeth_pass_zero_gaps():
    results = evaluate_teeth()
    assert len(results) == 12
    gaps = [r for r in results if r["status"] != "pass"]
    assert gaps == [], f"Unexpected teeth gaps/failures: {gaps}"

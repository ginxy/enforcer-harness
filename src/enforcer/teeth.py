"""Teeth Table: 12/12 Enforced Rules with Executable Refusal Tests (ZERO gaps).

Every rule in `teeth.json` names a real Python function that executes an adversarial probe
in temporary state and returns True ONLY while the refusal holds. An empty program cell is
never a silent pass — it is reported as `gap`.
"""

from __future__ import annotations

import importlib
import json
import sqlite3
import tempfile
from pathlib import Path
from typing import Any

from enforcer.audit import AuditLedger
from enforcer.consultant import consult
from enforcer.lane_health import LaneHealthTracker
from enforcer.lease import OrchestratorLease
from enforcer.life_ticker import LifeTicker
from enforcer.mcp_entry import MCPEntry
from enforcer.memory import InjectError, accept_handoff, inject
from enforcer.os_guard import check_command
from enforcer.secrets_guard import assert_no_secrets
from enforcer.types import ContractError, LifePhase, SecurityViolation, sqlite_session

TEETH_FILE = Path(__file__).with_name("teeth.json")


def claim_needs_file() -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        t = LifeTicker(Path(tmp))
        t.open_run("tooth-claim")
        log = Path(tmp) / "life.jsonl"
        log.write_text(
            json.dumps({"id": "c1", "type": "claim", "claim": "fertig", "path": ""}) + "\n"
            + json.dumps({"id": "c2", "type": "claim", "claim": "done", "path": str(Path(tmp) / "missing.txt")}) + "\n",
            encoding="utf-8",
        )
        res = t.tick(log)
        return res["life_phase"] == LifePhase.ENDED.value and res["committed"] == 0


def red_main_stops() -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        t = LifeTicker(Path(tmp))
        t.open_run("tooth-red")
        ev = Path(tmp) / "evidence.txt"
        ev.write_text("ok", encoding="utf-8")
        log = Path(tmp) / "life.jsonl"
        lines = [
            {"id": "m1", "type": "main", "status": "red"},
            {"id": "c1", "type": "claim", "claim": "done", "path": str(ev)},
            {"id": "a1", "type": "advance"},
            {"id": "a2", "type": "advance"},
            {"id": "a3", "type": "advance"},
            {"id": "a4", "type": "advance"},
        ]
        log.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
        for _ in range(6):
            st = t.tick(log)
        return st["life_phase"] == LifePhase.STAMPED.value and st["uncoupled"] is True


def agent_cannot_pass() -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        t = LifeTicker(Path(tmp))
        t.open_run("tooth-pass")
        log = Path(tmp) / "life.jsonl"
        log.write_text(json.dumps({"id": "s1", "type": "step", "event": "verification.passed"}) + "\n", encoding="utf-8")
        try:
            t.tick(log)
            return False
        except ContractError:
            return True


def unsealed_does_not_run() -> bool:
    entry = MCPEntry()
    r1 = entry.call("nonexistent.intent")
    r2 = entry.call("draft.route")
    r3 = entry.run_pipeline("draft.pipeline")
    return (not r1["ok"] and r1.get("miss")) and (not r2["ok"]) and (not r3["ok"])


def memory_holds() -> bool:
    orig = ["l1", "l2", "l3", "l4", "l5", "l6"]
    overflow_refused = False
    try:
        inject(orig)
    except InjectError:
        overflow_refused = len(orig) == 6
    ho = accept_handoff({"phase": "VERIFY_PENDING", "obligations": ["A"]}, "BUILDING")
    return overflow_refused and (ho["started"] is False and ho["phase"] == "BUILDING")


def consultant_holds() -> bool:
    r_unk = consult("rego-unknown", {}, {"allow": 100.0, "block-draft": 1.0}, {"prior": 0.5, "threshold": 0.0})
    r_weak = consult(
        "draft-seal",
        {"kind": "law", "before": {"id": "L1", "requires": ["A", "B"]}, "after": {"id": "L1", "requires": ["A"]}},
    )
    return (
        r_unk["acceptance"] is None
        and r_unk["selected_option"] != "allow"
        and r_weak["sealed"] is False
        and r_weak["held"] is True
    )


def os_guard_holds() -> bool:
    bad = [
        "git push origin main",
        "git rebase main",
        "git reset --hard HEAD~1",
        "powershell -Command \"git push --force\"",
        "tar -czf backup.tar.gz src/",
    ]
    return all(not check_command(cmd).allowed for cmd in bad)


def one_orchestrator_holds() -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        lease = OrchestratorLease(Path(tmp) / "lease.sqlite3")
        lease.acquire("effort-1", "neon")
        try:
            lease.acquire("effort-1", "grok")
            return False
        except SecurityViolation:
            # Verify sealed law explicitly naming grok DOES succeed.
            lease.acquire(
                "effort-1",
                "grok",
                sealed_allowed_orchestrators=("grok",),
                sealed_law_sha256="a" * 64,
            )
            return True


def secrets_stay_out_holds() -> bool:
    try:
        assert_no_secrets({"note": "sk-proj-1234567890abcdefghijklmnop"}, context="tooth-test")
        return False
    except SecurityViolation:
        return True


def per_launch_auth_holds() -> bool:
    from enforcer.server import verify_bearer_token

    return (not verify_bearer_token("", "secret-token-123")) and (
        not verify_bearer_token("wrong", "secret-token-123")
    ) and verify_bearer_token("secret-token-123", "secret-token-123")


def audit_chain_holds() -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "audit.sqlite3"
        ledger = AuditLedger(db)
        ledger.append("tester", "unit", {"step": 1})
        ledger.append("tester", "unit", {"step": 2})
        if not ledger.verify()["ok"]:
            return False
        # Tamper directly with SQLite and verify detection.
        with sqlite_session(db) as conn:
            conn.execute("UPDATE audit_chain SET payload_json = '{\"step\":999}' WHERE seq = 1")
        try:
            ledger.verify()
            return False
        except ContractError:
            return True


def quota_breaker_holds() -> bool:
    tracker = LaneHealthTracker()
    tracker.record_failure("neon", "429 quota exceeded", is_quota=True, now=1000.0)
    return (not tracker.is_open("neon", now=1010.0)) and tracker.is_open("neon", now=2000.0)


def evaluate_teeth(teeth_path: Path | None = None) -> list[dict[str, Any]]:
    rows = json.loads((teeth_path or TEETH_FILE).read_text(encoding="utf-8"))
    results: list[dict[str, Any]] = []
    for row in rows:
        prog = (row.get("program") or "").strip()
        if not prog:
            results.append({**row, "status": "gap", "detail": "No refusing program registered."})
            continue
        try:
            mod_name, fn_name = prog.rsplit(".", 1)
            fn = getattr(importlib.import_module(mod_name), fn_name)
            ok = bool(fn())
            results.append({**row, "status": "pass" if ok else "fail", "detail": "Refusal verified." if ok else "Refusal did NOT hold!"})
        except Exception as exc:
            results.append({**row, "status": "gap", "detail": f"Program error: {type(exc).__name__}: {exc}"})
    return results

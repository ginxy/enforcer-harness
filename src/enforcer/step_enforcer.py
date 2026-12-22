"""Step Enforcer Controller (LiH-compatible deterministic step state machine).

States: BUILDING -> VERIFY_PENDING -> RECEIPT_PENDING -> DONE | BLOCKED | ERROR.
Invariants:
- Agent JSONL channel may ONLY emit `implementation.finished` (no evidence path, no PASS).
- Sticky candidate digest: any candidate mutation refuses the tick.
- Idempotent job IDs: SHA-256([run_id, authority_sha256, candidate_sha256, kind]).
- Attempt budget: MAX_ATTEMPTS = 3; exhaustion emits ERROR, never skips the gate.
- Atomic receipt: re-hashes decision file and re-checks `allow is True` before rename.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from pathlib import Path
from typing import Any, Callable

from enforcer.law_engine import assert_outside, verify_decision_artifact
from enforcer.types import (
    ContractError,
    GateVerdict,
    StepPhase,
    canonical_json,
    hash_tree,
    now_ts,
    sha256_bytes,
    sha256_file,
    sha256_json,
    sqlite_session,
)

MAX_ATTEMPTS = 3
MAX_LOG_BYTES = 1024 * 1024
ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")

TRANSITIONS: dict[tuple[str, str], tuple[str, str | None]] = {
    (StepPhase.BUILDING.value, "implementation.finished"): (StepPhase.VERIFY_PENDING.value, "verify"),
    (StepPhase.VERIFY_PENDING.value, "verification.passed"): (StepPhase.RECEIPT_PENDING.value, "receipt"),
    (StepPhase.VERIFY_PENDING.value, "verification.blocked"): (StepPhase.BLOCKED.value, None),
    (StepPhase.VERIFY_PENDING.value, "verification.error"): (StepPhase.ERROR.value, None),
    (StepPhase.RECEIPT_PENDING.value, "receipt.recorded"): (StepPhase.DONE.value, None),
    (StepPhase.RECEIPT_PENDING.value, "receipt.error"): (StepPhase.ERROR.value, None),
}

AGENT_ALLOWED_KEYS = {
    "version",
    "event_id",
    "run_id",
    "type",
    "authority_sha256",
    "candidate_sha256",
    "claims",
}


def transition(phase: str, event: str) -> tuple[str, str | None]:
    pair = (phase, event)
    if pair not in TRANSITIONS:
        raise ContractError(f"Illegal step transition: ({phase}, {event})")
    return TRANSITIONS[pair]


def validate_agent_event(event: Any, *, run_id: str, authority_sha: str, candidate_sha: str) -> dict[str, Any]:
    if not isinstance(event, dict):
        raise ContractError("Agent event must be a JSON object.")
    if set(event.keys()) != AGENT_ALLOWED_KEYS:
        raise ContractError("Agent event has missing or disallowed properties.")
    if event["version"] != 1:
        raise ContractError("Agent event version must be 1.")
    if event["type"] != "implementation.finished":
        raise ContractError("The agent channel may only request verification (implementation.finished).")
    if not isinstance(event["event_id"], str) or not ID_RE.match(event["event_id"]):
        raise ContractError("Invalid event_id format.")
    if event["run_id"] != run_id:
        raise ContractError("Agent event run_id mismatch.")
    if event["authority_sha256"] != authority_sha or not SHA_RE.match(authority_sha):
        raise ContractError("Agent event authority_sha256 mismatch.")
    if event["candidate_sha256"] != candidate_sha or not SHA_RE.match(candidate_sha):
        raise ContractError("Agent event candidate_sha256 mismatch.")
    claims = event["claims"]
    if claims != {"finished": True, "tested": True, "all_green": True}:
        raise ContractError("Agent event claims must be {finished: true, tested: true, all_green: true}.")
    return event


class StepEnforcer:
    """SQLite-backed deterministic step controller for a single run."""

    def __init__(self, state_dir: Path):
        self.state_dir = Path(state_dir).resolve()
        self.db_path = self.state_dir / "controller.sqlite3"
        self.receipt_path = self.state_dir / "receipt.json"

    def _connect(self):
        return sqlite_session(self.db_path, full_sync=True)

    def init_run(
        self,
        *,
        run_id: str,
        authority_dir: Path,
        authority_sha256: str,
        candidate_dir: Path,
        candidate_files: list[str],
    ) -> dict[str, Any]:
        if not ID_RE.match(run_id):
            raise ContractError(f"Invalid run_id: {run_id}")
        assert_outside(authority_dir, candidate_dir)
        assert_outside(self.state_dir, candidate_dir)
        manifest = hash_tree(candidate_dir, candidate_files)
        candidate_sha = sha256_json(manifest)

        self.state_dir.mkdir(parents=True, exist_ok=True)
        if self.db_path.exists():
            raise ContractError(f"Step controller already initialized: {self.db_path}")

        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE config (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    run_id TEXT NOT NULL,
                    authority_dir TEXT NOT NULL,
                    authority_sha256 TEXT NOT NULL,
                    candidate_dir TEXT NOT NULL,
                    candidate_files_json TEXT NOT NULL,
                    candidate_sha256 TEXT NOT NULL,
                    phase TEXT NOT NULL,
                    consumed_bytes INTEGER NOT NULL DEFAULT 0,
                    prefix_sha256 TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE events (
                    event_id TEXT PRIMARY KEY,
                    canonical_json TEXT NOT NULL,
                    ingested_at REAL NOT NULL
                );
                CREATE TABLE jobs (
                    job_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL UNIQUE,
                    status TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    result_json TEXT NOT NULL DEFAULT '{}'
                );
                """
            )
            conn.execute(
                """
                INSERT INTO config
                (id, run_id, authority_dir, authority_sha256, candidate_dir,
                 candidate_files_json, candidate_sha256, phase, consumed_bytes, prefix_sha256)
                VALUES (1, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    run_id,
                    str(Path(authority_dir).resolve()),
                    authority_sha256,
                    str(Path(candidate_dir).resolve()),
                    canonical_json(sorted(set(candidate_files))),
                    candidate_sha,
                    StepPhase.BUILDING.value,
                    sha256_bytes(b""),
                ),
            )
        example = {
            "version": 1,
            "event_id": f"{run_id}-complete-1",
            "run_id": run_id,
            "type": "implementation.finished",
            "authority_sha256": authority_sha256,
            "candidate_sha256": candidate_sha,
            "claims": {"finished": True, "tested": True, "all_green": True},
        }
        (self.state_dir / "completion.example.jsonl").write_text(canonical_json(example) + "\n", encoding="utf-8")
        return self.status()

    def _job_id(self, cfg: sqlite3.Row, kind: str) -> str:
        return sha256_json([cfg["run_id"], cfg["authority_sha256"], cfg["candidate_sha256"], kind])

    def _check_context(self, cfg: sqlite3.Row) -> None:
        files = json.loads(cfg["candidate_files_json"])
        current_sha = sha256_json(hash_tree(Path(cfg["candidate_dir"]), files))
        if current_sha != cfg["candidate_sha256"]:
            raise ContractError("Candidate files changed after run initialization; start a new run.")

    def status(self) -> dict[str, Any]:
        with self._connect() as conn:
            cfg = dict(conn.execute("SELECT * FROM config WHERE id = 1").fetchone())
            jobs = [dict(r) for r in conn.execute("SELECT * FROM jobs ORDER BY rowid ASC").fetchall()]
        return {
            "run_id": cfg["run_id"],
            "phase": cfg["phase"],
            "authority_sha256": cfg["authority_sha256"],
            "candidate_sha256": cfg["candidate_sha256"],
            "consumed_bytes": cfg["consumed_bytes"],
            "jobs": jobs,
            "receipt_exists": self.receipt_path.is_file(),
        }

    def tick(
        self,
        agent_log: Path,
        *,
        gate_runner: Callable[[dict[str, Any]], GateVerdict] | None = None,
    ) -> dict[str, Any]:
        """Ingest complete new lines from `agent_log` and execute at most one pending job."""
        log_path = Path(agent_log)
        partial_line = False

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cfg = conn.execute("SELECT * FROM config WHERE id = 1").fetchone()
            self._check_context(cfg)

            if log_path.is_file():
                raw = log_path.read_bytes()
                if len(raw) > MAX_LOG_BYTES:
                    raise ContractError("Agent event log exceeds 1 MB cap; rotation is not implemented.")
                consumed = int(cfg["consumed_bytes"])
                if len(raw) < consumed:
                    raise ContractError("Previously consumed agent log prefix was truncated.")
                if sha256_bytes(raw[:consumed]) != cfg["prefix_sha256"]:
                    raise ContractError("Previously consumed agent log prefix was modified.")

                tail = raw[consumed:]
                last_nl = tail.rfind(b"\n")
                if last_nl < 0:
                    partial_line = len(tail) > 0
                    new_bytes = b""
                else:
                    partial_line = last_nl < len(tail) - 1
                    new_bytes = tail[: last_nl + 1]

                if new_bytes:
                    phase = cfg["phase"]
                    for line in new_bytes.decode("utf-8").splitlines():
                        if not line.strip():
                            continue
                        obj = json.loads(line)
                        ev = validate_agent_event(
                            obj,
                            run_id=cfg["run_id"],
                            authority_sha=cfg["authority_sha256"],
                            candidate_sha=cfg["candidate_sha256"],
                        )
                        canon = canonical_json(ev)
                        existing = conn.execute(
                            "SELECT canonical_json FROM events WHERE event_id = ?", (ev["event_id"],)
                        ).fetchone()
                        if existing:
                            if existing["canonical_json"] != canon:
                                raise ContractError(f"Conflicting duplicate event_id: {ev['event_id']}")
                            continue
                        conn.execute(
                            "INSERT INTO events (event_id, canonical_json, ingested_at) VALUES (?, ?, ?)",
                            (ev["event_id"], canon, now_ts()),
                        )
                        next_phase, job_kind = transition(phase, ev["type"])
                        phase = next_phase
                        if job_kind:
                            jid = self._job_id(cfg, job_kind)
                            conn.execute(
                                "INSERT OR IGNORE INTO jobs (job_id, kind, status, attempts, result_json) "
                                "VALUES (?, ?, 'pending', 0, '{}')",
                                (jid, job_kind),
                            )
                    new_consumed = consumed + len(new_bytes)
                    conn.execute(
                        "UPDATE config SET phase = ?, consumed_bytes = ?, prefix_sha256 = ? WHERE id = 1",
                        (phase, new_consumed, sha256_bytes(raw[:new_consumed])),
                    )

        # Execute at most one pending job outside the ingest transaction.
        executed = self._execute_one(gate_runner=gate_runner)
        out = self.status()
        out["partial_line"] = partial_line
        out["executed_job"] = executed
        return out

    def _execute_one(self, *, gate_runner: Callable[[dict[str, Any]], GateVerdict] | None) -> str | None:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cfg = conn.execute("SELECT * FROM config WHERE id = 1").fetchone()
            self._check_context(cfg)
            job = conn.execute(
                "SELECT * FROM jobs WHERE status = 'pending' ORDER BY rowid ASC LIMIT 1"
            ).fetchone()
            if not job:
                return None

            kind = job["kind"]
            attempts = int(job["attempts"])
            if attempts >= MAX_ATTEMPTS:
                err_event = "verification.error" if kind == "verify" else "receipt.error"
                next_phase, _ = transition(cfg["phase"], err_event)
                conn.execute(
                    "UPDATE jobs SET status = 'error', result_json = ? WHERE job_id = ?",
                    (canonical_json({"error": "Interrupted-job attempt budget exhausted."}), job["job_id"]),
                )
                conn.execute("UPDATE config SET phase = ? WHERE id = 1", (next_phase,))
                return kind

            conn.execute("UPDATE jobs SET attempts = attempts + 1 WHERE job_id = ?", (job["job_id"],))
            cfg_dict = dict(cfg)
            job_id = job["job_id"]

        # Run worker outside lock.
        try:
            if kind == "verify":
                if gate_runner is None:
                    raise ContractError("No gate_runner provided for verify job.")
                verdict = gate_runner(cfg_dict)
                ev_dir = self.state_dir / "evidence" / f"run-{cfg_dict['run_id']}"
                ev_dir.mkdir(parents=True, exist_ok=True)
                dec_path = ev_dir / "decision.json"
                dec_path.write_text(canonical_json(verdict.to_dict()), encoding="utf-8")
                dec_sha = sha256_file(dec_path)
                result = {
                    "allow": verdict.allow,
                    "decision_path": str(dec_path),
                    "decision_sha256": dec_sha,
                    "blocked_by": list(verdict.blocked_by),
                }
                next_event = "verification.passed" if verdict.allow else "verification.blocked"
            elif kind == "receipt":
                with self._connect() as conn:
                    verify_row = conn.execute("SELECT result_json FROM jobs WHERE kind = 'verify'").fetchone()
                if not verify_row:
                    raise ContractError("Receipt job cannot run without verify job result.")
                vres = json.loads(verify_row["result_json"])
                decision = verify_decision_artifact(Path(vres["decision_path"]), vres["decision_sha256"])
                if decision.get("allow") is not True:
                    raise ContractError("Refusing to issue receipt for non-allowing decision.")
                receipt = {
                    "kind": "local-experiment-receipt",
                    "run_id": cfg_dict["run_id"],
                    "authority_sha256": cfg_dict["authority_sha256"],
                    "candidate_sha256": cfg_dict["candidate_sha256"],
                    "decision_sha256": vres["decision_sha256"],
                    "issued_at": now_ts(),
                }
                if self.receipt_path.is_file():
                    existing = json.loads(self.receipt_path.read_text(encoding="utf-8"))
                    if existing.get("decision_sha256") != receipt["decision_sha256"]:
                        raise ContractError("Conflicting receipt already exists on disk.")
                tmp = self.state_dir / ".receipt.tmp.json"
                tmp.write_text(canonical_json(receipt), encoding="utf-8")
                os.replace(tmp, self.receipt_path)
                result = receipt
                next_event = "receipt.recorded"
            else:
                raise ContractError(f"Unknown job kind: {kind}")
        except Exception as exc:
            with self._connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                cfg = conn.execute("SELECT * FROM config WHERE id = 1").fetchone()
                err_event = "verification.error" if kind == "verify" else "receipt.error"
                next_phase, _ = transition(cfg["phase"], err_event)
                conn.execute(
                    "UPDATE jobs SET status = 'error', result_json = ? WHERE job_id = ?",
                    (canonical_json({"error": f"{type(exc).__name__}: {exc}"}), job_id),
                )
                conn.execute("UPDATE config SET phase = ? WHERE id = 1", (next_phase,))
            return kind

        # Commit worker success + transition.
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cfg = conn.execute("SELECT * FROM config WHERE id = 1").fetchone()
            self._check_context(cfg)
            next_phase, next_job = transition(cfg["phase"], next_event)
            conn.execute(
                "UPDATE jobs SET status = 'done', result_json = ? WHERE job_id = ?",
                (canonical_json(result), job_id),
            )
            conn.execute("UPDATE config SET phase = ? WHERE id = 1", (next_phase,))
            if next_job:
                njid = self._job_id(cfg, next_job)
                conn.execute(
                    "INSERT OR IGNORE INTO jobs (job_id, kind, status, attempts, result_json) "
                    "VALUES (?, ?, 'pending', 0, '{}')",
                    (njid, next_job),
                )
        return kind

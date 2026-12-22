"""Job-Life Controller (second independent SQLite controller).

Phases: ENDED -> READING -> READ -> STAMPED -> MERGED -> CLOSED.
Invariants:
- A claim ('done', 'fertig', 'works') enters READING ONLY when `path` names an existing file.
- A red main line stops the train before MERGED or CLOSED and marks `uncoupled = 1`.
- Step channel on this controller also refuses anything except `implementation.finished`.
- Consumes append-only JSONL prefix with SHA-256 prefix verification; commits at most 1 job per tick.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from enforcer.types import ContractError, LifePhase, StepPhase, sha256_bytes, sha256_text, sqlite_session

LIFE_NEXT: dict[str, str] = {
    LifePhase.ENDED.value: LifePhase.READING.value,
    LifePhase.READING.value: LifePhase.READ.value,
    LifePhase.READ.value: LifePhase.STAMPED.value,
    LifePhase.STAMPED.value: LifePhase.MERGED.value,
    LifePhase.MERGED.value: LifePhase.CLOSED.value,
}

CLAIM_WORDS = {"done", "fertig", "works"}


class LifeTicker:
    """SQLite-backed job-life controller with red-main protection and prefix integrity."""

    def __init__(self, state_dir: Path):
        self.state_dir = Path(state_dir).resolve()
        self.db_path = self.state_dir / "eh.sqlite3"

    def _connect(self):
        return sqlite_session(self.db_path, full_sync=True)

    def open_run(self, run_id: str) -> dict[str, Any]:
        """Initialize `eh.sqlite3`, binding to colocated `controller.sqlite3` if present."""
        ctrl_db = self.state_dir / "controller.sqlite3"
        auth_sha, cand_sha = "", ""
        if ctrl_db.is_file():
            with sqlite_session(ctrl_db) as c:
                row = c.execute("SELECT run_id, authority_sha256, candidate_sha256 FROM config WHERE id = 1").fetchone()
                if row["run_id"] != run_id:
                    raise ContractError("Colocated StepEnforcer run_id mismatch.")
                auth_sha, cand_sha = row["authority_sha256"], row["candidate_sha256"]
        else:
            self.state_dir.mkdir(parents=True, exist_ok=True)

        if self.db_path.exists():
            raise ContractError(f"LifeTicker already initialized: {self.db_path}")

        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE subject (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    run_id TEXT NOT NULL,
                    authority_sha256 TEXT NOT NULL,
                    candidate_sha256 TEXT NOT NULL
                );
                CREATE TABLE controller (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    run_id TEXT NOT NULL,
                    life_phase TEXT NOT NULL,
                    step_phase TEXT NOT NULL,
                    main_status TEXT NOT NULL,
                    uncoupled INTEGER NOT NULL DEFAULT 0,
                    consumed_bytes INTEGER NOT NULL DEFAULT 0,
                    prefix_sha256 TEXT NOT NULL DEFAULT '',
                    file_sha256 TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE events (
                    event_id TEXT PRIMARY KEY
                );
                CREATE TABLE jobs (
                    job_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL
                );
                """
            )
            conn.execute(
                "INSERT INTO subject (id, run_id, authority_sha256, candidate_sha256) VALUES (1, ?, ?, ?)",
                (run_id, auth_sha, cand_sha),
            )
            conn.execute(
                """
                INSERT INTO controller
                (id, run_id, life_phase, step_phase, main_status, uncoupled,
                 consumed_bytes, prefix_sha256, file_sha256)
                VALUES (1, ?, ?, ?, 'green', 0, 0, ?, ?)
                """,
                (
                    run_id,
                    LifePhase.ENDED.value,
                    StepPhase.BUILDING.value,
                    sha256_bytes(b""),
                    sha256_bytes(b""),
                ),
            )
        return self.status()

    def status(self) -> dict[str, Any]:
        with self._connect() as conn:
            row = dict(conn.execute("SELECT * FROM controller WHERE id = 1").fetchone())
            jobs = [dict(r) for r in conn.execute("SELECT * FROM jobs ORDER BY rowid ASC").fetchall()]
        row["uncoupled"] = bool(row["uncoupled"])
        row["jobs"] = jobs
        return row

    def tick(self, log_path: Path, *, life_next: dict[str, str] | None = None) -> dict[str, Any]:
        """Consume complete JSONL lines until at most one job is committed or EOF is reached."""
        transitions = life_next if life_next is not None else LIFE_NEXT
        raw = Path(log_path).read_bytes() if Path(log_path).is_file() else b""
        whole_sha = sha256_bytes(raw)

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            ctrl = dict(conn.execute("SELECT * FROM controller WHERE id = 1").fetchone())
            consumed = int(ctrl["consumed_bytes"])

            if len(raw) < consumed or sha256_bytes(raw[:consumed]) != ctrl["prefix_sha256"]:
                raise ContractError("Previously consumed log prefix was changed or truncated.")

            if whole_sha == ctrl["file_sha256"] and consumed == len(raw):
                out = self.status()
                out["committed"] = 0
                return out

            tail = raw[consumed:]
            committed = 0
            offset = consumed
            life_phase = ctrl["life_phase"]
            step_phase = ctrl["step_phase"]
            main_status = ctrl["main_status"]
            uncoupled = int(ctrl["uncoupled"])

            while tail:
                nl = tail.find(b"\n")
                if nl < 0:
                    break
                line_bytes = tail[: nl + 1]
                tail = tail[nl + 1 :]
                offset += len(line_bytes)

                text = line_bytes.decode("utf-8").strip()
                if not text:
                    continue
                ev = json.loads(text)
                ev_id = str(ev.get("id") or sha256_text(text))
                if conn.execute("SELECT 1 FROM events WHERE event_id = ?", (ev_id,)).fetchone():
                    continue
                conn.execute("INSERT INTO events (event_id) VALUES (?)", (ev_id,))

                ev_type = ev.get("type")
                job_kind: str | None = None

                if ev_type == "main":
                    if str(ev.get("status", "")).lower() == "red":
                        main_status = "red"
                        uncoupled = 1
                elif ev_type == "claim":
                    word = str(ev.get("claim", "")).strip().lower()
                    path_val = ev.get("path")
                    if (
                        life_phase == LifePhase.ENDED.value
                        and word in CLAIM_WORDS
                        and isinstance(path_val, str)
                        and path_val.strip()
                        and Path(path_val).is_file()
                    ):
                        life_phase = LifePhase.READING.value
                        job_kind = LifePhase.READING.value
                elif ev_type == "advance":
                    nxt = transitions.get(life_phase)
                    if nxt == LifePhase.READING.value:
                        path_val = ev.get("path")
                        if not (isinstance(path_val, str) and path_val.strip() and Path(path_val).is_file()):
                            nxt = None
                    if nxt in (LifePhase.MERGED.value, LifePhase.CLOSED.value) and main_status == "red":
                        uncoupled = 1
                        nxt = None
                    if nxt:
                        life_phase = nxt
                        job_kind = nxt
                elif ev_type == "step":
                    step_ev = ev.get("event")
                    if step_ev != "implementation.finished":
                        raise ContractError("The agent channel may only request verification.")
                    if step_phase != StepPhase.BUILDING.value:
                        raise ContractError(f"Illegal step transition from {step_phase}.")
                    step_phase = StepPhase.VERIFY_PENDING.value
                    job_kind = "verify"

                if job_kind:
                    jid = sha256_text(f"{ctrl['run_id']}\n{job_kind}")
                    cur = conn.execute(
                        "INSERT OR IGNORE INTO jobs (job_id, kind) VALUES (?, ?)", (jid, job_kind)
                    )
                    if cur.rowcount == 1:
                        committed = 1
                        break

            conn.execute(
                """
                UPDATE controller
                SET life_phase = ?, step_phase = ?, main_status = ?, uncoupled = ?,
                    consumed_bytes = ?, prefix_sha256 = ?, file_sha256 = ?
                WHERE id = 1
                """,
                (
                    life_phase,
                    step_phase,
                    main_status,
                    uncoupled,
                    offset,
                    sha256_bytes(raw[:offset]),
                    whole_sha,
                ),
            )

        out = self.status()
        out["committed"] = committed
        return out

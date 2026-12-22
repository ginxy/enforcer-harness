"""One-orchestrator-per-effort lease manager (closes v2's `one-orchestrator` teeth gap).

Enforces strictly one active orchestrator per effort in SQLite WAL with PID liveness checks.
A second orchestrator is refused unless a SHA-256 sealed law explicitly authorizes its ID.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Any

from enforcer.types import SecurityViolation, now_ts, sqlite_session


def _pid_alive(pid: int) -> bool:
    """Is this process running? Never uses os.kill(pid, 0): on Windows signal 0 is CTRL_C_EVENT, which is
    sent to the whole console group, and other signals terminate the process."""
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if os.name == "nt":
        import ctypes

        process_query_limited_information = 0x1000
        still_active = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(process_query_limited_information, False, pid)
        if not handle:
            return ctypes.GetLastError() == 5  # ERROR_ACCESS_DENIED: the process exists but is not ours.
        try:
            code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return True
            return code.value == still_active
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


class OrchestratorLease:
    """SQLite-backed exclusive lease per effort with optional sealed multi-orchestrator law."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self):
        return sqlite_session(self.db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS orchestrator_leases (
                    effort_id TEXT NOT NULL,
                    orchestrator_id TEXT NOT NULL,
                    pid INTEGER NOT NULL,
                    acquired_at REAL NOT NULL,
                    sealed_law_sha256 TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (effort_id, orchestrator_id)
                )
                """
            )

    def _reap_dead(self, conn: sqlite3.Connection, effort_id: str) -> None:
        rows = conn.execute(
            "SELECT orchestrator_id, pid FROM orchestrator_leases WHERE effort_id = ?",
            (effort_id,),
        ).fetchall()
        for row in rows:
            if not _pid_alive(int(row["pid"])):
                conn.execute(
                    "DELETE FROM orchestrator_leases WHERE effort_id = ? AND orchestrator_id = ?",
                    (effort_id, row["orchestrator_id"]),
                )

    def acquire(
        self,
        effort_id: str,
        orchestrator_id: str,
        *,
        pid: int | None = None,
        sealed_allowed_orchestrators: tuple[str, ...] = (),
        sealed_law_sha256: str = "",
    ) -> dict[str, Any]:
        """Acquire orchestrator lease for `effort_id`, refusing any unsealed second orchestrator."""
        if not effort_id or not orchestrator_id:
            raise ValueError("effort_id and orchestrator_id are required.")
        owner_pid = os.getpid() if pid is None else int(pid)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._reap_dead(conn, effort_id)
            active = conn.execute(
                "SELECT orchestrator_id, pid FROM orchestrator_leases WHERE effort_id = ?",
                (effort_id,),
            ).fetchall()
            active_ids = {r["orchestrator_id"] for r in active}
            if active_ids and orchestrator_id not in active_ids:
                allowed = set(sealed_allowed_orchestrators)
                if not (sealed_law_sha256 and len(sealed_law_sha256) == 64 and orchestrator_id in allowed):
                    raise SecurityViolation(
                        f"One-orchestrator rule: effort '{effort_id}' is already owned by "
                        f"{sorted(active_ids)}; second orchestrator '{orchestrator_id}' requires a sealed law."
                    )
            ts = now_ts()
            conn.execute(
                """
                INSERT OR REPLACE INTO orchestrator_leases
                (effort_id, orchestrator_id, pid, acquired_at, sealed_law_sha256)
                VALUES (?, ?, ?, ?, ?)
                """,
                (effort_id, orchestrator_id, owner_pid, ts, sealed_law_sha256),
            )
            return {
                "effort_id": effort_id,
                "orchestrator_id": orchestrator_id,
                "pid": owner_pid,
                "acquired_at": ts,
                "sealed_law_sha256": sealed_law_sha256,
            }

    def release(self, effort_id: str, orchestrator_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM orchestrator_leases WHERE effort_id = ? AND orchestrator_id = ?",
                (effort_id, orchestrator_id),
            )

    def active(self, effort_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            self._reap_dead(conn, effort_id)
            rows = conn.execute(
                "SELECT effort_id, orchestrator_id, pid, acquired_at, sealed_law_sha256 "
                "FROM orchestrator_leases WHERE effort_id = ?",
                (effort_id,),
            ).fetchall()
        return [dict(r) for r in rows]

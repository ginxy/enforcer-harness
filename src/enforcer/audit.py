"""Tamper-evident hash-chained audit ledger (SQLite WAL + verification)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from enforcer.secrets_guard import redact_object
from enforcer.types import ContractError, canonical_json, now_ts, sha256_text, sqlite_session

GENESIS_HASH = "0" * 64


class AuditLedger:
    """Append-only hash-chained audit log where every row commits to the previous row's SHA-256."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self):
        return sqlite_session(self.db_path, full_sync=True)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_chain (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    actor TEXT NOT NULL,
                    category TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    prev_sha256 TEXT NOT NULL,
                    entry_sha256 TEXT NOT NULL UNIQUE
                )
                """
            )

    def append(self, actor: str, category: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Redact any secrets and append a hash-chained entry atomically."""
        safe_payload = redact_object(payload)
        payload_json = canonical_json(safe_payload)
        ts = now_ts()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT entry_sha256 FROM audit_chain ORDER BY seq DESC LIMIT 1"
            ).fetchone()
            prev_hash = row["entry_sha256"] if row else GENESIS_HASH
            body = canonical_json(
                {
                    "ts": round(ts, 6),
                    "actor": actor,
                    "category": category,
                    "payload": safe_payload,
                    "prev_sha256": prev_hash,
                }
            )
            entry_hash = sha256_text(body)
            cur = conn.execute(
                """
                INSERT INTO audit_chain (ts, actor, category, payload_json, prev_sha256, entry_sha256)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (round(ts, 6), actor, category, payload_json, prev_hash, entry_hash),
            )
            return {
                "seq": cur.lastrowid,
                "ts": round(ts, 6),
                "actor": actor,
                "category": category,
                "payload": safe_payload,
                "prev_sha256": prev_hash,
                "entry_sha256": entry_hash,
            }

    def verify(self) -> dict[str, Any]:
        """Re-compute every link from genesis; raise ContractError on any tampering or gap."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT seq, ts, actor, category, payload_json, prev_sha256, entry_sha256 "
                "FROM audit_chain ORDER BY seq ASC"
            ).fetchall()
        expected_prev = GENESIS_HASH
        for row in rows:
            if row["prev_sha256"] != expected_prev:
                raise ContractError(f"Audit chain broken at seq {row['seq']}: prev_sha256 mismatch.")
            payload = json.loads(row["payload_json"])
            body = canonical_json(
                {
                    "ts": row["ts"],
                    "actor": row["actor"],
                    "category": row["category"],
                    "payload": payload,
                    "prev_sha256": row["prev_sha256"],
                }
            )
            computed = sha256_text(body)
            if computed != row["entry_sha256"]:
                raise ContractError(f"Audit chain tampered at seq {row['seq']}: entry_sha256 mismatch.")
            expected_prev = computed
        return {"ok": True, "entries": len(rows), "head_sha256": expected_prev}

    def tail(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT seq, ts, actor, category, payload_json, prev_sha256, entry_sha256 "
                "FROM audit_chain ORDER BY seq DESC LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()
        return [
            {
                "seq": r["seq"],
                "ts": r["ts"],
                "actor": r["actor"],
                "category": r["category"],
                "payload": json.loads(r["payload_json"]),
                "prev_sha256": r["prev_sha256"],
                "entry_sha256": r["entry_sha256"],
            }
            for r in reversed(rows)
        ]

"""Immutable Drafts, Preview Simulation, and Monotone Seal Store.

Agents may ONLY propose drafts. Removing a gate, widening permissions, or weakening a law
ALWAYS holds for human operator review unless explicitly overridden by the operator.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from enforcer.consultant import auto_seal
from enforcer.secrets_guard import assert_no_secrets
from enforcer.types import ContractError, canonical_json, now_ts, sqlite_session


class DraftStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS drafts (
                    draft_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    key TEXT NOT NULL,
                    base_pin TEXT NOT NULL,
                    before_json TEXT NOT NULL,
                    after_json TEXT NOT NULL,
                    author TEXT NOT NULL,
                    status TEXT NOT NULL,
                    reason TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS workspace_meta (
                    k TEXT PRIMARY KEY,
                    v TEXT NOT NULL
                );
                """
            )

    def _connect(self):
        return sqlite_session(self.db_path)

    def get_pin(self) -> str:
        with self._connect() as conn:
            row = conn.execute("SELECT v FROM workspace_meta WHERE k = 'editing_pin'").fetchone()
            return row["v"] if row else ""

    def set_pin(self, pin: str) -> None:
        with self._connect() as conn:
            conn.execute("INSERT OR REPLACE INTO workspace_meta (k, v) VALUES ('editing_pin', ?)", (pin,))

    def save(
        self,
        *,
        kind: str,
        key: str,
        base_pin: str,
        before: dict[str, Any],
        after: dict[str, Any],
        author: str = "agent",
    ) -> dict[str, Any]:
        assert_no_secrets({"before": before, "after": after}, context="draft")
        did = f"draft-{uuid.uuid4().hex[:12]}"
        ts = now_ts()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO drafts
                (draft_id, kind, key, base_pin, before_json, after_json, author, status, reason, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'saved', '', ?, ?)
                """,
                (did, kind, key, base_pin, canonical_json(before), canonical_json(after), author, ts, ts),
            )
        return self.get(did)

    def get(self, draft_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM drafts WHERE draft_id = ?", (draft_id,)).fetchone()
        if not row:
            raise ContractError(f"Draft not found: {draft_id}")
        d = dict(row)
        d["before"] = json.loads(d.pop("before_json"))
        d["after"] = json.loads(d.pop("after_json"))
        return d

    def list_drafts(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT draft_id FROM drafts ORDER BY created_at DESC").fetchall()
        return [self.get(r["draft_id"]) for r in rows]

    def preview(self, draft_id: str, *, expected_base: str) -> dict[str, Any]:
        d = self.get(draft_id)
        current_pin = self.get_pin()
        if d["base_pin"] != expected_base or (current_pin and current_pin != expected_base):
            raise ContractError("Draft preview is stale: base authority pin has moved.")
        verdict = auto_seal({"kind": d["kind"], "before": d["before"], "after": d["after"]})
        return {
            "draft_id": draft_id,
            "kind": d["kind"],
            "key": d["key"],
            "eligible_auto_seal": bool(verdict["sealed"]),
            "verdict": verdict,
        }

    def review(
        self,
        draft_id: str,
        *,
        expected_base: str,
        operator_override: bool = False,
        auto_seal_switch: bool = False,
    ) -> dict[str, Any]:
        """Approve/seal a draft. Weakening or non-law changes hold unless `operator_override=True`."""
        d = self.get(draft_id)
        prev = self.preview(draft_id, expected_base=expected_base)
        verdict = prev["verdict"]
        can_auto = bool(verdict["sealed"]) and auto_seal_switch and d["author"] == "operator"

        if bool(verdict["sealed"]) and (operator_override or can_auto):
            status = "sealed"
            reason = verdict["reason"]
        elif operator_override:
            status = "sealed-override"
            reason = "Operator explicitly overrode hold on non-monotone change."
        else:
            status = "held"
            reason = verdict["reason"]

        with self._connect() as conn:
            conn.execute(
                "UPDATE drafts SET status = ?, reason = ?, updated_at = ? WHERE draft_id = ?",
                (status, reason, now_ts(), draft_id),
            )
        return self.get(draft_id)

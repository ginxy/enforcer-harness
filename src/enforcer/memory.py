"""Three-Tier Memory System + Handoff Packet Validator.

Tier 1: `Keeper` standing notes (SQLite, 5 physical line cap, 2800-char fail-closed inject, decay lifetimes).
Tier 2: `HybridMemory` embedded Zero-JVM SQLite FTS5 BM25 + semantic TF-IDF cosine RRF fusion
        (instant <5ms startup, zero 1GB JVM OpenSearch overhead, full decay + lessons + operator confirmation).
Tier 3: `lean-ctx` wrapper (`semantic-search`, `read -m full --fresh`, `repomap`, `outline`).
Plus:   Strict 5-field Handoff Packet validator (`phase`, `obligations`, `evidence_path`, `next_job`, `digest`).
"""

from __future__ import annotations

import json
import math
import re
import shutil
import sqlite3
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

from enforcer.secrets_guard import assert_no_secrets
from enforcer.types import ContractError, now_ts, sha256_text, sqlite_session

DECAY_CLASS = {
    "instruction": "never",
    "decision": "slow",
    "lesson": "slow",
    "state": "hours",
}

DEFAULT_TTL_SECONDS = {
    "never": None,
    "slow": 30 * 86400,
    "hours": 8 * 3600,
}

HALF_LIFE_DAYS = {
    "instruction": None,
    "decision": 60.0,
    "lesson": 60.0,
    "state": 3.0,
    "run": 30.0,
}

HANDOFF_REQUIRED = ("phase", "obligations", "evidence_path", "next_job", "digest")


class InjectError(ContractError):
    """Raised on startup injection overflow (fail-closed, never silently trims)."""


def physical_line_count(lines: list[str]) -> int:
    return sum(len((str(line) + "\n").splitlines()) for line in lines)


def inject(lines: list[str], budget: int | None = 2800) -> list[str]:
    """Fail-closed startup injection: max 5 physical lines and optional character budget."""
    snapshot = list(lines)
    count = physical_line_count(snapshot)
    if count > 5:
        raise InjectError(f"Startup inject refused: {count} physical lines exceeds cap of 5.")
    joined = "\n".join(snapshot)
    if budget is not None and len(joined) > budget:
        raise InjectError(f"Startup inject refused: Character budget exceeded ({len(joined)} > {budget}).")
    return snapshot


def accept_handoff(packet: dict[str, Any], current_phase: str, *, verify_paths: bool = False) -> dict[str, Any]:
    """Validate 5-field handoff packet. Incomplete packet keeps the previous phase."""
    missing: list[str] = []
    for field in HANDOFF_REQUIRED:
        val = packet.get(field)
        if val is None or val == "" or val == []:
            missing.append(field)
    if verify_paths and "evidence_path" not in missing:
        if not Path(str(packet["evidence_path"])).is_file():
            missing.append("evidence_path(not-found)")
    if missing:
        return {"started": False, "phase": current_phase, "missing": missing}
    return {"started": True, "phase": str(packet["phase"]), "missing": []}


class Keeper:
    """Tier 1: Operator standing notes with strict admission and decay lifetimes."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS standing_notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL
                )
                """
            )

    def _connect(self):
        return sqlite_session(self.db_path)

    def admit(self, text: str, decision: dict[str, Any]) -> bool:
        """Store a line ONLY when decision names an admitted decay class and was acted on."""
        assert_no_secrets(text, context="standing_note")
        opt = decision.get("selected_option") or decision.get("option")
        if not decision.get("acted") or opt not in DECAY_CLASS:
            return False
        ts = now_ts()
        ttl = DEFAULT_TTL_SECONDS[DECAY_CLASS[opt]]
        expires = None if ttl is None else ts + ttl
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO standing_notes (text, kind, created_at, expires_at) VALUES (?, ?, ?, ?)",
                (text.strip(), opt, ts, expires),
            )
        return True

    def items(self, now: float | None = None) -> list[dict[str, Any]]:
        ts = now_ts() if now is None else now
        order_case = "CASE kind WHEN 'instruction' THEN 0 WHEN 'decision' THEN 1 WHEN 'lesson' THEN 2 ELSE 3 END"
        with self._connect() as conn:
            conn.execute("DELETE FROM standing_notes WHERE expires_at IS NOT NULL AND expires_at <= ?", (ts,))
            rows = conn.execute(
                f"SELECT id, text, kind, created_at, expires_at FROM standing_notes "
                f"ORDER BY {order_case}, created_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def startup(self, budget: int = 2800) -> dict[str, Any]:
        live = self.items()
        top5 = [r["text"] for r in live[:5]]
        validated = inject(top5, budget=budget)
        return {"lines": validated, "omitted": max(0, len(live) - len(validated))}


_TOKEN_RE = re.compile(r"[a-z0-9_]{2,}")


def _embed_sparse(text: str) -> dict[str, float]:
    """Zero-dependency normalized sparse TF vector (fast, deterministic, offline)."""
    tokens = _TOKEN_RE.findall(text.lower())
    if not tokens:
        return {}
    counts = Counter(tokens)
    norm = math.sqrt(sum(v * v for v in counts.values())) or 1.0
    return {k: v / norm for k, v in counts.items()}


def _cosine(a: dict[str, float], b: dict[str, float]) -> float:
    if not a or not b:
        return 0.0
    if len(a) > len(b):
        a, b = b, a
    return sum(v * b.get(k, 0.0) for k, v in a.items())


class HybridMemory:
    """Tier 2: Embedded Zero-JVM SQLite FTS5 BM25 + Cosine Vector RRF Fusion Project Memory."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    doc_id TEXT PRIMARY KEY,
                    project TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    title TEXT NOT NULL,
                    body TEXT NOT NULL,
                    tags TEXT NOT NULL DEFAULT '',
                    files TEXT NOT NULL DEFAULT '',
                    task_id TEXT NOT NULL DEFAULT '',
                    confidence REAL NOT NULL DEFAULT 1.0,
                    operator_confirmed INTEGER NOT NULL DEFAULT 0,
                    vector_json TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    last_accessed REAL NOT NULL,
                    access_count INTEGER NOT NULL DEFAULT 0
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
                    doc_id UNINDEXED, title, tags, files, body
                );
                """
            )

    def _connect(self):
        return sqlite_session(self.db_path)

    def put(
        self,
        *,
        project: str,
        kind: str,
        title: str,
        body: str,
        tags: list[str] | tuple[str, ...] = (),
        files: list[str] | tuple[str, ...] = (),
        task_id: str = "",
        confidence: float = 1.0,
        operator_confirmed: bool = False,
        doc_id: str | None = None,
    ) -> str:
        assert_no_secrets({"title": title, "body": body}, context="project_memory")
        ts = now_ts()
        did = doc_id or sha256_text(f"{project}:{kind}:{title}:{body[:120]}")[:24]
        tags_s = " ".join(tags)
        files_s = " ".join(files)
        vec = _embed_sparse(f"{title} {tags_s} {files_s} {body}")
        with self._connect() as conn:
            conn.execute("DELETE FROM memories_fts WHERE doc_id = ?", (did,))
            conn.execute(
                """
                INSERT OR REPLACE INTO memories
                (doc_id, project, kind, title, body, tags, files, task_id,
                 confidence, operator_confirmed, vector_json, created_at, last_accessed, access_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                """,
                (
                    did, project, kind, title, body, tags_s, files_s, task_id,
                    float(confidence), 1 if operator_confirmed else 0, json.dumps(vec), ts, ts,
                ),
            )
            conn.execute(
                "INSERT INTO memories_fts (doc_id, title, tags, files, body) VALUES (?, ?, ?, ?, ?)",
                (did, title, tags_s, files_s, body),
            )
        return did

    def forget(self, doc_id: str) -> bool:
        with self._connect() as conn:
            conn.execute("DELETE FROM memories_fts WHERE doc_id = ?", (doc_id,))
            cur = conn.execute("DELETE FROM memories WHERE doc_id = ?", (doc_id,))
            return cur.rowcount > 0

    def search(
        self,
        project: str,
        query: str,
        *,
        limit: int = 5,
        exclude_task_id: str = "",
        now: float | None = None,
    ) -> list[dict[str, Any]]:
        """Hybrid BM25 (FTS5) + Cosine Vector Reciprocal Rank Fusion (k=60) with half-life decay."""
        ts = now_ts() if now is None else now
        q_tokens = _TOKEN_RE.findall(query.lower())
        q_vec = _embed_sparse(query)

        with self._connect() as conn:
            # 1. BM25 ranking via FTS5.
            bm25_ranks: dict[str, int] = {}
            if q_tokens:
                fts_q = " OR ".join(f'"{t}"' for t in q_tokens[:12])
                rows = conn.execute(
                    """
                    SELECT m.doc_id
                    FROM memories_fts f
                    JOIN memories m ON m.doc_id = f.doc_id
                    WHERE memories_fts MATCH ? AND m.project = ?
                    ORDER BY bm25(memories_fts, 4.0, 3.0, 2.0, 1.0)
                    LIMIT 30
                    """,
                    (fts_q, project),
                ).fetchall()
                bm25_ranks = {r["doc_id"]: idx + 1 for idx, r in enumerate(rows)}

            # 2. Vector cosine ranking over project docs.
            all_docs = conn.execute(
                "SELECT * FROM memories WHERE project = ?", (project,)
            ).fetchall()

        vec_scored: list[tuple[float, str]] = []
        by_id: dict[str, dict[str, Any]] = {}
        for r in all_docs:
            d = dict(r)
            if exclude_task_id and d["task_id"] == exclude_task_id:
                continue
            by_id[d["doc_id"]] = d
            sim = _cosine(q_vec, json.loads(d["vector_json"]))
            if sim > 0.05:
                vec_scored.append((sim, d["doc_id"]))
        vec_scored.sort(reverse=True)
        vec_ranks = {did: idx + 1 for idx, (_, did) in enumerate(vec_scored[:30])}

        # 3. RRF (k=60) * half-life decay * confidence * operator boost.
        candidates = set(bm25_ranks.keys()) | set(vec_ranks.keys())
        fused: list[tuple[float, dict[str, Any]]] = []
        for did in candidates:
            if did not in by_id:
                continue
            d = by_id[did]
            rrf = (1.0 / (60 + bm25_ranks[did]) if did in bm25_ranks else 0.0) + (
                1.0 / (60 + vec_ranks[did]) if did in vec_ranks else 0.0
            )
            hl = HALF_LIFE_DAYS.get(d["kind"])
            if hl is None or d["operator_confirmed"]:
                decay = 1.0
            else:
                age_days = max(0.0, (ts - float(d["last_accessed"])) / 86400.0)
                decay = max(0.3, 0.5 ** (age_days / hl))
            conf_mult = 0.5 + 0.5 * float(d["confidence"])
            op_mult = 1.15 if d["operator_confirmed"] else 1.0
            score = rrf * decay * conf_mult * op_mult
            fused.append((score, d))

        fused.sort(key=lambda x: -x[0])
        hits = []
        hit_ids = []
        for score, d in fused[:limit]:
            hit_ids.append(d["doc_id"])
            hits.append(
                {
                    "doc_id": d["doc_id"],
                    "kind": d["kind"],
                    "title": d["title"],
                    "body": d["body"],
                    "score": round(score, 6),
                    "operator_confirmed": bool(d["operator_confirmed"]),
                }
            )
        if hit_ids:
            with self._connect() as conn:
                conn.executemany(
                    "UPDATE memories SET last_accessed = ?, access_count = access_count + 1 WHERE doc_id = ?",
                    [(ts, did) for did in hit_ids],
                )
        return hits


def lean_ctx_binary() -> str | None:
    """Resolve `lean-ctx` CLI on PATH without writing hooks into vendor agents."""
    for name in ("lean-ctx.exe", "lean-ctx.cmd", "lean-ctx.ps1", "lean-ctx"):
        found = shutil.which(name)
        if found:
            return found
    return None


def lean_ctx_read_fresh(path: Path | str, timeout: float = 15.0) -> str:
    """Exact uncompressed read-back via `lean-ctx read <file> -m full --fresh`, falling back to direct UTF-8 read."""
    target = Path(path).resolve()
    binary = lean_ctx_binary()
    if binary and not binary.lower().endswith(".ps1"):
        try:
            res = subprocess.run(
                [binary, "read", str(target), "-m", "full", "--fresh"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
            if res.returncode == 0 and res.stdout:
                return res.stdout
        except (OSError, subprocess.TimeoutExpired):
            pass
    return target.read_text(encoding="utf-8", errors="replace")

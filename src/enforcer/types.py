"""Core types, canonical JSON serialization, and cryptographic hashing utilities."""

from __future__ import annotations

import contextlib
import hashlib
import json
import sqlite3
import time
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, Iterator


@contextlib.contextmanager
def sqlite_session(db_path: Path, *, full_sync: bool = False) -> Iterator[sqlite3.Connection]:
    """Open SQLite WAL connection, commit on clean exit, rollback on error, and ALWAYS close."""
    conn = sqlite3.connect(db_path, timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        if full_sync:
            conn.execute("PRAGMA synchronous=FULL")
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


class ContractError(RuntimeError):
    """Raised when a deterministic contract, schema, or integrity invariant is violated."""


class SecurityViolation(ContractError):
    """Raised when a security boundary (secret leak, unauthorized tool, lease violation) is breached."""


class StepPhase(StrEnum):
    BUILDING = "BUILDING"
    VERIFY_PENDING = "VERIFY_PENDING"
    RECEIPT_PENDING = "RECEIPT_PENDING"
    DONE = "DONE"
    BLOCKED = "BLOCKED"
    ERROR = "ERROR"


class LifePhase(StrEnum):
    ENDED = "ENDED"
    READING = "READING"
    READ = "READ"
    STAMPED = "STAMPED"
    MERGED = "MERGED"
    CLOSED = "CLOSED"


class VerdictStatus(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    UNKNOWN = "UNKNOWN"
    ERROR = "ERROR"
    BLOCKED = "BLOCKED"


class TurnMode(StrEnum):
    READ = "read"
    WRITE = "write"


class RunMode(StrEnum):
    MANUAL = ""
    AUTO = "auto"
    GOAL = "goal"


def canonical_json(obj: Any) -> str:
    """Deterministic UTF-8 canonical JSON string with sorted keys and no extraneous whitespace."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def sha256_json(obj: Any) -> str:
    return sha256_text(canonical_json(obj))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def hash_tree(root: Path, files: list[str] | tuple[str, ...]) -> dict[str, str]:
    """Compute sorted relative-path -> sha256 manifest, refusing symlinks and path escapes."""
    resolved_root = root.resolve()
    manifest: dict[str, str] = {}
    for rel in sorted(set(files)):
        norm = Path(rel).as_posix().lstrip("/")
        target = resolved_root / norm
        if target.is_symlink():
            raise ContractError(f"Symlink refused in sealed subject: {norm}")
        resolved = target.resolve()
        try:
            resolved.relative_to(resolved_root)
        except ValueError as exc:
            raise ContractError(f"Path escapes subject root: {rel}") from exc
        if not resolved.is_file():
            raise ContractError(f"Declared subject file missing: {norm}")
        manifest[norm] = sha256_file(resolved)
    return manifest


def now_ts() -> float:
    return time.time()


@dataclass(frozen=True)
class GateVerdict:
    allow: bool
    authority_sha256: str
    candidate_sha256: str
    rules: dict[str, dict[str, Any]]
    blocked_by: tuple[str, ...] = field(default_factory=tuple)
    engine: str = "deterministic"
    evaluated_at: float = field(default_factory=now_ts)

    def to_dict(self) -> dict[str, Any]:
        return {
            "allow": self.allow,
            "authority_sha256": self.authority_sha256,
            "candidate_sha256": self.candidate_sha256,
            "rules": self.rules,
            "blocked_by": list(self.blocked_by),
            "engine": self.engine,
            "evaluated_at": self.evaluated_at,
        }

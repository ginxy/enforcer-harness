"""Memory policy. Compaction, the read cache, and transcripts are lean-ctx."""

from __future__ import annotations

import hashlib
import shutil
import sqlite3
import subprocess
import time
from contextlib import closing
from pathlib import Path

DECAY = {
    "instruction": "never",
    "decision": "slow",
    "lesson": "slow",
    "state": "hours",
}
HANDOFF_FIELDS = ("phase", "obligations", "evidence_path", "next_job", "digest")
# Seconds a class lives. None never expires. The operator can change the numbers in the cockpit.
LIFETIME = {"never": None, "slow": 30 * 86400.0, "hours": 8 * 3600.0}
# Startup order: what must not be forgotten first, the newest of each class first.
ORDER = ("instruction", "decision", "lesson", "state")


class InjectError(ValueError):
    pass


def inject(lines: list[str], *, budget: int | None = None) -> list[str]:
    physical = sum(len((line + "\n").splitlines()) for line in lines)
    if physical > 5:
        raise InjectError(f"startup inject has {physical} lines; the cap is 5")
    if budget is not None and len("\n".join(lines)) > budget:
        raise InjectError("Character budget exceeded")
    return list(lines)


def accept_handoff(packet: dict, phase: str) -> dict:
    missing = [name for name in HANDOFF_FIELDS if packet.get(name) in (None, "", [])]
    if missing:
        return {"started": False, "phase": phase, "missing": missing}
    return {"started": True, "phase": packet["phase"], "missing": []}


class Keeper:
    """The one writer of the memory store. The decision model only names a class or drop."""

    def __init__(self, database: Path) -> None:
        self.database = Path(database)
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS memory_items(
                id TEXT PRIMARY KEY, class TEXT NOT NULL, text TEXT NOT NULL,
                created REAL NOT NULL, admitted_by TEXT NOT NULL)""")
            db.execute("CREATE TABLE IF NOT EXISTS memory_lifetime(speed TEXT PRIMARY KEY, seconds REAL NOT NULL)")

    def _db(self):
        db = sqlite3.connect(self.database, timeout=30)
        db.row_factory = sqlite3.Row
        return _Committed(db)

    def lifetimes(self) -> dict:
        with self._db() as db:
            saved = {row["speed"]: row["seconds"] for row in db.execute("SELECT * FROM memory_lifetime")}
        return {**LIFETIME, **saved, "never": None}

    def set_lifetime(self, speed: str, seconds: float) -> dict:
        if speed not in ("slow", "hours") or not isinstance(seconds, (int, float)) or not 60 <= seconds <= 3650 * 86400:
            raise ValueError("Set the slow or hours lifetime to between one minute and ten years.")
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO memory_lifetime VALUES (?,?)", (speed, float(seconds)))
        return self.lifetimes()

    def admit(self, text: str, decision: dict, *, admitted_by: str, now: float | None = None) -> dict:
        """Store one line under the class the decision names. Anything else stores nothing."""
        if not isinstance(text, str) or not text.strip() or len(text.splitlines()) != 1 or len(text) > 400:
            raise ValueError("A memory item is one line of up to 400 characters.")
        option = decision.get("option")
        if decision.get("acted") is not True or option not in DECAY:
            reason = decision.get("reason") or ("Dropped" if option == "drop" else "No class was chosen")
            return {"stored": False, "class": None, "reason": reason}
        text, now = text.strip(), time.time() if now is None else now
        identifier = hashlib.sha256(text.encode()).hexdigest()[:16]
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO memory_items VALUES (?,?,?,?,?)",
                       (identifier, option, text, now, admitted_by))
        return {"stored": True, "class": option, "id": identifier, "decay": DECAY[option]}

    def forget(self, identifier: str) -> dict:
        with self._db() as db:
            removed = db.execute("DELETE FROM memory_items WHERE id=?", (identifier,)).rowcount
        return {"removed": bool(removed)}

    def items(self, now: float | None = None) -> list[dict]:
        """Live items. An item past its class lifetime is deleted here, by the keeper."""
        now, lifetimes = time.time() if now is None else now, self.lifetimes()
        live = []
        with self._db() as db:
            for row in db.execute("SELECT * FROM memory_items ORDER BY created DESC, id").fetchall():
                seconds = lifetimes[DECAY[row["class"]]]
                expires = None if seconds is None else row["created"] + seconds
                if expires is not None and expires <= now:
                    db.execute("DELETE FROM memory_items WHERE id=?", (row["id"],))
                    continue
                live.append({"id": row["id"], "class": row["class"], "text": row["text"], "created": row["created"],
                             "expires": expires, "admitted_by": row["admitted_by"]})
        return sorted(live, key=lambda item: ORDER.index(item["class"]))

    def startup(self, *, budget: int | None = None, now: float | None = None) -> dict:
        """The five lines a session starts with, and how many live items stayed behind."""
        live = self.items(now)
        lines = [item["text"] for item in live[:5]]
        return {"lines": inject(lines, budget=budget), "omitted": len(live) - len(lines)}


class _Committed:
    """Commit and close. A sqlite3 connection used as a context manager only commits."""

    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self.db

    def __exit__(self, kind, *_):
        with closing(self.db):
            if kind is None:
                self.db.commit()
            else:
                self.db.rollback()


def lean_ctx_binary() -> str | None:
    shim = shutil.which("lean-ctx.cmd")
    if shim:
        native = Path(shim).parent / "node_modules/lean-ctx-bin/bin/lean-ctx.exe"
        if native.is_file():
            return str(native)
    return shutil.which("lean-ctx") or shim


def project_root(path: Path) -> Path:
    resolved = path.resolve()
    for parent in (resolved, *resolved.parents):
        if (parent / "PROJECT.md").is_file() and (parent / "src" / "eh").is_dir():
            return parent
    return resolved.parent


def recall(path: Path) -> str:
    binary = lean_ctx_binary()
    if binary is None:
        raise FileNotFoundError("lean-ctx is not installed")
    path = path.resolve()
    root = project_root(path)
    result = subprocess.run(
        [binary, "read", str(path), "-m", "full", "--fresh"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        cwd=root,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or "lean-ctx read failed"
        raise RuntimeError(detail)
    return result.stdout

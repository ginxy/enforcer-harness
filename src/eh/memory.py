"""Memory policy and the lean-ctx calls. Project memory itself is eh.memdb."""

from __future__ import annotations

import hashlib
import json
import os
import re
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


_SCAN_COMMANDS = {"semantic-search", "repomap"}
_SCAN_SKIP: dict[tuple[str, str], float] = {}
_SKIP_DIRS = {
    ".git", ".hg", ".svn", "__pycache__", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", ".venv", "venv", "node_modules", ".agents", "dist", "build",
    "models", "voices", "backups", "logs", "kokoro", "listen", "chats",
    "memory", "wt",
}
_TEXT_EXTS = {
    ".py", ".js", ".ts", ".tsx", ".jsx", ".json", ".md", ".txt", ".toml",
    ".yaml", ".yml", ".ini", ".cfg", ".cs", ".rs", ".go", ".sh", ".ps1",
    ".bat", ".cmd", ".html", ".css", ".tcss", ".sql", ".rego",
}
_SYMBOL_RE = re.compile(
    r"^(?:async\s+def|def|class|function|export\s+(?:async\s+)?function|export\s+class)\s+([A-Za-z_]\w*)",
    re.M,
)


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


def lean(args: list[str], cwd, timeout: float = 15.0) -> str:
    """One lean-ctx call in a project folder. Empty text when it is missing, slow or fails."""
    binary = lean_ctx_binary()
    if binary is None or os.environ.get("EH_LEAN_SEARCH") == "0":
        return ""
    scan_key = (str(Path(cwd).resolve()), args[0]) if args and args[0] in _SCAN_COMMANDS else None
    if scan_key and _SCAN_SKIP.get(scan_key, 0.0) > time.monotonic():
        return ""
    try:
        result = subprocess.run([binary, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                                timeout=timeout, check=False, cwd=str(cwd), stdin=subprocess.DEVNULL,
                                env={**os.environ, "LEAN_CTX_NO_ONBOARD": "1", "NO_COLOR": "1"})
    except (OSError, subprocess.TimeoutExpired):
        if scan_key:
            _SCAN_SKIP[scan_key] = time.monotonic() + 600.0
        return ""
    if result.returncode != 0:
        if scan_key:
            _SCAN_SKIP[scan_key] = time.monotonic() + 600.0
        return ""
    return result.stdout


def _walk_source_files(project, *, max_files: int = 1500, budget_s: float = 0.8) -> list[Path]:
    root = Path(project).resolve()
    if not root.is_dir():
        return []
    found: list[Path] = []
    deadline = time.monotonic() + budget_s
    for current, dirnames, filenames in os.walk(root):
        if time.monotonic() > deadline or len(found) >= max_files:
            break
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in _SKIP_DIRS and not d.startswith((".", "venv_", "llamacpp"))
        )
        base = Path(current)
        for name in sorted(filenames):
            if len(found) >= max_files or time.monotonic() > deadline:
                break
            path = base / name
            if path.suffix.lower() not in _TEXT_EXTS:
                continue
            try:
                if path.stat().st_size > 256 * 1024:
                    continue
            except OSError:
                continue
            found.append(path)
    return found


def _fallback_places(project, query: str, k: int = 8) -> list[dict]:
    tokens = list(dict.fromkeys(re.findall(r"[a-z0-9_]{3,}", str(query or "").lower())))[:8]
    if not tokens:
        return []
    root = Path(project).resolve()
    files = _walk_source_files(root)
    if not files:
        return []
    scored: list[tuple[int, str, int]] = []
    deadline = time.monotonic() + 0.8
    for path in files:
        if time.monotonic() > deadline:
            break
        rel = path.relative_to(root).as_posix()
        rel_lower = rel.lower()
        score = sum(3 for t in tokens if t in rel_lower)
        line_no = 1
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        text_lower = text.lower()
        body_hits = [t for t in tokens if t in text_lower]
        score += len(body_hits)
        if score <= 0:
            continue
        if body_hits:
            first_pos = min(text_lower.find(t) for t in body_hits)
            line_no = text.count("\n", 0, first_pos) + 1
        scored.append((score, rel, line_no))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [
        {"file": rel, "line": line_no, "symbol": "", "kind": "Match"}
        for _, rel, line_no in scored[:k]
    ]


def _fallback_repo_map(project, tokens: int = 1200) -> str:
    root = Path(project).resolve()
    files = _walk_source_files(root, max_files=600, budget_s=0.8)
    if not files:
        return ""
    budget = max(200, int(tokens) * 4)
    lines: list[str] = []
    used = 0
    deadline = time.monotonic() + 0.8
    for path in files:
        if time.monotonic() > deadline:
            break
        rel = path.relative_to(root).as_posix()
        syms: list[str] = []
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
            for match in _SYMBOL_RE.finditer(text):
                name = match.group(1)
                if name not in syms:
                    syms.append(name)
                if len(syms) >= 6:
                    break
        except OSError:
            pass
        entry = f"{rel}: {', '.join(syms)}" if syms else rel
        if used + len(entry) + 1 > budget:
            break
        lines.append(entry)
        used += len(entry) + 1
    return "\n".join(lines)


def places(project, query: str, k: int = 8, timeout: float = 3.5) -> list[dict]:
    """Where a request most likely lands in the project: lean-ctx search over its index, best first."""
    query = " ".join(str(query or "").split())[:300]
    if not query:
        return []
    out = lean(["semantic-search", query, "--json", "-k", str(k)], project, timeout)
    start = out.find("[{")  # A note line such as "[lean-ctx gateway: ...]" can come first.
    try:
        hits = json.loads(out[start:out.rindex("]") + 1]) if start >= 0 else []
    except ValueError:
        hits = []
    parsed = [
        dict(file=str(h.get("file", "")), line=h.get("line"), symbol=str(h.get("symbol", "")),
             kind=str(h.get("kind", "")))
        for h in hits if isinstance(h, dict) and h.get("file")
    ]
    if parsed:
        return parsed
    if os.environ.get("EH_LEAN_SEARCH") == "0":
        return []
    return _fallback_places(project, query, k)


def orientation(project, task: str, budget: int = 1500) -> str:
    """A short map for the planner's first turn, so it opens the right files instead of reading around."""
    found = places(project, task)
    if not found:
        return ""
    lines, seen = [], set()
    for hit in found:
        text = f"- {hit['file']}:{hit['line']}" + (f" · {hit['symbol']}" if hit["symbol"] and "#chunk" not in hit["symbol"] else "")
        if text not in seen and sum(len(x) + 1 for x in lines) + len(text) <= budget:
            seen.add(text)
            lines.append(text)
    return ("Places in the project that match the request, found by the harness with lean-ctx. Start there and open "
            "only what you need. They are search hits, not a list of files to change:\n" + "\n".join(lines) + "\n")


def outline(project, file: str) -> str:
    """A file's structure without its body: names, signatures and line numbers."""
    root = Path(project).resolve()
    target = (root / file).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise ValueError("Name a file inside the project.")
    return lean(["read", str(target), "-m", "map"], root, 30) or "lean-ctx returned no outline for this file."


def repo_map(project, tokens: int = 1200) -> str:
    """The project's most connected files and their symbols, within a token budget."""
    out = lean(["repomap", "--max-tokens", str(tokens)], project, 5.0)
    if out:
        return out
    if os.environ.get("EH_LEAN_SEARCH") != "0":
        fallback = _fallback_repo_map(project, tokens)
        if fallback:
            return fallback
    return "lean-ctx returned no map for this project."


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

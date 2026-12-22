"""Durable SQLite Project Task Store (WAL mode, single active turn per project).

Includes full workflow observability:
- `task_rounds`: one row per plan->build->check cycle
- `task_messages`: structured conversation (You / Planner / Builder / Harness)
- `task_turns`: exact prompt/response records for click-to-inspect turn auditing
- `project_tests()`: auto-detects the project's native test commands
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from enforcer.accounts import default_lanes
from enforcer.secrets_guard import redact_object
from enforcer.types import ContractError, canonical_json, now_ts, sqlite_session


def project_tests(project: Path | str) -> list[str]:
    """Detect the project's own test commands from its files (never guessed by an agent)."""
    root = Path(project)
    found: list[str] = []

    def has(name: str) -> bool:
        return (root / name).is_file()

    def read_text(name: str) -> str:
        try:
            return (root / name).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    if has("package.json"):
        try:
            script = (json.loads(read_text("package.json")).get("scripts") or {}).get("test") or ""
        except ValueError:
            script = ""
        if script and "no test specified" not in script.lower():
            found.append("pnpm test" if has("pnpm-lock.yaml") else "yarn test" if has("yarn.lock") else "npm test")

    folders = [root] + [root / name for name in ("tests", "test") if (root / name).is_dir()]
    if (
        has("pytest.ini")
        or has("conftest.py")
        or "[tool.pytest" in read_text("pyproject.toml")
        or "[pytest]" in read_text("tox.ini")
        or "[tool:pytest]" in read_text("setup.cfg")
        or any(next(folder.glob(pat), None) for folder in folders for pat in ("test_*.py", "*_test.py"))
    ):
        found.append("python -m pytest -q")
    if has("Cargo.toml"):
        found.append("cargo test")
    if has("go.mod"):
        found.append("go test ./...")
    if next(root.glob("*.sln"), None) or next(root.glob("*.csproj"), None):
        found.append("dotnet test")
    if has("gradlew.bat") or has("gradlew"):
        found.append("gradlew.bat test" if os.name == "nt" else "./gradlew test")
    elif has("pom.xml"):
        found.append("mvn -q test")
    if re.search(r"(?m)^test\s*:", read_text("Makefile")):
        found.append("make test")
    return found


class ProjectRuns:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY,
                    project TEXT NOT NULL,
                    request TEXT NOT NULL,
                    mode TEXT NOT NULL DEFAULT '',
                    phase TEXT NOT NULL,
                    planner TEXT NOT NULL DEFAULT 'neon',
                    planner_model TEXT NOT NULL DEFAULT '',
                    worker TEXT NOT NULL DEFAULT 'neon-worker',
                    worker_model TEXT NOT NULL DEFAULT '',
                    check_cmd TEXT NOT NULL DEFAULT '',
                    authority TEXT NOT NULL DEFAULT '',
                    authority_pin TEXT NOT NULL DEFAULT '',
                    gate_required INTEGER NOT NULL DEFAULT 0,
                    revision INTEGER NOT NULL DEFAULT 1,
                    round INTEGER NOT NULL DEFAULT 0,
                    spec_json TEXT NOT NULL DEFAULT '{}',
                    auto_json TEXT NOT NULL DEFAULT '{}',
                    blocker TEXT NOT NULL DEFAULT '',
                    error TEXT NOT NULL DEFAULT '',
                    answer TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS task_events (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    ts REAL NOT NULL,
                    message TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS task_rounds (
                    task_id TEXT NOT NULL,
                    round INTEGER NOT NULL,
                    started REAL NOT NULL,
                    finished REAL NOT NULL DEFAULT 0,
                    cause TEXT NOT NULL DEFAULT '',
                    outcome TEXT NOT NULL DEFAULT '',
                    detail TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (task_id, round)
                );
                CREATE TABLE IF NOT EXISTS task_messages (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    round INTEGER NOT NULL DEFAULT 1,
                    role TEXT NOT NULL,
                    text TEXT NOT NULL,
                    ts REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS task_turns (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    round INTEGER NOT NULL DEFAULT 1,
                    kind TEXT NOT NULL,
                    lane TEXT NOT NULL,
                    model TEXT NOT NULL DEFAULT '',
                    started REAL NOT NULL,
                    finished REAL NOT NULL DEFAULT 0,
                    prompt TEXT NOT NULL,
                    answer TEXT NOT NULL DEFAULT '',
                    outcome TEXT NOT NULL DEFAULT ''
                );
                CREATE UNIQUE INDEX IF NOT EXISTS idx_one_active_per_project
                ON tasks(project)
                WHERE phase IN ('Planning', 'Discussing', 'Executing', 'Checking', 'Reviewing');
                """
            )
            # Safe migration for existing DBs created before `round` existed.
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(tasks)").fetchall()}
            if "round" not in cols:
                conn.execute("ALTER TABLE tasks ADD COLUMN round INTEGER NOT NULL DEFAULT 0")

    def _connect(self):
        return sqlite_session(self.db_path)

    def create_task(
        self,
        *,
        project: str,
        request: str,
        mode: str = "",
        planner: str = "",
        planner_model: str = "",
        worker: str = "",
        worker_model: str = "",
        check_cmd: str = "",
        max_rounds: int = 8,
        gate_required: bool = False,
    ) -> dict[str, Any]:
        if not planner or not worker:
            def_p, def_w = default_lanes()
            planner = planner or def_p
            worker = worker or def_w
        tid = f"task-{uuid.uuid4().hex[:10]}"
        ts = now_ts()
        auto = {"max_rounds": max(1, min(200, int(max_rounds))), "attempts": 0, "retries": 0}
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO tasks
                    (task_id, project, request, mode, phase, planner, planner_model, worker, worker_model, check_cmd,
                     gate_required, auto_json, round, created_at, updated_at)
                    VALUES (?, ?, ?, ?, 'Planning', ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (
                        tid, str(Path(project).resolve()), redact_object(request), mode,
                        planner, planner_model.strip(), worker, worker_model.strip(),
                        check_cmd, 1 if gate_required else 0, canonical_json(auto), ts, ts,
                    ),
                )
                p_lbl = f"{planner}({planner_model.strip()})" if planner_model.strip() else planner
                w_lbl = f"{worker}({worker_model.strip()})" if worker_model.strip() else worker
                conn.execute(
                    "INSERT INTO task_events (task_id, ts, message) VALUES (?, ?, ?)",
                    (tid, ts, f"Task created ({mode or 'manual'} mode) · planner={p_lbl}, worker={w_lbl}"),
                )
                conn.execute(
                    "INSERT INTO task_messages (task_id, round, role, text, ts) VALUES (?, 0, 'You', ?, ?)",
                    (tid, redact_object(request), ts),
                )
        except sqlite3.IntegrityError as exc:
            raise ContractError("Another active turn is already running in this project.") from exc
        return self.get(tid)

    def get(self, task_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
            if not row:
                raise ContractError(f"Task not found: {task_id}")
            events = [
                dict(e)
                for e in conn.execute(
                    "SELECT seq, ts, message FROM task_events WHERE task_id = ? ORDER BY seq ASC", (task_id,)
                ).fetchall()
            ]
            rounds = [
                dict(r)
                for r in conn.execute(
                    "SELECT round, started, finished, cause, outcome, detail FROM task_rounds WHERE task_id = ? ORDER BY round ASC",
                    (task_id,),
                ).fetchall()
            ]
            messages = list(
                reversed(
                    [
                        dict(m)
                        for m in conn.execute(
                            "SELECT seq, round, role, text, ts FROM task_messages WHERE task_id = ? ORDER BY seq DESC LIMIT 80",
                            (task_id,),
                        ).fetchall()
                    ]
                )
            )
            turns = [
                dict(t)
                for t in conn.execute(
                    "SELECT seq, round, kind, lane, model, started, finished, outcome, "
                    "length(prompt) AS prompt_len, length(answer) AS answer_len "
                    "FROM task_turns WHERE task_id = ? ORDER BY seq ASC",
                    (task_id,),
                ).fetchall()
            ]
        d = dict(row)
        d["gate_required"] = bool(d["gate_required"])
        d["spec"] = json.loads(d.pop("spec_json")) or None
        d["auto"] = json.loads(d.pop("auto_json"))
        d["events"] = events
        d["rounds"] = rounds
        d["messages"] = messages
        d["turns"] = turns
        d["refused_count"] = sum(1 for e in events if e["message"].startswith("Refused · "))
        d["undone_count"] = sum(1 for e in events if e["message"].startswith("Undone · "))
        d["tool_count"] = sum(
            1
            for e in events
            if any(e["message"].startswith(p) for p in ("Reading ", "Changing ", "Running ", "Searching ", "Using ", "Fetching ", "Deleting ", "Moving "))
        )
        asked = list(d["auto"].get("asked_programs") or [])
        d["asked_programs"] = asked
        return d

    def latest(self, project: str | None = None) -> dict[str, Any] | None:
        with self._connect() as conn:
            if project:
                row = conn.execute(
                    "SELECT task_id FROM tasks WHERE project = ? ORDER BY updated_at DESC LIMIT 1",
                    (str(Path(project).resolve()),),
                ).fetchone()
            else:
                row = conn.execute("SELECT task_id FROM tasks ORDER BY updated_at DESC LIMIT 1").fetchone()
        return self.get(row["task_id"]) if row else None

    def list_tasks(self, limit: int = 25, project: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if project:
                rows = conn.execute(
                    "SELECT task_id FROM tasks WHERE project = ? ORDER BY updated_at DESC LIMIT ?",
                    (str(Path(project).resolve()), max(1, int(limit))),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT task_id FROM tasks ORDER BY updated_at DESC LIMIT ?",
                    (max(1, int(limit)),),
                ).fetchall()
        return [self.get(r["task_id"]) for r in rows]

    def list_summaries(self, limit: int = 30, project: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if project:
                rows = conn.execute(
                    "SELECT task_id, request, mode, phase, planner, worker, round, revision, updated_at "
                    "FROM tasks WHERE project = ? ORDER BY updated_at DESC LIMIT ?",
                    (str(Path(project).resolve()), max(1, int(limit))),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT task_id, request, mode, phase, planner, worker, round, revision, updated_at "
                    "FROM tasks ORDER BY updated_at DESC LIMIT ?",
                    (max(1, int(limit)),),
                ).fetchall()
        return [dict(r) for r in rows]

    def add_message(self, task_id: str, role: str, text: str, round_num: int | None = None) -> int:
        content = redact_object(str(text or ""))
        if not content.strip():
            return 0
        with self._connect() as conn:
            if round_num is None:
                row = conn.execute("SELECT round FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
                round_num = int(row["round"]) if row else 0
            cur = conn.execute(
                "INSERT INTO task_messages (task_id, round, role, text, ts) VALUES (?, ?, ?, ?, ?)",
                (task_id, int(round_num), str(role), content[:12000], now_ts()),
            )
            return int(cur.lastrowid)

    def start_round(self, task_id: str, cause: str = "") -> int:
        ts = now_ts()
        with self._connect() as conn:
            row = conn.execute("SELECT round FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
            if not row:
                raise ContractError(f"Task not found: {task_id}")
            nxt = int(row["round"]) + 1
            conn.execute("UPDATE tasks SET round = ?, updated_at = ? WHERE task_id = ?", (nxt, ts, task_id))
            conn.execute(
                "INSERT OR REPLACE INTO task_rounds (task_id, round, started, finished, cause, outcome, detail) "
                "VALUES (?, ?, ?, 0, ?, '', '')",
                (task_id, nxt, ts, redact_object(cause)[:400]),
            )
            return nxt

    def finish_round(self, task_id: str, round_num: int, outcome: str, detail: str = "") -> None:
        if round_num <= 0:
            return
        with self._connect() as conn:
            conn.execute(
                "UPDATE task_rounds SET finished = ?, outcome = ?, detail = ? WHERE task_id = ? AND round = ?",
                (now_ts(), str(outcome), redact_object(detail)[:600], task_id, int(round_num)),
            )

    def record_turn_start(self, task_id: str, round_num: int, kind: str, lane: str, model: str, prompt: str) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO task_turns (task_id, round, kind, lane, model, started, prompt) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (task_id, int(round_num), str(kind), str(lane), str(model), now_ts(), redact_object(prompt)[:20000]),
            )
            return int(cur.lastrowid)

    def record_turn_finish(self, seq: int, answer: str = "", outcome: str = "") -> None:
        if seq <= 0:
            return
        with self._connect() as conn:
            conn.execute(
                "UPDATE task_turns SET finished = ?, answer = ?, outcome = ? WHERE seq = ?",
                (now_ts(), redact_object(answer)[:20000], redact_object(outcome)[:1000], int(seq)),
            )

    def get_turn(self, task_id: str, seq: int) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM task_turns WHERE task_id = ? AND seq = ?", (task_id, int(seq))
            ).fetchone()
        if not row:
            raise ContractError(f"Turn {seq} not found for task {task_id}.")
        return dict(row)

    def set_lanes(
        self,
        task_id: str,
        *,
        planner: str | None = None,
        planner_model: str | None = None,
        worker: str | None = None,
        worker_model: str | None = None,
    ) -> dict[str, Any]:
        cur = self.get(task_id)
        with self._connect() as conn:
            conn.execute(
                "UPDATE tasks SET planner = ?, planner_model = ?, worker = ?, worker_model = ?, "
                "revision = revision + 1, updated_at = ? WHERE task_id = ?",
                (
                    planner if planner is not None else cur["planner"],
                    planner_model if planner_model is not None else cur["planner_model"],
                    worker if worker is not None else cur["worker"],
                    worker_model if worker_model is not None else cur["worker_model"],
                    now_ts(),
                    task_id,
                ),
            )
        return self.get(task_id)

    def set_mode(self, task_id: str, mode: str, max_rounds: int | None = None) -> dict[str, Any]:
        if mode not in ("", "auto", "goal"):
            raise ContractError(f"Invalid mode '{mode}'. Use '', 'auto', or 'goal'.")
        cur = self.get(task_id)
        new_auto = dict(cur["auto"])
        if max_rounds is not None:
            new_auto["max_rounds"] = max(1, min(200, int(max_rounds)))
        if mode in ("auto", "goal"):
            new_auto.pop("halted", None)
        with self._connect() as conn:
            conn.execute(
                "UPDATE tasks SET mode = ?, auto_json = ?, revision = revision + 1, updated_at = ? WHERE task_id = ?",
                (mode, canonical_json(new_auto), now_ts(), task_id),
            )
            conn.execute(
                "INSERT INTO task_events (task_id, ts, message) VALUES (?, ?, ?)",
                (task_id, now_ts(), f"Mode switched to {mode or 'manual'}."),
            )
        return self.get(task_id)

    def update(
        self,
        task_id: str,
        *,
        phase: str | None = None,
        spec: dict[str, Any] | None = None,
        auto_patch: dict[str, Any] | None = None,
        check_cmd: str | None = None,
        authority: str | None = None,
        authority_pin: str | None = None,
        gate_required: bool | None = None,
        blocker: str | None = None,
        error: str | None = None,
        answer: str | None = None,
        event: str | None = None,
    ) -> dict[str, Any]:
        cur = self.get(task_id)
        ts = now_ts()
        new_auto = dict(cur["auto"])
        if auto_patch:
            new_auto.update(auto_patch)
        new_phase = phase if phase is not None else cur["phase"]
        new_rev = cur["revision"] + 1
        new_gate_req = cur["gate_required"] or bool(gate_required)  # Sticky!
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    UPDATE tasks SET
                        phase = ?,
                        spec_json = ?,
                        auto_json = ?,
                        check_cmd = ?,
                        authority = ?,
                        authority_pin = ?,
                        gate_required = ?,
                        blocker = ?,
                        error = ?,
                        answer = ?,
                        revision = ?,
                        updated_at = ?
                    WHERE task_id = ?
                    """,
                    (
                        new_phase,
                        canonical_json(spec if spec is not None else (cur["spec"] or {})),
                        canonical_json(new_auto),
                        check_cmd if check_cmd is not None else cur["check_cmd"],
                        authority if authority is not None else cur["authority"],
                        authority_pin if authority_pin is not None else cur["authority_pin"],
                        1 if new_gate_req else 0,
                        redact_object(blocker if blocker is not None else cur["blocker"]),
                        redact_object(error if error is not None else cur["error"]),
                        redact_object(answer if answer is not None else cur["answer"]),
                        new_rev,
                        ts,
                        task_id,
                    ),
                )
                if event:
                    conn.execute(
                        "INSERT INTO task_events (task_id, ts, message) VALUES (?, ?, ?)",
                        (task_id, ts, redact_object(event)),
                    )
        except sqlite3.IntegrityError as exc:
            raise ContractError("Cannot transition to a busy phase while another turn is active.") from exc
        return self.get(task_id)

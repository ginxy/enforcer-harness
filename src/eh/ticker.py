"""One tick, two tables. A tick commits at most one job. A replay commits none."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

LIFE = ("ENDED", "READING", "READ", "STAMPED", "MERGED", "CLOSED")
LIFE_NEXT = {
    "ENDED": "READING",
    "READING": "READ",
    "READ": "STAMPED",
    "STAMPED": "MERGED",
    "MERGED": "CLOSED",
}
STEP_NEXT = {
    ("BUILDING", "implementation.finished"): ("VERIFY_PENDING", "verify"),
    ("VERIFY_PENDING", "verification.passed"): ("RECEIPT_PENDING", "receipt"),
    ("VERIFY_PENDING", "verification.blocked"): ("BLOCKED", None),
    ("RECEIPT_PENDING", "receipt.recorded"): ("DONE", None),
}
CLAIMS = {"done", "fertig", "works"}


class ContractError(Exception):
    pass


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def job_id(run_id: str, kind: str) -> str:
    return _sha(f"{run_id}\n{kind}".encode())


def open_run(directory: Path, run_id: str) -> None:
    # When the job-life controller is explicitly started alongside LiH, record
    # its immutable subject binding at creation. Standalone runs still work.
    controller = directory.resolve() / "controller.sqlite3"
    binding = None
    if controller.is_file():
        with closing(sqlite3.connect(controller.as_uri() + "?mode=ro", uri=True)) as db:
            config = json.loads(db.execute("SELECT config FROM controller").fetchone()[0])
        if config["run_id"] != run_id:
            raise ContractError("LiH controller run ID does not match the job-life run.")
        binding = config["candidate_sha256"], config["authority_sha256"]
    else:
        directory.mkdir(parents=True, exist_ok=False)
    database = directory / "eh.sqlite3"
    database.touch(exist_ok=False)
    with closing(sqlite3.connect(database)) as db, db:
        db.executescript(
            """
            CREATE TABLE subject(candidate TEXT NOT NULL, authority TEXT NOT NULL);
            CREATE TABLE controller (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                run_id TEXT NOT NULL,
                step_phase TEXT NOT NULL,
                life_phase TEXT NOT NULL,
                main TEXT NOT NULL,
                uncoupled INTEGER NOT NULL,
                consumed INTEGER NOT NULL,
                prefix_sha TEXT NOT NULL,
                file_sha TEXT NOT NULL
            );
            CREATE TABLE events (
                id TEXT PRIMARY KEY,
                payload TEXT NOT NULL,
                job_id TEXT
            );
            CREATE TABLE jobs (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                status TEXT NOT NULL
            );
            """
        )
        if binding:
            db.execute("INSERT INTO subject VALUES (?,?)", binding)
        db.execute(
            "INSERT INTO controller VALUES (1, ?, 'BUILDING', 'ENDED', 'green', 0, 0, ?, '')",
            (run_id, _sha(b"")),
        )


def _connect(directory: Path) -> sqlite3.Connection:
    db = sqlite3.connect(directory / "eh.sqlite3")
    db.row_factory = sqlite3.Row
    return db


def _snapshot(db: sqlite3.Connection, committed: int) -> dict:
    row = db.execute("SELECT * FROM controller").fetchone()
    jobs = [
        {"id": item["id"], "kind": item["kind"], "status": item["status"]}
        for item in db.execute("SELECT id, kind, status FROM jobs ORDER BY rowid")
    ]
    return {
        "run_id": row["run_id"],
        "step_phase": row["step_phase"],
        "life_phase": row["life_phase"],
        "main": row["main"],
        "uncoupled": bool(row["uncoupled"]),
        "committed": committed,
        "jobs": jobs,
    }


def _insert_job(db: sqlite3.Connection, run_id: str, kind: str) -> str | None:
    identifier = job_id(run_id, kind)
    cursor = db.execute(
        "INSERT INTO jobs VALUES (?, ?, 'committed') ON CONFLICT(id) DO NOTHING",
        (identifier, kind),
    )
    if cursor.rowcount != 1:
        return None
    return identifier


def _apply(db: sqlite3.Connection, event: dict, transitions: dict) -> str | None:
    row = db.execute("SELECT * FROM controller").fetchone()
    run_id = row["run_id"]
    kind = event.get("type")
    if kind == "main":
        if event.get("status") == "red":
            db.execute("UPDATE controller SET main = 'red', uncoupled = 1")
        return None
    if kind == "claim":
        claim = str(event.get("claim", "")).strip().lower()
        path = event.get("path")
        exists = isinstance(path, str) and path != "" and Path(path).is_file()
        if claim not in CLAIMS or row["life_phase"] != "ENDED" or not exists:
            return None
        db.execute("UPDATE controller SET life_phase = 'READING'")
        return _insert_job(db, run_id, "READING")
    if kind == "advance":
        current = row["life_phase"]
        following = transitions.get(current)
        if following == "READING":
            path = event.get("path")
            if not isinstance(path, str) or not path or not Path(path).is_file():
                return None
        if following is None:
            return None
        if row["main"] == "red" and following in ("MERGED", "CLOSED"):
            db.execute("UPDATE controller SET uncoupled = 1")
            return None
        db.execute("UPDATE controller SET life_phase = ?", (following,))
        return _insert_job(db, run_id, following)
    if kind == "step":
        name = event.get("event")
        if name != "implementation.finished":
            raise ContractError("The agent channel may only request verification.")
        key = (row["step_phase"], name)
        if key not in STEP_NEXT:
            raise ContractError(f"Illegal step transition: {row['step_phase']} + {name}")
        following, effect = STEP_NEXT[key]
        db.execute("UPDATE controller SET step_phase = ?", (following,))
        if effect is None:
            return None
        return _insert_job(db, run_id, effect)
    raise ContractError(f"Unknown event type: {kind}")


def tick(directory: Path, log: Path) -> dict:
    return _tick(directory, log, LIFE_NEXT)


def _tick(directory: Path, log: Path, transitions: dict) -> dict:
    directory = directory.resolve()
    raw = log.read_bytes()
    with closing(_connect(directory)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT consumed, prefix_sha, file_sha FROM controller").fetchone()
        consumed = row["consumed"]
        if len(raw) < consumed or _sha(raw[:consumed]) != row["prefix_sha"]:
            raise ContractError("Previously consumed log prefix was changed or truncated.")
        end = raw.rfind(b"\n") + 1
        # Unchanged bytes are a replay only once every complete line was consumed.
        # A tick stops after one job, so the next wake must read the lines behind it.
        if _sha(raw) == row["file_sha"] and consumed >= end:
            return _snapshot(db, 0)
        applied_end = consumed
        committed_id = None
        index = consumed
        with db:
            while index < end and committed_id is None:
                newline = raw.find(b"\n", index, end)
                if newline < 0:
                    break
                line = raw[index:newline]
                index = newline + 1
                if not line.strip():
                    applied_end = index
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ContractError(f"Malformed event log: {exc}") from exc
                if not isinstance(event, dict) or not isinstance(event.get("id"), str):
                    raise ContractError("Each event needs a string id.")
                event_id = event["id"]
                if db.execute("SELECT id FROM events WHERE id = ?", (event_id,)).fetchone():
                    applied_end = index
                    continue
                committed_id = _apply(db, event, transitions)
                db.execute(
                    "INSERT INTO events VALUES (?, ?, ?)",
                    (event_id, json.dumps(event, sort_keys=True), committed_id),
                )
                applied_end = index
            db.execute(
                "UPDATE controller SET consumed = ?, prefix_sha = ?, file_sha = ?",
                (applied_end, _sha(raw[:applied_end]), _sha(raw)),
            )
        return _snapshot(db, 1 if committed_id else 0)

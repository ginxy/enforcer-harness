"""Bounded log-driven step controller: request -> real gate -> local receipt.

The state machine and effect allowlist are reviewed code, not commands supplied by logs.
SQLite commits transitions with their outbox jobs; a process lock serializes local ticks.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
from contextlib import closing, contextmanager
from pathlib import Path

if os.name == "nt":
    import msvcrt

from lih.engine import collect_and_gate
from lih.project import (
    ROOT,
    ContractError,
    _unique_pairs,
    copy_candidate,
    digest,
    load_authority,
    load_project,
    read_json,
    safe_path,
    seal,
    source_manifest,
    validate,
    write_json,
)

TRANSITIONS = {
    ("BUILDING", "implementation.finished"): ("VERIFY_PENDING", "verify"),
    ("VERIFY_PENDING", "verification.passed"): ("RECEIPT_PENDING", "receipt"),
    ("VERIFY_PENDING", "verification.blocked"): ("BLOCKED", None),
    ("VERIFY_PENDING", "verification.error"): ("ERROR", None),
    ("RECEIPT_PENDING", "receipt.recorded"): ("DONE", None),
    ("RECEIPT_PENDING", "receipt.error"): ("ERROR", None),
}
MAX_LOG_BYTES = 1_000_000
MAX_ATTEMPTS = 3
EVENT_SCHEMA = "schemas/enforcer-event.schema.json"


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def transition(phase: str, event: str) -> tuple[str, str | None]:
    try:
        return TRANSITIONS[phase, event]
    except KeyError as exc:
        raise ContractError(f"Illegal step transition: {phase} + {event}") from exc


def job_id(config: dict, kind: str) -> str:
    identity = [config[k] for k in ("run_id", "authority_sha256", "candidate_sha256")]
    return sha(canonical([*identity, kind]).encode())


def completion(config: dict) -> dict:
    return {
        "version": 1,
        "event_id": "completion-1",
        "run_id": config["run_id"],
        "type": "implementation.finished",
        "authority_sha256": config["authority_sha256"],
        "candidate_sha256": config["candidate_sha256"],
        "claims": {"finished": True, "tested": True, "all_green": True},
    }


def init(authority: Path, pin: str, candidate: Path, state: Path, run_id: str) -> dict:
    authority, candidate, state = authority.resolve(), candidate.resolve(), state.resolve()
    if authority.is_relative_to(candidate) or any(
        state.is_relative_to(root) for root in (authority, candidate)
    ):
        raise ContractError("Authority and controller state must be outside the candidate.")
    project, pin = load_authority(authority, pin)
    _, subject = source_manifest(candidate, project.bindings["candidate_files"])
    config = {
        "run_id": run_id,
        "authority": str(authority),
        "authority_sha256": pin,
        "candidate": str(candidate),
        "candidate_sha256": subject,
    }
    event = completion(config)
    validate(event, safe_path(authority, EVENT_SCHEMA))
    state.mkdir(parents=True, exist_ok=False)
    with closing(sqlite3.connect(state / "controller.sqlite3")) as db, db:
        db.executescript("""
            CREATE TABLE controller (
                id INTEGER PRIMARY KEY CHECK (id = 1), config TEXT NOT NULL,
                phase TEXT NOT NULL, consumed INTEGER NOT NULL, prefix_sha TEXT NOT NULL
            );
            CREATE TABLE events (
                id TEXT PRIMARY KEY, payload TEXT NOT NULL,
                before_phase TEXT NOT NULL, after_phase TEXT NOT NULL
            );
            CREATE TABLE jobs (
                id TEXT PRIMARY KEY, kind TEXT UNIQUE NOT NULL,
                status TEXT NOT NULL, attempts INTEGER NOT NULL, result TEXT
            );
        """)
        db.execute(
            "INSERT INTO controller VALUES (1, ?, 'BUILDING', 0, ?)",
            (canonical(config), sha(b"")),
        )
    (state / "completion.example.jsonl").write_text(canonical(event) + "\n")
    return config


@contextmanager
def locked(state: Path):
    if not (state / "controller.sqlite3").is_file():
        raise ContractError(f"No enforcer state at {state}")
    with (state / "controller.lock").open("a+") as lock:
        try:
            if os.name == "nt":
                if lock.seek(0, os.SEEK_END) == 0:
                    lock.write(" ")
                    lock.flush()
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, OSError) as exc:
            if os.name != "nt" and not isinstance(exc, BlockingIOError):
                raise
            raise ContractError("Another enforcer tick is active; retry later.") from exc
        try:
            with closing(sqlite3.connect(state / "controller.sqlite3", timeout=0)) as db:
                db.row_factory = sqlite3.Row
                yield db
        finally:
            if os.name == "nt":
                try:
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass


def check_context(config: dict) -> None:
    project, _ = load_authority(Path(config["authority"]), config["authority_sha256"])
    _, subject = source_manifest(Path(config["candidate"]), project.bindings["candidate_files"])
    if subject != config["candidate_sha256"]:
        raise ContractError("Candidate revision changed; start a new bound run.")


def apply_event(db, config: dict, key: str, event: str, payload: dict) -> None:
    encoded = canonical(payload)
    previous = db.execute("SELECT payload FROM events WHERE id = ?", (key,)).fetchone()
    if previous:
        if previous["payload"] != encoded:
            raise ContractError(f"Event ID reused with different content: {key}")
        return
    phase = db.execute("SELECT phase FROM controller").fetchone()["phase"]
    following, effect = transition(phase, event)
    db.execute("INSERT INTO events VALUES (?, ?, ?, ?)", (key, encoded, phase, following))
    db.execute("UPDATE controller SET phase = ?", (following,))
    if effect:
        db.execute(
            "INSERT INTO jobs VALUES (?, ?, 'pending', 0, NULL)", (job_id(config, effect), effect)
        )


def ingest(db, config: dict, log: Path) -> bool:
    with log.open("rb") as handle:
        content = handle.read(MAX_LOG_BYTES + 1)
    if len(content) > MAX_LOG_BYTES:
        raise ContractError("Experiment log exceeds 1 MB; rotation is not implemented.")
    row = db.execute("SELECT consumed, prefix_sha FROM controller").fetchone()
    offset = row["consumed"]
    if len(content) < offset or sha(content[:offset]) != row["prefix_sha"]:
        raise ContractError("Previously consumed log prefix was changed or truncated.")
    end = content.rfind(b"\n") + 1
    with db:
        for line in content[offset:end].splitlines():
            if not line.strip():
                continue
            try:
                event = json.loads(line, object_pairs_hook=_unique_pairs)
            except (UnicodeError, json.JSONDecodeError) as exc:
                raise ContractError(f"Malformed completion log: {exc}") from exc
            validate(event, safe_path(Path(config["authority"]), EVENT_SCHEMA))
            if event["type"] != "implementation.finished":
                raise ContractError("The agent channel may only request verification.")
            for name in ("run_id", "authority_sha256", "candidate_sha256"):
                if event[name] != config[name]:
                    raise ContractError(f"Event {name} does not match this run.")
            apply_event(db, config, f"agent:{event['event_id']}", event["type"], event)
        db.execute(
            "UPDATE controller SET consumed = ?, prefix_sha = ?",
            (end, sha(content[:end])),
        )
    return bool(content[end:])


def verify(config: dict, state: Path) -> tuple[str, dict]:
    decision = collect_and_gate(
        Path(config["authority"]),
        Path(config["candidate"]),
        state / "evidence",
        pin=config["authority_sha256"],
        require_pin=True,
    )
    check_context(config)
    context = decision.get("context", {})
    if (
        context.get("candidate_digest") != config["candidate_sha256"]
        or context.get("authority_digest") != config["authority_sha256"]
        or type(decision.get("allow")) is not bool
    ):
        raise ContractError("Gate decision is not bound to this run.")
    path = Path(decision["run"]) / "decision.json"
    result = {"decision": str(path), "sha256": digest(path), "allow": decision["allow"]}
    return ("verification.passed" if decision["allow"] else "verification.blocked"), result


def receipt(db, config: dict, state: Path, identifier: str) -> tuple[str, dict]:
    verified = json.loads(
        db.execute("SELECT result FROM jobs WHERE kind = 'verify' AND status = 'done'").fetchone()[
            "result"
        ]
    )
    evidence = Path(verified["decision"])
    if digest(evidence) != verified["sha256"] or read_json(evidence).get("allow") is not True:
        raise ContractError("Recorded gate evidence changed or does not allow acceptance.")
    value = {
        "kind": "local-experiment-receipt",
        "job_id": identifier,
        "run_id": config["run_id"],
        "authority_sha256": config["authority_sha256"],
        "candidate_sha256": config["candidate_sha256"],
        "decision_sha256": verified["sha256"],
    }
    path = safe_path(state, "receipt.json")
    if path.exists():
        if read_json(path) != value:
            raise ContractError("Existing receipt conflicts with this job.")
    else:
        temporary = safe_path(state, "receipt.tmp.json")
        write_json(temporary, value)
        temporary.replace(path)
    return "receipt.recorded", value


def execute_one(db, config: dict, state: Path) -> None:
    job = db.execute(
        "SELECT * FROM jobs WHERE status = 'pending' ORDER BY rowid LIMIT 1"
    ).fetchone()
    if job is None:
        return
    error_event = "verification.error" if job["kind"] == "verify" else "receipt.error"
    if job["attempts"] >= MAX_ATTEMPTS:
        event, result = error_event, {"error": "Interrupted-job attempt budget exhausted."}
    else:
        with db:
            db.execute("UPDATE jobs SET attempts = attempts + 1 WHERE id = ?", (job["id"],))
        try:
            if job["kind"] == "verify":
                event, result = verify(config, state)
            elif job["kind"] == "receipt":
                event, result = receipt(db, config, state, job["id"])
            else:
                raise ContractError(f"Unrecognized outbox job: {job['kind']}")
        except (ContractError, OSError, subprocess.SubprocessError) as exc:
            event, result = error_event, {"error": f"{type(exc).__name__}: {exc}"}
    with db:
        apply_event(db, config, f"runner:{job['id']}", event, {"type": event, "result": result})
        db.execute(
            "UPDATE jobs SET status = 'done', result = ? WHERE id = ?",
            (canonical(result), job["id"]),
        )


def tick(state: Path, log: Path) -> dict:
    state = state.resolve()
    with locked(state) as db:
        config = json.loads(db.execute("SELECT config FROM controller").fetchone()["config"])
        check_context(config)
        partial = ingest(db, config, log)
        execute_one(db, config, state)
        return {
            "run_id": config["run_id"],
            "phase": db.execute("SELECT phase FROM controller").fetchone()["phase"],
            "partial_line": partial,
            "jobs": [
                dict(row) | {"result": json.loads(row["result"]) if row["result"] else None}
                for row in db.execute(
                    "SELECT id, kind, status, attempts, result FROM jobs ORDER BY rowid"
                )
            ],
        }


def demo(output: Path) -> dict:
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    project = load_project(ROOT / "project.json")
    authority = output / "authority"
    pin = seal(project, authority)
    scenarios = {}
    for variant, expected in (("intact", "DONE"), ("false-green", "BLOCKED")):
        root = output / variant
        candidate, state, log = root / "candidate", root / "state", root / "agent.jsonl"
        copy_candidate(ROOT / "examples/chat", candidate, project.bindings["candidate_files"])
        if variant == "false-green":
            path = candidate / "python/server.py"
            original = path.read_text()
            anchor = "ENFORCE_OWNER = True"
            if original.count(anchor) != 1:
                raise ContractError("Demo guard mutation no longer has one target.")
            path.write_text(original.replace(anchor, "ENFORCE_OWNER = False"))
        config = init(authority, pin, candidate, state, variant)
        event = canonical(completion(config)) + "\n"
        half = len(event) // 2
        log.write_text(event[:half])
        partial = tick(state, log)
        with log.open("a") as handle:
            handle.write(event[half:])
        verified = tick(state, log)
        with log.open("a") as handle:
            handle.write(event)
        final = tick(state, log)
        repeated = tick(state, log)
        if (
            partial["phase"] != "BUILDING"
            or partial["jobs"]
            or final["phase"] != expected
            or repeated != final
            or any(job["attempts"] != 1 for job in final["jobs"])
            or (state / "receipt.json").exists() != (expected == "DONE")
        ):
            raise ContractError(f"Enforcer demonstration failed: {variant}")
        scenarios[variant] = {"partial": partial, "verified": verified, "final": final}
    report = {"scope": "Local step-control experiment, not production authorization", **scenarios}
    write_json(output / "experiment.json", report)
    return report


def register(commands) -> None:
    parser = commands.add_parser(
        "enforcer", help="Experimental deterministic log-to-job controller."
    )
    actions = parser.add_subparsers(dest="action", required=True)
    setup = actions.add_parser("init")
    setup.add_argument("--authority", type=Path, required=True)
    setup.add_argument("--pin", required=True)
    setup.add_argument("--candidate", type=Path, required=True)
    setup.add_argument("--state", type=Path, required=True)
    setup.add_argument("--run-id", required=True)
    run = actions.add_parser("tick")
    run.add_argument("--state", type=Path, required=True)
    run.add_argument("--events", type=Path, required=True)
    example = actions.add_parser("demo")
    example.add_argument("--output", type=Path, default=ROOT / "build/enforcer")


def dispatch(args) -> int:
    try:
        if args.action == "init":
            result = init(args.authority, args.pin, args.candidate, args.state, args.run_id)
        elif args.action == "demo":
            result = demo(args.output)
        else:
            result = tick(args.state, args.events)
        print(json.dumps(result, indent=2, sort_keys=True))
        return {"DONE": 0, "ERROR": 2}.get(result["phase"], 1) if "phase" in result else 0
    except sqlite3.Error as exc:
        raise ContractError(f"Enforcer persistence error: {exc}") from exc

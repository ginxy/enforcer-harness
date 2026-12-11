"""Durable project plans, worker handoffs and independent project checks."""

import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
from contextlib import closing, contextmanager
from pathlib import Path

from eh.task_desk import LANES, WORKERS, lanes
from eh.session_files import write_task_record
from lih.project import load_authority

BUSY = ("Planning", "Discussing", "Executing", "Checking", "Reviewing")
MODES = ("", "auto", "goal")
RECENT_ROUNDS = 6
RUNNER = Path(__file__).resolve().parents[2] / "scripts/project_job.py"


def reported_blocker(report):
    """Read the worker's explicit outcome, including the older stop-before-write report."""
    opening = [line.replace("**", "").strip() for line in (report or "").strip().splitlines() if line.strip()][:6]
    first = opening[0] if opening else ""
    # Host output can put a decoration line before the worker's first line.
    for line in opening:
        marker = re.match(r"^(?:WORKER BLOCKED|Blocked):\s*(.*)", line, re.I)
        if marker:
            return marker[1] or "The worker reported a blocker. Review its report."
    if first.lower().startswith("stopped before any write"):
        detail = re.search(r"^Blocker(?: is |: *)([^\n]+)", report, re.M | re.I)
        return detail[0] if detail else first
    return ""


def effective_check(command):
    """Resolve a bare Windows python3 command without re-tokenizing its arguments."""
    if os.name != "nt":
        return command
    match = re.match(r'(?i)^(?:"python3(?:\.exe)?"|python3(?:\.exe)?)(?=\s|$)', command)
    if not match:
        return command
    binary = shutil.which("python3.exe")
    aliases = Path(os.environ["LOCALAPPDATA"]) / "Microsoft/WindowsApps"
    if binary and Path(binary).parent != aliases:
        return command
    return subprocess.list2cmdline([sys.executable]) + command[match.end() :]


def check_argv(command):
    """What the runner starts for the operator's check.

    Windows starts a real executable directly. A shell built-in (type, dir), a
    .cmd or .bat shim (npm, npx) or a pipeline only exists inside cmd.exe.
    """
    command = effective_check(command)
    if os.name != "nt":
        return shlex.split(command)
    first = re.match(r'\s*(?:"([^"]+)"|(\S+))', command)
    resolved = shutil.which(first[1] or first[2]) if first else None
    operators = re.search(r"[|&<>]", re.sub(r'"[^"]*"', "", command))
    if resolved and resolved.lower().endswith((".exe", ".com")) and not operators:
        return command
    return f'{os.environ.get("COMSPEC", "cmd.exe")} /d /s /c "{command}"'


CMD_WORDS = {"type", "dir", "echo", "if", "for", "exit", "cd", "set", "call", "copy", "fc", "rem", "ver", "where", "more"}
POWERSHELL = re.compile(r"^\s*if\s*\(|\s-(?:eq|ne|gt|ge|lt|le|like|notlike|match|notmatch|contains)\s"
                        r"|\$[A-Za-z_({]|\b(?:Get|Set|Test|Select|Where|ForEach|Compare|Measure|Write|Out)-[A-Z]\w+")


def check_problem(command, project):
    """Why a proposed check command cannot start on this PC, or an empty string. Asked before the plan is accepted."""
    if os.name != "nt" or not command.strip():
        return ""
    command = effective_check(command)
    first = re.match(r'\s*(?:"([^"]+)"|(\S+))', command)
    word = (first[1] or first[2]) if first else ""
    if shutil.which(word) or re.search(r"[\\/]", word) or (Path(project) / word).exists():
        return ""
    if POWERSHELL.search(command):
        return ("The check command is written in PowerShell, but the harness starts it with cmd.exe. Call a program "
                "directly, for example python -c \"...\", or start the command with powershell -NoProfile -Command \"...\".")
    if word.lower() not in CMD_WORDS:
        return (f"The check command starts with {word}, which is not a program on this PC. "
                "Use a program that is installed, for example python -c \"...\".")
    return ""


def project_tests(project):
    """The test commands this project already has, best first. Found from its own files, never guessed by an agent."""
    root, found = Path(project), []

    def has(name):
        return (root / name).is_file()

    def text(name):
        try:
            return (root / name).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    if has("package.json"):
        try:
            script = (json.loads(text("package.json")).get("scripts") or {}).get("test") or ""
        except ValueError:
            script = ""
        if script and "no test specified" not in script:
            found.append("pnpm test" if has("pnpm-lock.yaml") else "yarn test" if has("yarn.lock") else "npm test")
    folders = [root] + [root / name for name in ("tests", "test") if (root / name).is_dir()]
    if (has("pytest.ini") or has("conftest.py") or "[tool.pytest" in text("pyproject.toml") or "[pytest]" in text("tox.ini")
            or "[tool:pytest]" in text("setup.cfg")
            or any(next(folder.glob(pattern), None) for folder in folders for pattern in ("test_*.py", "*_test.py"))):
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
    if re.search(r"(?m)^test\s*:", text("Makefile")):
        found.append("make test")
    # A command whose program is missing on this PC would fail a correct result.
    return [command for command in found if not check_problem(command, project)]


def check_failure(code, tail, missing):
    """One readable line for a failed check, shown instead of a raw traceback."""
    if missing:
        reason = ("The approved file" + ("s " if len(missing) > 1 else " ") + ", ".join(missing)
                  + (" do" if len(missing) > 1 else " does")
                  + " not exist yet. The worker has not written the work this check measures.")
    elif code == 9009 or "is not recognized as an internal or external command" in tail:
        reason = "The check command was not found on this PC. Edit the check and run it again."
    else:
        reason = tail[:300] or "The command printed no output."
    return f"Check exited with code {code}. {reason}"


class Runs:
    def __init__(self, database, project):
        self.database = Path(database)
        self.project = str(Path(project).resolve())

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.database, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            yield db

    def setup(self, desk=None):
        with self.db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS project_runs (
                id TEXT PRIMARY KEY, project TEXT, task TEXT, lane TEXT, worker TEXT DEFAULT '',
                phase TEXT, plan TEXT DEFAULT '', answer TEXT DEFAULT '', check_cmd TEXT DEFAULT '',
                started REAL, updated REAL, pulse REAL DEFAULT 0, pid INTEGER, cancelled INTEGER DEFAULT 0,
                revision INTEGER DEFAULT 0, error TEXT DEFAULT '', generation TEXT DEFAULT '',
                return_phase TEXT DEFAULT '', gate TEXT DEFAULT '')""")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS project_active ON project_runs(project)
                          WHERE phase IN ('Planning','Discussing','Executing','Checking','Reviewing')""")
            db.execute("""CREATE TABLE IF NOT EXISTS project_messages
                       (seq INTEGER PRIMARY KEY, id TEXT, role TEXT, text TEXT)""")
            if "channel" not in {r["name"] for r in db.execute("PRAGMA table_info(project_messages)")}:
                db.execute("ALTER TABLE project_messages ADD COLUMN channel TEXT DEFAULT ''")
            db.execute("""CREATE TABLE IF NOT EXISTS project_questions
                       (id TEXT PRIMARY KEY, seq INTEGER, lane TEXT, deadline REAL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS project_previews
                       (id TEXT, owner TEXT, text TEXT, PRIMARY KEY(id,owner))""")
            db.execute("""CREATE TABLE IF NOT EXISTS project_sessions
                       (id TEXT, lane TEXT, session TEXT, PRIMARY KEY(id,lane))""")
            db.execute("""CREATE TABLE IF NOT EXISTS project_agents
                       (agent TEXT PRIMARY KEY, id TEXT, owner TEXT, task TEXT, files TEXT,
                        lane TEXT, status TEXT, started REAL, finished REAL, pid INTEGER,
                        run_generation TEXT, report TEXT DEFAULT '')""")
            db.execute("CREATE INDEX IF NOT EXISTS project_agent_run ON project_agents(id,started)")
            db.execute("""CREATE TABLE IF NOT EXISTS project_events
                       (seq INTEGER PRIMARY KEY, id TEXT, stamp REAL, message TEXT)""")
            db.execute(
                "CREATE INDEX IF NOT EXISTS project_event_run ON project_events(id,seq)"
            )
            columns = {r["name"] for r in db.execute("PRAGMA table_info(project_runs)")}
            for column in (
                "spec",
                "approval",
                "recovery",
                "authority",
                "pin",
                "host_pid",
                "steering",
                "plan_file",
                "gate_required",
                "gate_draft",
                "blocker",
                "mode",
                "auto",
            ):
                if column not in columns:
                    db.execute(
                        f"ALTER TABLE project_runs ADD COLUMN {column} TEXT DEFAULT ''"
                    )
            if "round" not in columns:
                db.execute("ALTER TABLE project_runs ADD COLUMN round INTEGER DEFAULT 0")
            # A round is one pass from a plan to its outcome. Messages and agent turns belong to a round.
            known = {r["name"] for r in db.execute("PRAGMA table_info(project_messages)")}
            for column, kind in (("stamp", "REAL DEFAULT 0"), ("round", "INTEGER DEFAULT 0")):
                if column not in known:
                    db.execute(f"ALTER TABLE project_messages ADD COLUMN {column} {kind}")
            db.execute("""CREATE TRIGGER IF NOT EXISTS project_message_round AFTER INSERT ON project_messages
                          BEGIN UPDATE project_messages SET stamp=(julianday('now')-2440587.5)*86400.0,
                          round=COALESCE((SELECT round FROM project_runs WHERE id=NEW.id),0) WHERE seq=NEW.seq; END""")
            db.execute("""CREATE TABLE IF NOT EXISTS project_rounds
                       (id TEXT, round INTEGER, started REAL, finished REAL DEFAULT 0, cause TEXT DEFAULT '',
                        outcome TEXT DEFAULT '', detail TEXT DEFAULT '', PRIMARY KEY(id,round))""")
            db.execute("""CREATE TABLE IF NOT EXISTS project_turns
                       (seq INTEGER PRIMARY KEY, id TEXT, round INTEGER, kind TEXT, lane TEXT, started REAL,
                        finished REAL DEFAULT 0, prompt TEXT, answer TEXT DEFAULT '', outcome TEXT DEFAULT '')""")
            db.execute("CREATE INDEX IF NOT EXISTS project_turn_run ON project_turns(id,seq)")
            # Recover completed plans produced by the old task desk, with their original project binding.
            for name in desk.operator.runs if desk else ():
                rows = db.execute(
                    "SELECT rowid,body FROM activity WHERE identity=? AND kind='task'",
                    (desk.scope(name),),
                ).fetchall()
                for row in rows:
                    old = json.loads(row["body"])
                    if old.get("mode") == "plan" and old.get("answer"):
                        db.execute(
                            """INSERT OR IGNORE INTO project_runs
                            (id,project,task,lane,phase,plan,started,updated) VALUES (?,?,?,?,'Plan ready',?,0,0)""",
                            (
                                f"saved-{row['rowid']}",
                                self.project,
                                old["task"],
                                old["lane"],
                                old["answer"],
                            ),
                        )

    def recover(self, db):
        expired = db.execute("""SELECT q.id FROM project_questions q JOIN project_runs r ON r.id=q.id
                                WHERE r.project=? AND q.deadline<?""", (self.project, time.time())).fetchall()
        for entry in expired:
            db.execute("""INSERT INTO project_messages(id,role,text,channel) VALUES
                          (?, 'Harness', 'The orchestrator reply timed out. You can ask again.', 'chat')""", (entry["id"],))
            db.execute("DELETE FROM project_questions WHERE id=?", (entry["id"],))
        db.execute(
            """UPDATE project_runs SET phase='Interrupted',pid=NULL,host_pid=NULL,steering='',
                      error='Runner heartbeat lost. Inspect project changes before retrying.',generation=''
                      WHERE project=? AND phase IN ('Planning','Discussing','Executing','Checking','Reviewing') AND pulse<?""",
            (self.project, time.time() - 90),
        )
        db.execute("""DELETE FROM project_previews WHERE EXISTS
                      (SELECT 1 FROM project_runs r WHERE r.id=project_previews.id AND r.project=?
                       AND r.generation<>project_previews.owner) AND NOT EXISTS
                      (SELECT 1 FROM project_questions q WHERE q.id=project_previews.id
                       AND 'chat-'||q.seq=project_previews.owner)""", (self.project,))

    def state(self, identifier=None):
        with self.db() as db:
            self.recover(db)
            history = [
                dict(r)
                for r in db.execute(
                    "SELECT id,task,phase FROM project_runs WHERE project=? ORDER BY updated DESC,rowid DESC",
                    (self.project,),
                )
            ]
            selected = identifier or (history[0]["id"] if history else None)
            row = db.execute(
                "SELECT * FROM project_runs WHERE project=? AND id=?",
                (self.project, selected),
            ).fetchone()
            if identifier and not row:
                raise ValueError("This task does not belong to this project.")
            job = dict(row) if row else None
            if job:
                generation = job.pop("generation")
                if job["phase"] == "Check failed" and not job["blocker"]:
                    job["blocker"] = reported_blocker(job["answer"])
                if job["phase"] not in ("Check failed", "Worker blocked", "Plan needs input"):
                    job["blocker"] = ""
                for key in ("spec", "approval", "recovery", "gate_draft"):
                    job[key] = json.loads(job[key]) if job.get(key) else None
                job["gate"] = json.loads(job["gate"]) if job["gate"] else None
                job["effective_check"] = effective_check(job["check_cmd"])
                job["auto"] = json.loads(job["auto"]) if job.get("auto") else {}
                job["round"] = job.get("round") or 0
                job["rounds"] = [dict(r) for r in db.execute(
                    """SELECT round,started,finished,cause,outcome,detail,
                       (SELECT COUNT(*) FROM project_messages m WHERE m.id=r.id AND m.round=r.round) AS messages
                       FROM project_rounds r WHERE id=? ORDER BY round""", (selected,))]
                # A long run keeps every round. The live view carries the newest ones. Older ones load on demand.
                job["first_round"] = max(0, job["round"] - RECENT_ROUNDS + 1) if job["rounds"] else 0
                job["messages"] = [
                    dict(r)
                    for r in db.execute(
                        """SELECT seq,role,text,channel,stamp,round FROM project_messages
                           WHERE id=? AND round>=? ORDER BY seq""",
                        (selected, job["first_round"]),
                    )
                ]
                job["turns"] = [dict(r) for r in db.execute(
                    """SELECT seq,round,kind,lane,started,finished,outcome,length(prompt) AS prompt_size,
                       length(answer) AS answer_size FROM project_turns WHERE id=? AND round>=? ORDER BY seq""",
                    (selected, job["first_round"]))]
                question = db.execute("SELECT seq FROM project_questions WHERE id=?", (selected,)).fetchone()
                job["reply_pending"] = bool(question)
                chat_owner = f"chat-{question['seq']}" if question else None
                job["streams"] = {("chat" if s["owner"] == chat_owner else "turn"): s["text"]
                                  for s in db.execute("SELECT owner,text FROM project_previews WHERE id=? AND owner IN (?,?)",
                                                      (selected, generation, chat_owner)) if s["text"]}
                job["agents"] = [dict(a) for a in db.execute(
                    """SELECT agent,owner,task,files,lane,status,started,finished,pid FROM project_agents
                       WHERE id=? ORDER BY started DESC LIMIT 32""", (selected,)
                )]
                for agent in job["agents"]:
                    agent["files"] = json.loads(agent["files"])
                    if agent["status"] == "Running" and agent["owner"] not in (generation, chat_owner):
                        agent.update(status="Interrupted", pid=None)
                job["worker_starts"] = [dict(r) for r in db.execute(
                    """SELECT stamp,message FROM project_events WHERE id=?
                       AND message LIKE 'Approved plan for execution%' ORDER BY seq""", (selected,)
                )]
                job["events"] = list(
                    reversed(
                        [
                            dict(r)
                            for r in db.execute(
                                "SELECT seq,stamp,message FROM project_events WHERE id=? ORDER BY seq DESC LIMIT 120",
                                (selected,),
                            )
                        ]
                    )
                )
                if (job["error"] or "").startswith("session_id:"):
                    job["error"] = next(
                        (e["message"] for e in reversed(job["events"]) if e["stamp"] >= job["started"]
                         and e["message"].startswith("Tool refused")),
                        "The provider exited without a usable reply. Inspect the last process events.",
                    )
                try:
                    job["task_file"] = write_task_record(self.database.parent, job)
                except Exception as exc:  # One damaged record must not make the task unreadable.
                    job["record_error"] = f"Could not update the readable planning file: {exc}"
        return dict(
            project=self.project,
            workspace=str(self.database.parent),
            capabilities=["ask", "steer", "bind_gate", "prepare_gate", "terminal", "auto"],
            history=history,
            job=job,
            lanes=lanes(),
            workers=lanes(WORKERS),
        )

    def command(self, args):
        action = args.get("action")
        lane = args.get("lane")
        now = time.time()
        token = uuid.uuid4().hex
        identifier = args.get("id")
        with self.db() as db:
            self.recover(db)
            row = db.execute(
                "SELECT * FROM project_runs WHERE project=? AND id=?",
                (self.project, identifier),
            ).fetchone()
            if action == "ask":
                note = args.get("note")
                if not row or not isinstance(note, str) or not 0 < len(note.strip()) <= 6000:
                    raise ValueError("Select a task and enter a message of up to 6000 characters.")
                if db.execute("SELECT 1 FROM project_questions WHERE id=?", (identifier,)).fetchone():
                    raise ValueError("The orchestrator is answering your previous message. You can still inspect status.")
                seq = db.execute(
                    "INSERT INTO project_messages(id,role,text,channel) VALUES (?,'You',?,'chat')",
                    (identifier, note.strip()),
                ).lastrowid
                db.execute("INSERT INTO project_questions VALUES (?,?,?,?)", (identifier, seq, row["lane"], now + 330))
                self.launch("ask", identifier, str(seq))
                return {"id": identifier}
            if action == "steer":
                note = args.get("note")
                if not isinstance(note, str) or not 0 < len(note.strip()) <= 6000:
                    raise ValueError("Enter a correction of up to 6000 characters.")
                if (
                    not row
                    or row["revision"] != args.get("revision")
                    or row["phase"] not in BUSY
                ):
                    raise ValueError(
                        "The turn changed. Review its current state and send your message again."
                    )
                self.open_round(db, identifier, "Your correction: " + note.strip(), now, "Redirected by you")
                if row["mode"]:
                    auto = self._reset_auto_for_operator(row["auto"])
                    db.execute("UPDATE project_runs SET auto=? WHERE id=?", (json.dumps(auto), identifier))
                db.execute(
                    "INSERT INTO project_messages(id,role,text) VALUES (?,'You',?)",
                    (identifier, note.strip()),
                )
                db.execute(
                    "UPDATE project_runs SET steering='replan',cancelled=1,revision=revision+1 WHERE id=?",
                    (identifier,),
                )
                db.execute(
                    "INSERT INTO project_events(id,stamp,message) VALUES (?,?,?)",
                    (
                        identifier,
                        now,
                        "Correction saved · interrupting this turn to replan",
                    ),
                )
                return {"id": identifier}
            if action == "stop":
                if not row or row["phase"] not in BUSY:
                    raise ValueError("This task is no longer running.")
                db.execute(
                    "UPDATE project_runs SET cancelled=1,steering='' WHERE id=?",
                    (identifier,),
                )
                return {"id": identifier}
            if action == "mode":
                if not row:
                    raise ValueError("Select a task first.")
                mode, auto = self.auto_settings(args, row["lane"], row["round"] or 0)
                self.runnable_check(auto)
                if mode:
                    auto["resume"] = True  # Choosing the mode on a stopped task is the order to continue.
                    if row["phase"] in ("Check passed", "Gate DONE"):
                        # Nothing is left to do on a finished task. The mode applies to the next change.
                        auto.update(reached=row["revision"] + 1, verified=True)
                    # The check that measures the goal survives a pause. A planner cannot swap it later.
                    earlier = json.loads(row["auto"] or "{}")
                    if earlier.get("check") and check_problem(earlier["check"], self.project):
                        earlier = {}  # A stored check that cannot start is dropped, not carried on.
                    if not auto["check"]:
                        auto.update(check=earlier.get("check") or (row["check_cmd"] if mode == "goal" else ""),
                                    check_fixed=bool(earlier.get("check_fixed")))
                db.execute("UPDATE project_runs SET mode=?,auto=?,revision=revision+1,updated=? WHERE id=?",
                           (mode, json.dumps(auto) if mode else "", now, identifier))
                db.execute("INSERT INTO project_events(id,stamp,message) VALUES (?,?,?)",
                           (identifier, now, "Mode · " + self.mode_label(mode, auto)))
                return {"id": identifier}
            if action == "autopilot":
                # The unattended controller records what it decided. Only it sends this.
                if not row or args.get("revision") != row["revision"] or not row["mode"]:
                    raise ValueError("The task changed. Review its current state and retry.")
                auto = json.loads(row["auto"] or "{}")
                auto.update(args.get("patch") or {})
                db.execute("UPDATE project_runs SET auto=? WHERE id=?", (json.dumps(auto), identifier))
                if args.get("event"):
                    db.execute("INSERT INTO project_events(id,stamp,message) VALUES (?,?,?)",
                               (identifier, now, args["event"]))
                if args.get("say"):
                    db.execute("INSERT INTO project_messages(id,role,text,channel) VALUES (?,'Harness',?,'auto')",
                               (identifier, args["say"]))
                return {"id": identifier}
            if db.execute(
                "SELECT 1 FROM project_runs WHERE project=? AND phase IN ('Planning','Discussing','Executing','Checking','Reviewing')",
                (self.project,),
            ).fetchone():
                raise ValueError("A task is already running in this project.")
            author = "Harness" if args.get("auto") is True else "You"
            if row and args.get("auto") is True:
                # The unattended controller acts for the operator. Its counters and its reason are stored with the step.
                if args.get("revision") != row["revision"]:
                    raise ValueError("The task changed. Review its current state and retry.")
                auto = json.loads(row["auto"] or "{}")
                auto.update(args.get("patch") or {})
                db.execute("UPDATE project_runs SET auto=? WHERE id=?", (json.dumps(auto), identifier))
                if args.get("event"):
                    db.execute("INSERT INTO project_events(id,stamp,message) VALUES (?,?,?)",
                               (identifier, now, args["event"]))
                if args.get("fresh_sessions"):
                    db.execute("DELETE FROM project_sessions WHERE id=?", (identifier,))
            if action == "plan":
                task = args.get("task", "").strip()
                if not task or len(task) > 12000:
                    raise ValueError("Describe the task in 1–12000 characters.")
                self.require_lane(lane, LANES)
                mode, auto = self.auto_settings(args, lane, 1)
                self.runnable_check(auto)
                identifier = uuid.uuid4().hex
                db.execute(
                    """INSERT INTO project_runs(id,project,task,lane,phase,started,updated,pulse,generation,authority,pin,gate_required,mode,auto)
                              VALUES (?,?,?,?,'Planning',?,?,?,?,?,?,?,?,?)""",
                    (
                        identifier,
                        self.project,
                        task,
                        lane,
                        now,
                        now,
                        now,
                        token,
                        os.environ.get("EHAR_PROJECT_AUTHORITY", ""),
                        os.environ.get("EHAR_PROJECT_PIN", ""),
                        "required" if args.get("require_gate") is True else "",
                        mode,
                        json.dumps(auto) if mode else "",
                    ),
                )
                self.open_round(db, identifier, "Your request", now)
                message = "Plan requested" + (" · " + self.mode_label(mode, auto) if mode else "")
                db.execute(
                    "INSERT INTO project_messages(id,role,text) VALUES (?,'You',?)",
                    (identifier, task),
                )
            else:
                if not row or args.get("revision") != row["revision"]:
                    raise ValueError(
                        "The task changed. Review its current state and retry."
                    )
                if action == "require_gate":
                    if row["approval"]:
                        raise ValueError(
                            "Set the verification requirement before approving the worker."
                        )
                    db.execute(
                        "UPDATE project_runs SET gate_required='required',revision=revision+1,updated=? WHERE id=?",
                        (now, identifier),
                    )
                    db.execute(
                        "INSERT INTO project_events(id,stamp,message) VALUES (?,?,?)",
                        (
                            identifier,
                            now,
                            "Pinned verification required before the worker can start",
                        ),
                    )
                    return {"id": identifier}
                if action == "bind_gate":
                    # The operator may replace an attached gate until a worker is approved against it.
                    if row["approval"]:
                        raise ValueError(
                            "Bind the gate before approving the first implementation."
                        )
                    path, pin = args.get("authority"), args.get("pin")
                    if (
                        not isinstance(path, str)
                        or not Path(path).is_absolute()
                        or not isinstance(pin, str)
                        or len(pin.strip()) != 64
                    ):
                        raise ValueError(
                            "Enter the absolute sealed authority folder and its approved SHA-256 digest."
                        )
                    authority = Path(path).resolve(strict=True)
                    if authority.is_relative_to(
                        self.project
                    ) or self.database.parent.resolve().is_relative_to(self.project):
                        raise ValueError(
                            "Keep the authority and planning workspace outside the editable project."
                        )
                    contract, digest = load_authority(authority, pin.strip().lower())
                    spec = json.loads(row["spec"]) if row["spec"] else {}
                    if set(spec.get("files", [])) - set(
                        contract.bindings["candidate_files"]
                    ):
                        raise ValueError(
                            "The plan includes files outside this authority. Revise its file scope first."
                        )
                    db.execute(
                        "UPDATE project_runs SET authority=?,pin=?,gate_required='required',updated=?,revision=revision+1 WHERE id=?",
                        (str(authority), digest, now, identifier),
                    )
                    db.execute(
                        "INSERT INTO project_events(id,stamp,message) VALUES (?,?,?)",
                        (
                            identifier,
                            now,
                            "Pinned verification gate attached · " + ("automatic mode · " if args.get("auto") is True else "") + str(authority),
                        ),
                    )
                    return {"id": identifier}
                if action == "switch":
                    self.require_lane(lane, LANES)
                    db.execute(
                        "UPDATE project_runs SET lane=?,updated=?,revision=revision+1 WHERE id=?",
                        (lane, now, identifier),
                    )
                    db.execute(
                        "INSERT INTO project_events(id,stamp,message) VALUES (?,?,?)",
                        (identifier, now, "Orchestrator changed to " + LANES[lane][2]),
                    )
                    return {"id": identifier}
                if action in ("revise", "discuss", "prepare_gate", "resolve"):
                    self.require_lane(row["lane"], LANES)
                    note = args.get("note", "").strip()
                    if action == "resolve":
                        blocker = row["blocker"] or reported_blocker(row["answer"])
                        if row["phase"] not in ("Worker blocked", "Check failed", "Plan needs input") or not blocker:
                            raise ValueError("There is no recorded implementation blocker for this task.")
                        note = (
                            "Investigate this blocker using read-only evidence within the permitted folders. "
                            "Distinguish the operator's requirements from assumptions introduced by the earlier plan. "
                            "When the named samples are illustrative, look for a working example in other permitted references. "
                            "Verify the prerequisite before proposing implementation again. Preserve the user's "
                            "constraints, file scope, and gate. If you need a reference or decision from the operator, "
                            "return needs_input with one concrete request.\nBlocker: " + blocker[:2400]
                        )
                    if action == "prepare_gate":
                        if not row["spec"] or row["authority"] or row["approval"]:
                            raise ValueError(
                                "Prepare verification for a scoped plan before attaching a gate or starting a worker."
                            )
                        note = "Prepare the verification gate for the current plan. Return the project checks and remaining human review for approval."
                    if not note or len(note) > 6000:
                        raise ValueError("Enter the change you want in the plan.")
                    if action in ("revise", "resolve") and not (args.get("auto") is True and args.get("same_round")):
                        cause = args.get("cause") if args.get("auto") is True else ""
                        self.open_round(db, identifier, cause or (
                            "You asked the planner to fix the plan" if action == "resolve" else "Your message: " + note), now)
                    if action in ("revise", "resolve") and args.get("auto") is not True and row["mode"]:
                        auto = self._reset_auto_for_operator(row["auto"])
                        db.execute("UPDATE project_runs SET auto=? WHERE id=?", (json.dumps(auto), identifier))
                    db.execute(
                        "INSERT INTO project_messages(id,role,text) VALUES (?,?,?)",
                        (identifier, author, note),
                    )
                    db.execute(
                        "UPDATE project_runs SET phase=?,return_phase=? WHERE id=?",
                        (
                            "Planning" if action in ("revise", "resolve") else "Discussing",
                            row["phase"],
                            identifier,
                        ),
                    )
                    message = (
                        "Plan revision requested"
                        if action in ("revise", "resolve")
                        else "Message to the orchestrator"
                    )
                elif action == "execute":
                    retry = row["phase"] == "Check failed" and bool(row["approval"])
                    permit = []
                    if args.get("allow") is True:
                        # The builder asked for a program outside the plan. Allowing it repeats the build with it.
                        settings = json.loads(row["auto"] or "{}")
                        permit = settings.get("asked_programs") or []
                        if row["phase"] != "Worker blocked" or not permit or not row["approval"]:
                            raise ValueError("No program is waiting for your permission.")
                        settings["allowed_programs"] = sorted({*(settings.get("allowed_programs") or []), *permit})
                        settings["asked_programs"] = []
                        db.execute("UPDATE project_runs SET auto=? WHERE id=?", (json.dumps(settings), identifier))
                        retry = True
                    if (row["phase"] != "Plan ready" and not retry) or not row["plan"]:
                        raise ValueError(
                            "Request a fresh plan revision before starting another implementation."
                        )
                    if (
                        row["gate_required"]
                        or (json.loads(row["spec"] or "{}")).get("requires_gate")
                    ) and not row["authority"]:
                        raise ValueError(
                            "This plan requires a pinned gate. Attach its sealed authority and approved digest before starting the worker."
                        )
                    worker = args.get("worker")
                    self.require_lane(worker, WORKERS)
                    check = self.check_text(args)
                    approval = dict(
                        task_id=identifier,
                        revision=row["revision"],
                        authority=row["authority"],
                        pin=row["pin"],
                        plan=row["plan"],
                        spec=json.loads(row["spec"]) if row["spec"] else None,
                        project=self.project,
                        worker=worker,
                        check=check,
                        approved_at=now,
                        **({"approved_by": "automatic mode"} if author == "Harness" else {}),
                    )
                    if not row["spec"]:
                        raise ValueError(
                            "This older plan needs a file scope. Use Revise plan or /revise before execution."
                        )
                    db.execute(
                        "UPDATE project_runs SET phase='Executing',worker=?,check_cmd=?,answer='',approval=?,recovery='',gate='',blocker='' WHERE id=?",
                        (worker, check, json.dumps(approval), identifier),
                    )
                    reason = ("Automatic mode" if author == "Harness" else "You allowed " + ", ".join(permit) if permit
                              else "Retry after failed check" if retry else "Reviewed plan")
                    message = (f"Approved plan for execution · {reason} · revision {row['revision']} · "
                               f"{WORKERS[worker][0]} · {', '.join(approval['spec']['files']) or 'no editable files'}")
                elif action == "check":
                    # A task with an attached gate can be verified again without a command.
                    if not row["answer"]:
                        raise ValueError(
                            "Run check needs a finished worker turn. Approve the plan and let the worker finish first."
                        )
                    if not self.check_text(args) and not row["authority"]:
                        raise ValueError(
                            "Enter a check command first. This task has no attached gate to verify instead."
                        )
                    db.execute(
                        "UPDATE project_runs SET phase='Checking',check_cmd=?,gate='',recovery='' WHERE id=?",
                        (self.check_text(args), identifier),
                    )
                    message = "Project check requested" if self.check_text(args) else "Gate verification requested"
                else:
                    raise ValueError("Unknown project action.")
                db.execute(
                    """UPDATE project_runs SET started=?,updated=?,pulse=?,generation=?,pid=NULL,
                    cancelled=0,steering='',error='',revision=revision+1 WHERE id=?""",
                    (now, now, now, token, identifier),
                )
            db.execute(
                "INSERT INTO project_events(id,stamp,message) VALUES (?,?,?)",
                (identifier, now, message),
            )
            # The runner reads only after this transaction commits. A failed spawn rolls back the claim.
            self.launch("run", identifier, token)
        return {"id": identifier}

    @staticmethod
    def open_round(db, identifier, cause, now, outcome=None):
        """Close the running round with what it reached and start the next one."""
        row = db.execute("SELECT round,phase,error,blocker FROM project_runs WHERE id=?", (identifier,)).fetchone()
        current = row["round"] or 0
        db.execute("UPDATE project_rounds SET finished=?,outcome=?,detail=? WHERE id=? AND round=? AND finished=0",
                   (now, outcome or row["phase"], (row["blocker"] or row["error"] or "")[:600], identifier, current))
        db.execute("UPDATE project_runs SET round=? WHERE id=?", (current + 1, identifier))
        db.execute("INSERT OR REPLACE INTO project_rounds(id,round,started,cause) VALUES (?,?,?,?)",
                   (identifier, current + 1, now, " ".join(cause.split())[:300]))

    @staticmethod
    def _reset_auto_for_operator(raw_auto):
        """A manual revision or steering message starts a fresh unattended budget and unlocks a planner-set check."""
        auto = json.loads(raw_auto or "{}")
        auto.update(attempts=0, repeats=0, signature="", halted=None, reached=None,
                    asks=0, asked="", retries=0, pending_retry=None, wait_until=0)
        if not auto.get("check_fixed"):
            auto["check"] = ""
        return auto

    def auto_settings(self, args, lane, round_number):
        """Validate the unattended mode an operator chose. Returns the mode and its stored settings."""
        mode = args.get("mode") or ""
        if mode not in MODES:
            raise ValueError("Choose step by step, automatic or goal mode.")
        if not mode:
            return "", {}
        worker = args.get("worker") or ("neon-worker" if lane == "neon" else lane)
        self.require_lane(worker, WORKERS)
        rounds = args.get("max_rounds", 8 if mode == "goal" else 1)
        if type(rounds) is not int or not 1 <= rounds <= 200:
            raise ValueError("Choose between 1 and 200 rounds.")
        check = self.check_text({"check": args.get("goal_check") or ""})
        return mode, dict(worker=worker, max_rounds=rounds if mode == "goal" else 1, from_round=round_number,
                          check=check, check_fixed=bool(check))

    def runnable_check(self, auto):
        """Refuse a check of the operator's own that is not a command. A request typed there would stall the task."""
        problem = check_problem(auto.get("check") or "", self.project)
        if problem:
            raise ValueError(problem + " If this text is your request and not a check command, type it as the request: "
                             "/goal N followed by the request, or the message box in the browser.")

    @staticmethod
    def mode_label(mode, auto):
        if mode == "goal":
            return f"goal mode · up to {auto['max_rounds']} rounds until the check passes"
        return "automatic mode · one pass without approvals" if mode == "auto" else "step by step · you approve each step"

    def round_detail(self, identifier, number):
        """Messages and agent turns of one earlier round."""
        with self.db() as db:
            if not db.execute("SELECT 1 FROM project_runs WHERE project=? AND id=?", (self.project, identifier)).fetchone():
                raise ValueError("This task does not belong to this project.")
            return dict(
                messages=[dict(r) for r in db.execute(
                    "SELECT seq,role,text,channel,stamp,round FROM project_messages WHERE id=? AND round=? ORDER BY seq",
                    (identifier, number))],
                turns=[dict(r) for r in db.execute(
                    """SELECT seq,round,kind,lane,started,finished,outcome,length(prompt) AS prompt_size,
                       length(answer) AS answer_size FROM project_turns WHERE id=? AND round=? ORDER BY seq""",
                    (identifier, number))])

    def turn_text(self, identifier, seq):
        """What the harness sent to an agent in one turn, and what came back."""
        with self.db() as db:
            row = db.execute("""SELECT t.seq,t.kind,t.lane,t.prompt,t.answer,t.outcome FROM project_turns t
                                JOIN project_runs r ON r.id=t.id WHERE r.project=? AND t.id=? AND t.seq=?""",
                             (self.project, identifier, seq)).fetchone()
        if not row:
            raise ValueError("This turn is not recorded.")
        return dict(row)

    def launch(self, mode, identifier, token):
        subprocess.Popen(
            [sys.executable, str(RUNNER), mode, str(self.database), self.project, identifier, token],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            start_new_session=os.name != "nt",
        )

    @staticmethod
    def check_text(args):
        value = args.get("check", "")
        if not isinstance(value, str) or len(value) > 8000 or "\n" in value.strip():
            raise ValueError("The check command must be one line of at most 8000 characters. "
                             "A longer check belongs in a script file that the command runs.")
        return value.strip()

    @staticmethod
    def require_lane(key, catalog):
        if key not in catalog or not shutil.which(catalog[key][1]):
            raise ValueError("Choose an installed model CLI.")

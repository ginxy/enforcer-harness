"""Own exactly one provider/check process and publish its lifecycle for both clients."""

import json
import os
import queue
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "vendor/lih/src")]
from lih.process import stop
from lih import enforcer
from eh import ticker
from eh.project_runs import Runs, check_argv, check_failure, check_problem, effective_check, project_tests, reported_blocker
from lih.project import safe_path
from eh.session_files import read_binding
from eh import project_gate
from eh.task_desk import LANES, WORKERS
from eh.policy import Policy, fits, program_key
from eh.sessions import SessionError, open_session
from eh.snapshot import Snapshot, SnapshotError
from eh import memory, memdb, consultant, model_pass, reviewer
from eh.mcp_entry import Entry, load_sealed
from eh.drafts import fingerprint

PLAN_FORMAT = """Return a JSON object describing the proposed Enforcer project. Include:
goal (string), steps (ordered array of nonempty strings), files (array of exact project-relative
file paths strictly inside Editable project that the worker may create or change — never absolute
paths outside the project or ".."; if a step reads or updates an external file via a project script
or program, list only the project-relative script/test files in files and list the executable in
programs), obligations (array of measurable acceptance criteria),
check (single-line executable command of at most 8000 characters with no newlines that the operator
can inspect and run independently; put multi-line verification into a script file listed in files
and run that script from check; use an empty string if no suitable command exists),
memory (up to five short single-line instructions for the worker),
programs (array of the programs the worker must start to do the work, each as its path or name; empty when none).
The worker can run only look-only shell commands, the check and the programs listed in programs. A step that starts
any other program cannot be carried out, so list every program a step needs, including one the operator asked to run.
The harness starts the check itself in the project folder: a program directly, anything else through cmd.exe on
Windows. It is never PowerShell, so write the check as a program call such as python -c "..." and not as PowerShell.
The check measures what the request asks and nothing more: do not demand exact bytes, a checksum, a line-ending
style or an encoding the request does not name. The editing tools write LF line endings, so accept LF and CRLF.
Include requires_gate (boolean, true when the operator requires sealed Enforcer verification)
and setup (array of outstanding project-specific prerequisites before implementation, empty when ready).
Use read-only tools to verify any reference or capability on which the implementation depends.
Treat examples supplied for orientation as examples. Preserve the operator's actual read and write constraints.
If a required prerequisite cannot be established, return {"needs_input":"the missing evidence or decision and a specific question"}
instead of sending a worker to rediscover the same blocker.
While you work, tell the operator in short plain sentences what you are finding and why you choose this approach.
Then end your answer with the JSON object in a ```json fenced block, with nothing after it."""

SESSION = """You work in your own CLI session with your own tools. Enforcer Harness answers every permission request.
{limits} A refused tool call is final: do not look for another way to do the same thing.
Do not use your own plan-approval step. The operator approves plans in Enforcer Harness.
Read the project folder and what the task names. The program files of Enforcer Harness itself and the records of other tasks are not part of your task: do not study them.
The eh connector answers questions about the project at a small cost. Its tool is call, with an intent and a payload:
project.search with a payload field query lists the files and lines a question lands on, project.outline with a payload
field file gives a file's structure without its body, project.map lists the most connected files, project.memory with a
payload field query returns what earlier tasks recorded. Use them before you open a large file or read around."""
READ_LIMITS = (
    "In this turn no file may change and only look-only shell commands run "
    "(no python/node/script interpreters, no command chaining, and no multiline commands). "
    "Use your file reading and search tools to inspect files."
)
PLAN_START = re.compile(r'```json|\{\s*"(?:goal|needs_input|eh_gate)"')


FILE_LINK = re.compile(r"\[([^\]\n]+)\]\(file://[^)\s]*\)")


def spoken(text):
    """The part of a reply meant for reading: everything before the structured plan, file links as plain names."""
    match = PLAN_START.search(text)
    return FILE_LINK.sub(r"\1", text[:match.start()] if match else text).rstrip()


def structured(answer):
    """The JSON object in a planner reply, also when prose or a code fence surrounds it."""
    for fenced in reversed(re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", answer, re.S)):
        try:
            if isinstance(json.loads(fenced), dict):
                return fenced
        except ValueError:
            pass
    body = answer.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        json.loads(body)
        return body
    except ValueError:
        pass
    start, end = body.find("{"), body.rfind("}")
    if 0 <= start < end:
        try:
            if isinstance(json.loads(body[start:end + 1]), dict):
                return body[start:end + 1]
        except ValueError:
            pass
    return body


def standing_notes(store):
    """The operator's memory lines that every agent session starts with."""
    try:
        lines = memory.Keeper(store.database.parent / "memory.sqlite3").startup(budget=2800)["lines"]
    except Exception:  # A damaged memory store must not stop a turn.
        return ""
    if not lines:
        return ""
    return ("Standing notes from the operator, valid for every task in this project:\n"
            + "\n".join("- " + line for line in lines) + "\n")


LESSON = re.compile(r"^\s*(?:[-*]\s*)?LESSON:\s*(.+)$", re.M)
LESSONS = ("\nIf you learned a fact about this project that a later agent must know and cannot see at once in the "
           "files, end your reply with up to three lines that each start with 'LESSON: '. One fact per line: a trap, "
           "a convention, where something lives, why an approach failed. Not what you did in this task. No line when "
           "there is nothing of that kind.")


def memory_lines(job, query, reader):
    """Lines from the project memory that match this turn. Empty when nothing matches or the node is down."""
    found = memdb.recall(job.store.project, query, skip_task=job.id)
    if found["lines"]:
        job.event(f"Memory · {len(found['lines'])} recalled line(s) given to the {reader} · {found['mode']}")
    elif found["mode"] == "down":
        job.event(f"Memory · the memory node does not answer · the {reader} starts without recalled lines")
    return memdb.block(found)


def keep_lessons(job, row, answer, who):
    """Store the LESSON lines of a reply. The harness writes them; the agent only names them."""
    kept = 0
    for text in LESSON.findall(answer or "")[:3]:
        text = text.strip()
        if 15 <= len(text) <= 400:
            try:
                memdb.put(job.store.project, "lesson", text, who=who, task=job.id, confidence=0.6,
                          files=(row.get("spec") or {}).get("files") or [], source="task " + job.id)
                kept += 1
            except Exception:
                pass
    if kept:
        job.event(f"Memory · {kept} lesson(s) from the {who} stored for this project")


def record_run(job, phase, detail=""):
    """One memory per task: what was asked, how it was planned and how it ended. Later tasks recall it."""
    try:
        row = job.store.state(job.id)["job"]
        spec = row.get("spec") or {}
        asked = [m["text"] for m in row.get("messages", []) if m.get("role") in ("Operator", "You")][-3:]
        rounds = [f"round {r['round']}: {r['outcome']}" + (" · " + r["detail"][:200] if r.get("detail") else "")
                  for r in row.get("rounds", []) if r.get("finished")][-6:]
        body = "\n".join(part for part in (
            "Result: " + phase + (" · " + detail[:600] if detail else ""),
            "Goal: " + str(spec.get("goal") or ""),
            "Files: " + ", ".join(spec.get("files") or []),
            "Check: " + str(row.get("check_cmd") or "none")[:300],
            "Operator said: " + " | ".join(text[:300] for text in asked) if asked else "",
            "Rounds: " + " | ".join(rounds) if rounds else "",
            "Builder report: " + str(row.get("answer") or "")[-900:] if row.get("answer") else "",
        ) if part.split(": ", 1)[-1].strip())
        result = "passed" if phase in ("Check passed", "Gate DONE", "Worker finished") else "failed"
        out = memdb.put(job.store.project, "run", row["task"], body, who="harness", task=job.id, result=result,
                        files=spec.get("files") or [], confidence=0.8, identifier="run-" + job.id,
                        source="task " + job.id)
        job.event("Memory · this task's record " + ("stored" if out["stored"] else "waits for the memory node")
                  + " · " + result)
    except Exception as exc:  # Memory never stops a turn.
        job.event("Memory · the task record could not be written · " + str(exc)[:200])


def asked_text(row, store=None):
    """What the operator asked for: the task and every later non-chat message of theirs across all rounds."""
    if store is not None and row.get("id"):
        with store.db() as db:
            later = [
                r["text"] for r in db.execute(
                    "SELECT text FROM project_messages WHERE id=? AND role IN ('Operator','You') "
                    "AND channel NOT IN ('chat','auto') ORDER BY seq",
                    (row["id"],),
                )
            ]
    else:
        later = [
            m["text"] for m in row.get("messages") or []
            if m.get("role") in ("Operator", "You") and m.get("channel") not in ("chat", "auto")
        ]
    return "\n\n".join(dict.fromkeys([row["task"], *later]))


NOT_DONE = re.compile(r"^\s*(?:[-*]\s*)?STEP NOT DONE:\s*(.+)$", re.M)


def grant_programs(job, row, spec):
    """Which programs the builder may start in this build, and why. Every decision is written to the log.

    Step by step, your approval of the plan approves the programs it lists. Unattended, the planner listing a
    program is one voice and the decision model is the second: both must agree that the plan needs it.
    """
    mode, auto = row.get("mode") or "", row.get("auto") or {}
    yours = {program_key(p) for p in auto.get("allowed_programs") or []}
    decided = dict(auto.get("program_decisions") or {})
    stamp = fingerprint({"plan": row["plan"]})[:10]
    granted = []
    for program in [*(spec.get("programs") or []), *(auto.get("allowed_programs") or [])]:
        key = program_key(program)
        if not key or key in granted:
            continue
        if key in yours or not mode:
            granted.append(key)
            job.event(f"Program approved · {key} · " + ("you allowed it" if key in yours else "you approved the plan that lists it"))
            continue
        if key + "@" + stamp not in decided:
            allowed, _, reason = fits(program, asked_text(row, job.store), row["plan"])
            decided[key + "@" + stamp] = [allowed, reason]
        allowed, reason = decided[key + "@" + stamp]
        if allowed:
            granted.append(key)
        job.event(f"Program {'approved' if allowed else 'refused'} · {key} · the planner lists it · {reason}")
    if decided != (auto.get("program_decisions") or {}):
        job.remember_auto(program_decisions=decided)
    return granted


def operator_env():
    """The environment the operator started with. The harness import path is ours, not the project's."""
    env = dict(os.environ)
    if "EHAR_USER_PYTHONPATH" in env:
        original = env.pop("EHAR_USER_PYTHONPATH")
        if original:
            env["PYTHONPATH"] = original
        else:
            env.pop("PYTHONPATH", None)
    return env


def plan_fields(answer, project):
    try:
        spec = json.loads(structured(answer))
    except ValueError as exc:
        raise ValueError(
            "The planner answered in prose instead of a structured plan. Its reply is saved in the "
            "conversation. Use /revise to request the plan."
        ) from exc
    if (
        not isinstance(spec, dict)
        or not isinstance(spec.get("goal"), str)
        or not spec["goal"].strip()
    ):
        raise ValueError("Planner returned no project goal. Ask for a revised plan.")
    for field in ("steps", "files", "obligations", "memory"):
        if not isinstance(spec.get(field), list) or not all(
            isinstance(x, str) and x.strip() for x in spec[field]
        ):
            raise ValueError(
                "Planner returned an invalid " + field + " field. Request a revision."
            )
    if not spec["steps"] or not spec["obligations"]:
        raise ValueError("A plan needs implementation steps and acceptance criteria.")
    if not isinstance(spec.get("requires_gate", False), bool):
        raise ValueError("The plan must specify a boolean verification requirement.")
    setup = spec.get("setup", [])
    if not isinstance(setup, list) or not all(
        isinstance(item, str) and item.strip() for item in setup
    ):
        raise ValueError("The plan must list outstanding setup as text items.")
    problems = []
    root = Path(project).resolve()
    normalized_files, bad_files = [], []
    for raw_f in spec["files"]:
        cleaned = raw_f.strip().strip("`\"'")
        if not cleaned or ".." in Path(cleaned).parts:
            bad_files.append(raw_f)
            continue
        target = Path(cleaned).resolve() if Path(cleaned).is_absolute() else (root / cleaned).resolve()
        if target.is_relative_to(root) and target != root:
            rel = target.relative_to(root).as_posix()
            if rel not in normalized_files:
                normalized_files.append(rel)
        else:
            bad_files.append(raw_f)
    if bad_files:
        problems.append(
            f"The proposed file lies outside the project ({root}): {', '.join(bad_files)}. "
            "Only project-relative paths inside the editable project may appear in files; "
            "if a project script or program touches an external path, list the project script "
            "in files and the program in programs."
        )
    else:
        spec["files"] = normalized_files
    programs = spec.get("programs", [])
    if not isinstance(programs, list) or not all(isinstance(p, str) and program_key(p) for p in programs) or len(programs) > 12:
        problems.append("The plan must list the programs the worker starts as up to twelve text items.")
    else:
        spec["programs"] = programs
    try:
        spec["check"] = Runs.check_text(spec)
    except ValueError as exc:
        problems.append(str(exc))
    try:
        memory.inject(spec["memory"], budget=2800)
    except ValueError as exc:
        problems.append(str(exc))
    if problems:
        raise ValueError(
            problems[0] if len(problems) == 1
            else "Fix all of these problems in your plan:\n- " + "\n- ".join(problems)
        )
    return spec


def format_plan(spec):
    return "\n".join(
        [
            spec["goal"],
            "",
            *[f"{i}. {step}" for i, step in enumerate(spec["steps"], 1)],
            "",
            "Files: " + (", ".join(spec["files"]) or "None"),
            *(["Programs the builder may start: " + ", ".join(spec["programs"])] if spec.get("programs") else []),
            "Acceptance:",
            *["- " + s for s in spec["obligations"]],
            *(
                ["Outstanding setup:", *["- " + s for s in spec["setup"]]]
                if spec.get("setup")
                else []
            ),
            *(["Sealed gate: required before the worker starts."] if spec.get("requires_gate") else []),
            "Check: " + (spec["check"] or "Choose a command before execution."),
        ]
    )


def clean(text):
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", str(text))


def decode_event(raw):
    """Return public assistant text, tool activity and final output. Skip private reasoning."""
    try:
        packet = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return None, None
    if not isinstance(packet, dict):
        return None, None
    kind = packet.get("event") or packet.get("type")
    if kind == "result":
        result = packet.get("result")
        if isinstance(result, dict):
            if result.get("status") != "SUCCESS":
                raise ValueError("Provider reported " + str(result.get("status")))
            result = result.get("response")
        if packet.get("is_error"):
            raise ValueError(clean(result)[:1200])
        return None, result
    if kind in ("init", "system", "thread.started", "turn.started"):
        return (
            "Provider session started"
            if kind != "system" or packet.get("subtype") == "init"
            else None
        ), None
    if kind == "step_update":
        step = packet.get("step_update", {})
        if step.get("state") == "ACTIVE" and step.get("step_type") not in (
            "thinking",
            "user_input",
            "agent_response",
        ):
            return "Tool activity · " + str(step.get("step_type")), None
    if kind == "assistant":
        blocks = packet.get("message", {}).get("content", [])
        if isinstance(blocks, list):
            tools = [str(b.get("name")) for b in blocks if b.get("type") == "tool_use"]
            if tools:
                return "Tool · " + ", ".join(tools), None
            parts = [
                b["text"] for b in blocks if b.get("type") == "text" and b.get("text")
            ]
            if parts:
                answer = "\n".join(parts)
                # Tool arguments may contain an entire file. The transport reports the
                # validated operation and its target once it knows what will run.
                if answer.lstrip().startswith(("{", "```")):
                    return None, answer
                return "Assistant · " + " ".join(parts)[:300], answer
    if kind in ("item.started", "item.completed"):
        item = packet.get("item", {})
        if item.get("type") == "agent_message":
            return "Assistant response received", item.get("text")
        if item.get("type") not in ("reasoning", "agent_message"):
            return f"{kind} · {item.get('type')}", None
    if kind in ("error", "turn.failed"):
        raise ValueError(clean(packet.get("message") or packet.get("error"))[:1200])
    return None, None


def public_delta(packet):
    if packet.get("event") == "step_update":
        step = packet.get("step_update", {})
        if step.get("step_type") == "agent_response" and step.get("state") == "ACTIVE":
            return step.get("text_delta", "")
    if packet.get("type") == "assistant" and "timestamp_ms" in packet:
        return "".join(b.get("text", "") for b in packet.get("message", {}).get("content", [])
                       if isinstance(b, dict) and b.get("type") == "text")
    if packet.get("type") == "stream_event":
        event = packet.get("event", {})
        if event.get("type") == "content_block_delta" and event.get("delta", {}).get("type") == "text_delta":
            return event["delta"].get("text", "")
    return None


def answer_question(store, identifier, seq):
    """Answer from a snapshot. Only the primary runner owns the job lifecycle and tools."""
    with store.db() as db:
        row = db.execute("""SELECT r.*, q.lane AS reply_lane FROM project_runs r
                            JOIN project_questions q ON q.id=r.id
                            WHERE r.project=? AND r.id=? AND q.seq=?""",
                         (store.project, identifier, seq)).fetchone()
        if not row:
            return
        conversation = db.execute("""SELECT role,text FROM project_messages WHERE id=? AND seq<=?
                                     ORDER BY seq DESC LIMIT 8""", (identifier, seq)).fetchall()
        events = db.execute("""SELECT stamp,message FROM project_events WHERE id=? AND stamp>=?
                               ORDER BY seq DESC LIMIT 14""", (identifier, row["started"])).fetchall()
        agents = db.execute("""SELECT task,lane,status,files FROM project_agents WHERE id=? AND run_generation=?
                               ORDER BY started DESC LIMIT 12""", (identifier,row["generation"])).fetchall()
    lane = row["reply_lane"]
    role = "Harness"
    try:
        snapshot = dict(
            phase=row["phase"], worker=row["worker"], approved=bool(row["approval"]),
            attached_gate=bool(row["authority"]), error=row["error"], task=row["task"][:1800],
            blocker=(row["blocker"] or reported_blocker(row["answer"]))
            if row["phase"] in ("Worker blocked", "Check failed", "Plan needs input") else "",
            plan=row["plan"][:2500], gate=(json.loads(row["gate"]) or {}).get("phase") if row["gate"] else None,
            events=[dict(e) for e in reversed(events)], heartbeat=row["pulse"], snapshot_time=time.time(),
            recent_conversation=[{"role": m["role"], "text": m["text"][:600]} for m in reversed(conversation[1:])],
            delegated_agents=[dict(a) for a in agents],
        )
        prompt = (
            "You are the selected Enforcer Harness project orchestrator replying to a concurrent chat. "
            "Answer the operator's message directly in plain text using the recorded snapshot. "
            "This chat may run read-only agents for requested research and summarize their reports while the primary turn continues. "
            "Use /steer only if the operator wants to interrupt and replan. Use /status for instant progress. "
            "Use the snapshot for status. Do not claim changes, delivery to the worker, or work beyond the recorded evidence.\n"
            + json.dumps(snapshot, ensure_ascii=False) + "\nOperator message:\n" + conversation[0]["text"]
        )
        turn = Turn(store, identifier, f"chat-{seq}", question=seq)
        turn.run_generation = row["generation"]
        turn.streaming = True
        answer = turn.orchestrate(lane, SESSION.format(limits=READ_LIMITS) + "\n" + prompt)
        role = LANES[lane][0]
    except Exception as exc:
        reason = "The provider timed out." if isinstance(exc, subprocess.TimeoutExpired) else str(exc)
        answer = "The orchestrator could not reply. " + reason + " You can ask again or use /status."
    with store.db() as db:
        claimed = db.execute("DELETE FROM project_questions WHERE id=? AND seq=?", (identifier, seq))
        if claimed.rowcount:
            db.execute("INSERT INTO project_messages(id,role,text,channel) VALUES (?,?,?,'chat')",
                       (identifier, role, answer))
        db.execute("DELETE FROM project_previews WHERE id=? AND owner=?", (identifier, f"chat-{seq}"))


class Turn:
    def __init__(self, store, identifier, generation, *, agent=None, question=None):
        self.store, self.id, self.generation = store, identifier, generation
        self.agent, self.question = agent, question
        self.run_generation = generation
        self.streaming = False
        self.last_issue = ""
        self.follow = None  # The shorter prompt for a session that already holds the earlier turns.
        self.kind = "plan"  # What this agent turn is for, shown with its stored prompt and answer.
        self.sent = ""

    def update(self, **fields):
        with self.store.db() as db:
            if self.question is not None:
                if not db.execute("SELECT 1 FROM project_questions WHERE id=? AND seq=? AND deadline>?",
                                  (self.id, self.question, time.time())).fetchone():
                    raise InterruptedError("The chat request expired.")
            else:
                row = db.execute(
                    "SELECT cancelled,generation FROM project_runs WHERE id=?", (self.id,)
                ).fetchone()
                if not row or row["generation"] != self.generation or row["cancelled"]:
                    raise InterruptedError("Stopped by operator; inspect any files already edited.")
            if self.agent:
                if "pid" in fields:
                    db.execute("UPDATE project_agents SET pid=? WHERE agent=?", (fields["pid"], self.agent))
                return
            if self.question is not None:
                return
            fields.update(pulse=time.time())
            sql = ", ".join(k + "=?" for k in fields)
            db.execute(
                f"UPDATE project_runs SET {sql} WHERE id=?", (*fields.values(), self.id)
            )

    def bump(self):
        """A new revision: an approval must name what the operator is looking at now."""
        with self.store.db() as db:
            db.execute("UPDATE project_runs SET revision=revision+1 WHERE id=? AND generation=?",
                       (self.id, self.generation))

    def event(self, text):
        if text.startswith("Tool refused · "):
            self.last_issue = text
        if self.agent:
            if not text.startswith(("Hermes tool", "Tool refused")):
                return
            text = "Agent " + self.agent[:6] + " · " + text
        elif self.question is not None and not text.startswith("Agent "):
            return
        with self.store.db() as db:
            db.execute(
                "INSERT INTO project_events(id,stamp,message) VALUES (?,?,?)",
                (self.id, time.time(), clean(text)[:3000]),
            )

    def message(self, role, text):
        with self.store.db() as db:
            db.execute(
                "INSERT INTO project_messages(id,role,text) VALUES (?,?,?)",
                (self.id, role, clean(text)),
            )

    def preview(self, value):
        with self.store.db() as db:
            db.execute("INSERT OR REPLACE INTO project_previews(id,owner,text) VALUES (?,?,?)",
                       (self.id, self.generation, clean(value)[-60000:]))

    def process(self, argv, stdin=None, *, check=False, hermes=False, cwd=None, env=None):
        proc = subprocess.Popen(
            argv,
            cwd=cwd or self.store.project,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            start_new_session=os.name != "nt",
        )
        stream = queue.Queue()

        def read(pipe, channel):
            try:
                for line in pipe:
                    stream.put((channel, line.rstrip()))
            finally:
                pipe.close()
                stream.put((channel, None))

        def feed():
            try:
                if stdin:
                    proc.stdin.write(stdin)
            except (BrokenPipeError, OSError):
                pass
            finally:
                try:
                    proc.stdin.close()
                except OSError:
                    pass

        try:
            pid_field = "host_pid" if hermes else "pid"
            self.update(**{pid_field: proc.pid})
            self.event(
                f"Started {Path(argv[0]).name if isinstance(argv, list) else 'project check'} · PID {proc.pid}"
            )
            for channel, pipe in (("out", proc.stdout), ("err", proc.stderr)):
                threading.Thread(target=read, args=(pipe, channel), daemon=True).start()
            threading.Thread(target=feed, daemon=True).start()
            done = 0
            pulse = 0
            answer = ""
            partial = ""
            last_publish = 0
            tail = ""
            while done < 2 or proc.poll() is None:
                if time.monotonic() - pulse > 0.5:
                    self.update()
                    pulse = time.monotonic()
                try:
                    channel, line = stream.get(timeout=0.2)
                except queue.Empty:
                    continue
                if line is None:
                    done += 1
                elif hermes and channel == "out":
                    answer += line + "\n"
                elif check:
                    self.event(line)
                    if line.strip():
                        self.check_tail = clean(line).strip()
                elif channel == "err":
                    detail = clean(line)[-700:]
                    if detail and not detail.startswith("session_id:"):
                        tail = detail
                        self.event(detail)
                else:
                    try:
                        packet = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(packet, dict):
                        continue
                    delta = public_delta(packet)
                    if delta is not None:
                        if self.streaming and delta:
                            partial += delta
                            if time.monotonic() - last_publish >= 0.3:
                                if self.visible_reply(partial):
                                    self.preview(partial)
                                last_publish = time.monotonic()
                        continue
                    event, value = decode_event(packet)
                    if event:
                        self.event(event)
                    if isinstance(value, str) and value.strip():
                        answer = clean(value)
                        if self.streaming and self.visible_reply(answer):
                            self.preview(answer)
            self.event(f"Process {proc.pid} exited with code {proc.returncode}")
            self.update(**{pid_field: None})
            if not check and (proc.returncode or not answer):
                raise ValueError(
                    self.last_issue
                    or tail
                    or (
                        clean(answer)[-700:]
                        if answer
                        else f"Provider exited {proc.returncode} without a final reply."
                    )
                )
            return proc.returncode if check else answer
        finally:
            if proc.poll() is None:
                stop(proc)

    @staticmethod
    def visible_reply(value):
        head = value.lstrip().removeprefix("```json").removeprefix("```").lstrip()
        if head.startswith("{") and (len(head) < 24 or re.match(r'^\{\s*"eh_(?:tool|parallel)"', head)):
            return False
        return bool(head) and "<think" not in head.lower()

    def verify_authority(self, row):
        directory = (
            self.store.database.parent / "project-jobs" / self.id / self.generation
        )
        directory.mkdir(parents=True, exist_ok=True)
        state = directory / "gate-state"
        config = enforcer.init(
            Path(row["authority"]),
            row["pin"],
            Path(self.store.project),
            state,
            self.generation,
        )
        ticker.open_run(state, self.generation)
        log = directory / "implementation.jsonl"
        log.write_text(
            enforcer.canonical(enforcer.completion(config)) + "\n", encoding="utf-8"
        )
        self.event("LiH is checking the candidate against the pinned authority")
        result = enforcer.tick(state, log)
        if result["phase"] == "RECEIPT_PENDING":
            result = enforcer.tick(state, log)
        receipt = state / "receipt.json"
        decision = next(
            (
                j["result"]["decision"]
                for j in result["jobs"]
                if (j["result"] or {}).get("decision")
            ),
            None,
        )
        record = dict(
            phase=result["phase"],
            decision=decision,
            receipt=str(receipt) if receipt.exists() else None,
            authority=row["authority"],
            pin=row["pin"],
            jobs=result["jobs"],
        )
        if decision:
            life = directory / "life.jsonl"
            life.write_text(
                json.dumps(
                    dict(id="evidence", type="claim", claim="done", path=decision)
                )
                + "\n"
            )
            record["job_life"] = ticker.tick(state, life)["life_phase"]
        self.update(gate=json.dumps(record))
        return "Gate " + result["phase"]

    def orchestrate(self, lane, prompt, writing=False, files=None, authorization=None):
        """Run one agent turn and keep what was sent and what came back, so a long run stays readable."""
        kind = "chat" if self.question is not None else "build" if writing else self.kind
        self.sent = prompt
        with self.store.db() as db:
            found = db.execute("SELECT round FROM project_runs WHERE id=?", (self.id,)).fetchone()
            seq = db.execute(
                "INSERT INTO project_turns(id,round,kind,lane,started,prompt) VALUES (?,?,?,?,?,?)",
                (self.id, (found["round"] if found else 0) or 0, kind, lane, time.time(), clean(prompt)[:200000]),
            ).lastrowid
        answer, outcome = "", ""
        try:
            answer = self._orchestrate(lane, prompt, writing, files, authorization)
            return answer
        except BaseException as exc:
            outcome = clean(exc)[:1200] or type(exc).__name__
            raise
        finally:
            with self.store.db() as db:
                db.execute("UPDATE project_turns SET finished=?,prompt=?,answer=?,outcome=? WHERE seq=?",
                           (time.time(), clean(self.sent)[:200000], clean(answer)[:200000], outcome, seq))

    @contextmanager
    def _keep_pulse(self):
        """Keep the runner heartbeat fresh during long local operations (reviewer, program grants, git snapshots)."""
        stop_pulse = threading.Event()

        def beat():
            while not stop_pulse.wait(15.0):
                if self.question is not None or self.agent:
                    continue
                try:
                    with self.store.db() as db:
                        db.execute(
                            "UPDATE project_runs SET pulse=? WHERE id=? AND generation=? AND cancelled=0",
                            (time.time(), self.id, self.generation),
                        )
                except Exception:
                    pass

        thread = threading.Thread(target=beat, daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop_pulse.set()
            thread.join(timeout=1.0)

    def second_voice(self, what, lane, first, second):
        """Ask the independent reviewer what a plan or a report leaves out. A reviewer that cannot answer stops nothing."""
        chosen = reviewer.pick(lane)
        if not chosen:
            self.event("Reviewer · not asked · no model program is available for it")
            return []
        name = (LANES | WORKERS)[chosen][0]
        self.event(f"Reviewer · {name} compares the " + ("plan with your request" if what == "plan" else "builder's report with the plan"))
        try:
            with self._keep_pulse():
                gaps = (reviewer.plan_gaps if what == "plan" else reviewer.report_gaps)(chosen, first, second)
        except InterruptedError:
            raise
        except Exception as exc:
            self.event(f"Reviewer · {name} could not be asked, so nothing was compared · " + str(exc)[:300])
            return []
        self.event(f"Reviewer · {name} · " + ("nothing is left out" if not gaps else
                                               f"{len(gaps)} point(s) left out: " + " | ".join(gaps)[:900]))
        if gaps:
            self.message("Harness", ("The reviewer (" + name + ") found that the plan leaves out: " if what == "plan" else
                                     "The reviewer (" + name + ") found plan steps the builder did not carry out: ")
                         + " | ".join(gaps)[:1500])
        return gaps

    def remember_auto(self, **changes):
        with self.store.db() as db:
            row = db.execute("SELECT auto FROM project_runs WHERE id=?", (self.id,)).fetchone()
            auto = json.loads(row["auto"] or "{}")
            auto.update(changes)
            db.execute("UPDATE project_runs SET auto=? WHERE id=?", (json.dumps(auto), self.id))

    def _orchestrate(self, lane, prompt, writing=False, files=None, authorization=None):
        """One turn in the provider's own CLI session. Returns the agent's whole answer.

        The session streams to both clients. Every tool request is judged by the turn's policy,
        and afterwards every file change outside the approved list is undone.
        """
        name, cli, model = (LANES | WORKERS)[lane]
        follow, self.follow = self.follow, None
        workspace = self.store.database.parent.resolve()
        project = Path(self.store.project).resolve()
        chat = self.question is not None
        records = workspace / "project-jobs" / self.id / str(self.generation) / ("session-" + lane)
        with self.store.db() as db:
            row = db.execute("SELECT check_cmd FROM project_runs WHERE id=?", (self.id,)).fetchone()
            saved = None if chat else db.execute(
                "SELECT session FROM project_sessions WHERE id=? AND lane=?", (self.id, lane)).fetchone()
        try:
            servers = json.loads(os.environ.get("EHAR_MCP") or "{}")
        except ValueError:
            servers = {}
        allowed = sorted(Path(f).resolve().relative_to(project).as_posix() for f in files or ()) if writing else []
        self.refused, self.grant_log = [], ""
        grant = None
        if writing:
            job = self.store.state(self.id)["job"]
            records.mkdir(parents=True, exist_ok=True)
            self.grant_log = str(records / "grants.jsonl")
            grant = dict(mode=job.get("mode") or "", task=asked_text(job, self.store), plan=job.get("plan") or "", log=self.grant_log)
        policy = Policy(project, "write" if writing else "read", allowed,
                        effective_check(row["check_cmd"]) if writing and row and row["check_cmd"] else "", servers,
                        programs=getattr(self, "programs", ()) if writing else (), grant=grant)
        # A concurrent chat shares the folder with the running turn, so it must not undo that turn's work.
        snapshot = record = None
        if not chat:
            snapshot = Snapshot(project, workspace / "snapshots")
            try:
                with self._keep_pulse():
                    record = snapshot.take()
            except (SnapshotError, OSError, subprocess.SubprocessError) as exc:
                raise ValueError("The project could not be recorded before the turn, so the agent was not started. "
                                 + str(exc)) from exc
        spoken_text, published, beat = [""], [0.0], [0.0]

        def emit(kind, text):
            if kind == "text":
                spoken_text[0] += text
                if time.monotonic() - published[0] >= 0.15:
                    self.preview(spoken(spoken_text[0]))
                    published[0] = time.monotonic()
            elif kind == "tool":
                self.event("Tool · " + text)
            elif kind == "refused":
                self.event("Tool refused · " + text)
                self.refused.append(text)
            elif kind == "pid":
                self.update(pid=int(text))

        def tick():
            if time.monotonic() - beat[0] > 0.5:
                self.update()
                beat[0] = time.monotonic()

        self.preview("")
        resume = saved["session"] if saved else ""
        try:
            for attempt in (resume, ""):
                session = open_session(cli, model, project, policy, emit, tick, records, resume=attempt, servers=servers)
                self.event(f"{name} · {'continuing its session' if attempt else 'new session'} · "
                           + ("may change " + (", ".join(allowed) or "no files") if writing else "read-only"))
                try:
                    answer = session.run(prompt, follow)
                    if follow and getattr(session, "resumed", False):
                        self.sent = follow
                    break
                except SessionError as exc:
                    if not attempt or spoken_text[0].strip():
                        raise ValueError(str(exc)) from exc
                    self.event("The earlier session could not be continued · starting a new one")
        finally:
            if snapshot:
                with self._keep_pulse():
                    self.undo_unapproved(snapshot, record, allowed, records)
        self.preview(spoken(answer))
        if session.session_id and not chat:
            with self.store.db() as db:
                db.execute("INSERT OR REPLACE INTO project_sessions(id,lane,session) VALUES (?,?,?)",
                           (self.id, lane, session.session_id))
        if not answer.strip():
            raise ValueError(self.last_issue or f"{name} finished without a reply.")
        return FILE_LINK.sub(r"\1", clean(answer))

    def program_notes(self):
        """Publish what the policy decided about programs during the turn. Returns the ones the operator is asked about."""
        asked = []
        try:
            log = getattr(self, "grant_log", "")
            lines = Path(log).read_text(encoding="utf-8").splitlines() if log else []
        except OSError:
            lines = []
        for raw in lines:
            try:
                note = json.loads(raw)
            except ValueError:
                continue
            if note.get("outcome") == "asked":
                if note["program"] not in asked:
                    asked.append(note["program"])
            else:
                self.event(f"Program {note.get('outcome')} during the build · {note.get('program')} · {note.get('reason')}")
        return asked

    def refusal_summary(self):
        """Say in the conversation what was refused in the build and why. A refusal must not hide in the log."""
        seen = list(dict.fromkeys(getattr(self, "refused", [])))
        if seen:
            self.message("Harness", f"The harness refused {len(seen)} action(s) of the builder in this build:\n"
                         + "\n".join("- " + text[:420] for text in seen[:8])
                         + (f"\n- and {len(seen) - 8} more, see the activity log" if len(seen) > 8 else ""))

    def undo_unapproved(self, snapshot, record, allowed, records):
        """Second line of defence: whatever changed outside the approved files is put back."""
        try:
            permitted = {name.lower() for name in allowed}
            outside = [(status, name) for status, name in snapshot.changed(record) if name.lower() not in permitted]
            if outside:
                keep = records / "undone"
                for name in snapshot.undo(record, outside, keep):
                    self.event(f"Undone · {name} changed outside the approved files · the agent's version is kept in {keep}")
        except (SnapshotError, OSError, subprocess.SubprocessError) as exc:
            self.event("Tool refused · file changes could not be compared after the turn · " + str(exc))
            raise ValueError("File changes could not be compared after the turn. Inspect the project before continuing. "
                             + str(exc)) from exc

    def run(self):
        row = self.store.state(self.id)["job"]
        phase = row["phase"]
        lane = row["lane"]
        try:
            if phase in ("Planning", "Discussing"):
                # Project commands, especially gate preparation, have their own conversation.
                row["messages"] = [m for m in row["messages"] if m.get("channel") not in ("chat", "auto")]
                # A long run would otherwise resend every earlier round. Old rounds shrink to one line each.
                ledger = [f"Round {r['round']} · started: {r['cause']} · ended: {r['outcome']}"
                          + (" · " + r["detail"][:300] if r["detail"] else "")
                          for r in row.get("rounds", []) if r["finished"]]
                kept = [m for m in row["messages"] if row.get("round", 0) <= 2 or m.get("round", 0) >= row["round"] - 1]
                history = (("Earlier rounds in short:\n" + "\n".join(ledger[-40:]) + "\n") if len(kept) < len(row["messages"]) or len(ledger) > 2 else "") + "\n".join(
                    f"{m['role']}: {m['text'][:6000]}" for m in kept
                )
                mode, auto = row.get("mode") or "", row.get("auto") or {}
                locked = auto.get("check") or ""
                unattended = ""
                if mode:
                    unattended = (
                        f"This task runs unattended in {'goal' if mode == 'goal' else 'automatic'} mode. No operator reads along. "
                        "Messages from Harness come from the unattended controller that acts for the operator. "
                        "An assumption may fill in a detail the request leaves open, and it is stated as a plan step. "
                        "An assumption never removes, weakens or postpones something the request asks for. A requested "
                        "step that looks hard or needs a program stays in the plan as a step, with the program in "
                        "programs: the harness decides whether it may start, and a step that then cannot be carried out "
                        "is reported by the builder, not dropped by you. An independent reviewer compares your plan "
                        "with the request before the build starts and sends back a plan that leaves something out. "
                        "Return needs_input only when no safe assumption exists. "
                        + ("The harness builds, runs the check itself and sends you the evidence again until the check "
                           "passes. The plan must name a check command that exits with 0 only when the goal is reached. "
                           "Reach the goal by changing the work, never by weakening the check or the tests it runs. "
                           if mode == "goal" else "")
                        + (f"The check command is fixed for this run and stays exactly: {locked}\n" if locked else "\n")
                    )
                own_tests = [] if locked else project_tests(self.store.project)
                if own_tests:
                    unattended += (
                        "The harness found this project's own test command"
                        + ("s: " if len(own_tests) > 1 else ": ") + " | ".join(own_tests) + "\n"
                        "Use it as the check when the task changes code these tests cover, and let the plan add or extend "
                        "tests there for the new behaviour. Write a check of your own only when these tests cannot "
                        "measure the task, and then say why in a plan step.\n")
                    self.event("Project tests found · " + " | ".join(own_tests) + " · offered to the planner as the check")
                goal = (
                    PLAN_FORMAT
                    if phase == "Planning"
                    else "Answer questions about this project in plain text. When the operator asks to change the plan, "
                    "explain the change briefly and end with the entire revised plan in this format. "
                    + PLAN_FORMAT
                )
                head = (
                    f"You are the Enforcer Harness project orchestrator. {goal}\n"
                    + SESSION.format(limits=READ_LIMITS) + "\n"
                    + unattended
                    + standing_notes(self.store)
                )
                if standing_notes(self.store):
                    self.event("Memory · standing notes given to the planner")
                asked = [m["text"] for m in row["messages"] if m.get("role") in ("Operator", "You")][-1:]
                head += memory_lines(self, row["task"] + " " + " ".join(asked)[:300], "planner")
                recent = "\n".join(f"{m['role']}: {m['text'][:2500]}" for m in row["messages"][-6:])
                prompt = (
                    head +
                    f"Editable project: {self.store.project}\nPlanning records: {self.store.database.parent}\n"
                    f"Prior phase: {row['return_phase'] or 'New task'}. "
                    f"Worker approval: {'recorded' if row['approval'] else 'pending'}. "
                    f"Sealed gate required: {bool(row.get('gate_required') or (row['spec'] or {}).get('requires_gate'))}. "
                    f"Verified authority: {row['authority'] or 'none attached'}.\n"
                    "For setup questions, explain which prerequisites are missing, which can be drafted, "
                    "and which decision the operator must make. Only report a setup action as complete when recorded.\n"
                    f"Task: {row['task']}\nCurrent plan: {row['plan']}\nWorker report: {row['answer']}\n"
                    f"Project conversation:\n{history}"
                )
                if not row["plan"]:
                    # Only a first planning turn gets the map. A continued session already knows the project.
                    found = memory.orientation(self.store.project, row["task"])
                    if found:
                        prompt += "\n" + found
                        self.event(f"lean-ctx · {found.count(chr(10)) - 1} matching place(s) given to the planner")
                base = len(prompt)
                if row["authority"]:
                    contract, _ = enforcer.load_authority(
                        Path(row["authority"]), row["pin"]
                    )
                    prompt += (
                        "\nThe controller just verified the attached authority and pin. "
                        "Treat earlier claims about a missing gate as historical. The harness enforces the seal, the "
                        "approval and the file scope itself: do not write the pin, the authority path, approvals or "
                        "account names into the goal, steps or acceptance criteria. Write short steps about the work only. "
                        "When the operator asks to change a file that already exists, plan an edit of that file in place. "
                        "Independent research can run in parallel. Approved implementation may delegate disjoint file scopes.\nPinned rules and allowed candidate files:\n"
                        + json.dumps(
                            [
                                contract.contract["rules"],
                                contract.bindings["candidate_files"],
                            ]
                        )
                    )
                elif phase == "Discussing" and row["spec"] and not row["approval"]:
                    prompt += "\n" + project_gate.FORMAT
                # A continued session already holds the earlier turns. It gets the state and the newest messages.
                follow = (
                    head
                    + f"Worker approval: {'recorded' if row['approval'] else 'pending'}. "
                    f"Verified authority: {row['authority'] or 'none attached'}.\n"
                    f"Current plan: {row['plan']}\nWorker report: {row['answer']}\n"
                    f"Newest project messages:\n{recent}" + prompt[base:]
                )
                self.follow = follow
                gate_request = bool(
                    phase == "Discussing" and row["messages"] and row["messages"][-1]["text"].startswith(
                        "Prepare the verification gate for the current plan. Return the project checks"))
                self.kind = "plan" if phase == "Planning" else "sealed rules" if gate_request else "answer"
                answer = self.orchestrate(lane, prompt).strip()
                draft = None
                if gate_request and row["spec"] and not row["authority"] and not row["approval"] \
                        and not self.store.database.parent.resolve().is_relative_to(Path(self.store.project)):
                    # A proposal the harness cannot seal goes back to the planner, like a plan it cannot accept.
                    for attempt in range(3):
                        try:
                            proposal = json.loads(structured(answer))
                            if not isinstance(proposal, dict) or "eh_gate" not in proposal:
                                raise ValueError("The reply held no eh_gate object.")
                            draft = project_gate.prepare_gate(
                                self.store.database.parent.resolve() / "project-jobs" / self.id / self.generation,
                                row["spec"], proposal["eh_gate"])
                            break
                        except ValueError as exc:
                            if attempt == 2:
                                break
                            self.event("Sealed rules sent back to the planner · " + str(exc))
                            self.kind = "correction"
                            self.follow = correction = (
                                "Enforcer Harness could not accept your verification proposal: " + str(exc) + "\n"
                                "Return only the corrected proposal as one JSON object in a ```json fenced block.\n"
                                + project_gate.FORMAT + "\nFiles of the plan: " + json.dumps(row["spec"]["files"]))
                            answer = self.orchestrate(lane, correction + "\nYour proposal was:\n" + answer[-8000:]).strip()
                response_body = structured(answer)
                revised = phase == "Discussing" and response_body.startswith("{")
                payload = None
                if phase == "Planning" or revised:
                    try:
                        payload = json.loads(response_body)
                    except ValueError:
                        pass
                if revised and not (isinstance(payload, dict)
                                    and any(k in payload for k in ("goal", "needs_input", "eh_gate"))):
                    # A JSON-looking chat answer that is not a plan stays a chat answer.
                    revised, payload = False, None
                if isinstance(payload, dict) and isinstance(payload.get("needs_input"), str) and payload["needs_input"].strip():
                    answer = payload["needs_input"].strip()
                    if phase == "Planning":
                        self.update(blocker=answer, approval="")
                        self.event("Planning needs input · " + answer)
                        phase = "Plan needs input"
                    else:
                        phase = row["return_phase"]
                elif isinstance(payload, dict) and "eh_gate" in payload and phase == "Discussing":
                    if not row["spec"] or row["authority"] or row["approval"]:
                        raise ValueError(
                            "Verification setup requires an unapproved plan without a bound authority."
                        )
                    workspace = self.store.database.parent.resolve()
                    if workspace.is_relative_to(Path(self.store.project)):
                        raise ValueError(
                            "Choose a planning workspace outside the editable project before preparing a gate."
                        )
                    self.event(
                        "Preparing sealed verification files in the planning workspace"
                    )
                    draft = draft or project_gate.prepare_gate(
                        workspace / "project-jobs" / self.id / self.generation,
                        row["spec"],
                        payload["eh_gate"],
                    )
                    self.update(
                        gate_draft=json.dumps(draft), gate_required="required", error=""
                    )
                    self.bump()
                    phase = "Plan ready"
                    answer = (
                        "Verification prepared · review before attaching\n"
                        + json.dumps(draft, indent=2, ensure_ascii=False)
                        + "\nUse /gate attach or Review and attach gate in Project setup. Worker approval is a separate action."
                    )
                    self.event("Verification prepared · waiting for operator review")
                elif (
                    phase == "Discussing"
                    and row["messages"]
                    and row["messages"][-1]["text"].startswith(
                        "Prepare the verification gate for the current plan. Return the project checks"
                    )
                ):
                    raise ValueError(
                        "No verification files were produced. The orchestrator must return a structured gate proposal. Use /gate prepare to retry."
                    )
                elif phase == "Planning" or revised:
                    said = ""
                    structural_tries = 0
                    reviewer_tries = 0
                    while True:
                        from_reviewer = False
                        try:
                            spec = plan_fields(answer, Path(self.store.project))
                            if locked and spec["check"] != locked:
                                self.event("Check command kept · it is fixed for this unattended run")
                                spec["check"] = locked
                            post_problems = []
                            if spec["check"] != locked:
                                problem = check_problem(spec["check"], self.store.project)
                                if problem:
                                    # A check that cannot start would fail a correct result. It goes back before any build.
                                    post_problems.append(problem)
                            if mode == "goal" and not spec["check"] and not row["authority"] and not (
                                    row.get("gate_required") or spec.get("requires_gate")):
                                post_problems.append(
                                    "Goal mode repeats the work until a check passes. Name one check command "
                                    "in the check field that exits with 0 only when the goal is reached."
                                )
                            if row["authority"] and set(spec["files"]) - set(contract.bindings["candidate_files"]):
                                post_problems.append(
                                    "The plan lists files outside the sealed rules of this task. Allowed: "
                                    + ", ".join(contract.bindings["candidate_files"])
                                )
                            if post_problems:
                                raise ValueError(
                                    post_problems[0] if len(post_problems) == 1
                                    else "Fix all of these problems in your plan:\n- " + "\n- ".join(post_problems)
                                )
                            gaps = self.second_voice("plan", lane, asked_text(row, self.store), format_plan(spec)) if mode else []
                            if gaps:
                                from_reviewer = True
                                raise ValueError(
                                    "An independent reviewer compared the plan with the operator's request. The plan "
                                    "leaves out or weakens: " + " | ".join(gaps) + "\nPut each of these back as a plan "
                                    "step that is carried out. A step that needs a program lists it in programs. Do not "
                                    "replace a requested step by an assumption that it cannot be done.")
                            break
                        except ValueError as exc:
                            # Keep what the planner said. A long investigation must not vanish with the failed turn.
                            if spoken(answer) and spoken(answer) != said:
                                said = spoken(answer)
                                self.message(LANES[lane][0], said)
                            if from_reviewer:
                                reviewer_tries += 1
                                exhausted = reviewer_tries >= 2
                            else:
                                structural_tries += 1
                                exhausted = structural_tries >= 3
                            if exhausted:
                                raise ValueError("The planner did not deliver a usable plan after three tries. "
                                                 "Last problem: " + str(exc)) from exc
                            self.event("Plan sent back to the planner · " + str(exc))
                            self.kind = "correction"
                            self.follow = correction = (
                                "Enforcer Harness could not accept your plan: " + str(exc) + "\n"
                                "Tell the operator in one short sentence what you correct. Then end with the whole "
                                "corrected plan as one JSON object in a ```json fenced block, in the same format as before.")
                            answer = self.orchestrate(lane, correction + "\nYour plan was:\n" + answer[-12000:]).strip()
                    explanation = spoken(answer)
                    if explanation:
                        self.message(LANES[lane][0], explanation)
                    answer = format_plan(spec)
                    directory = (
                        self.store.database.parent
                        / "project-jobs"
                        / self.id
                        / self.generation
                    )
                    directory.mkdir(parents=True, exist_ok=True)
                    plan_file = directory / "proposed-plan.json"
                    plan_file.write_text(
                        json.dumps(spec, indent=2, ensure_ascii=False), encoding="utf-8"
                    )
                    self.update(
                        plan=answer,
                        plan_file=str(plan_file),
                        spec=json.dumps(spec),
                        check_cmd=spec["check"],
                        approval="",
                        answer="",
                        gate="",
                        gate_draft=json.dumps(row["gate_draft"]) if row["authority"] and row["gate_draft"] else "",
                        recovery="",
                        blocker="",
                        **({"gate_required": "required"} if spec.get("requires_gate") else {}),
                    )
                    self.bump()
                    if mode == "goal" and spec["check"] and not locked:
                        # Later rounds are measured by the same command. A planner cannot make a failing check easier.
                        self.remember_auto(check=spec["check"])
                    phase = "Plan ready"
                else:
                    phase = row["return_phase"]
                self.message(LANES[lane][0], answer)
            else:
                if phase == "Executing":
                    approval = row["approval"]
                    spec = row["spec"]
                    if not approval or not spec or not approval.get("approved_at"):
                        raise ValueError(
                            "Missing recorded operator approval for this plan."
                        )
                    expected = dict(
                        project=self.store.project,
                        plan=row["plan"],
                        spec=spec,
                        worker=row["worker"],
                        check=row["check_cmd"],
                    )
                    if any(approval.get(k) != value for k, value in expected.items()):
                        raise ValueError(
                            "The current worker request differs from the operator approval."
                        )
                    if "task_id" in approval and (
                        approval["task_id"] != self.id
                        or approval.get("revision") != row["revision"] - 1
                        or approval.get("authority") != row["authority"]
                        or approval.get("pin") != row["pin"]
                    ):
                        raise ValueError(
                            "The task, revision or authority differs from the operator approval."
                        )
                    if (
                        row.get("gate_required") or spec.get("requires_gate")
                    ) and not row["authority"]:
                        raise ValueError(
                            "Attach the required sealed authority before starting the worker."
                        )
                    scope = {
                        (Path(self.store.project) / f).resolve() for f in spec["files"]
                    }
                    if any(
                        not path.is_relative_to(self.store.project) for path in scope
                    ):
                        raise ValueError(
                            "An approved file resolves outside the project."
                        )
                    with self._keep_pulse():
                        self.programs = grant_programs(self, row, spec)
                    authorization = dict(
                        task_id=self.id,
                        project=self.store.project,
                        worker=row["worker"],
                        approved_at=approval["approved_at"],
                        editable_files=spec["files"],
                        plan_approved=True,
                        gate_attached=False,
                    )
                    if row["authority"]:
                        if not row["pin"]:
                            raise ValueError(
                                "The attached authority needs an approved manifest digest."
                            )
                        contract, digest = enforcer.load_authority(
                            Path(row["authority"]), row["pin"]
                        )
                        if set(spec["files"]) - set(
                            contract.bindings["candidate_files"]
                        ):
                            raise ValueError(
                                "Approved files exceed the pinned authority"
                            )
                        authorization.update(
                            gate_attached=True,
                            authority=row["authority"],
                            verified_pin=digest,
                        )
                    handoff_record = dict(
                        execution_authorization=authorization, **approval
                    )
                    draft = row.get("gate_draft")
                    if draft and row["authority"] and draft["pin"] == row["pin"]:
                        handoff_record["human_review_at_planning"] = draft["manual"]
                    directory = (
                        self.store.database.parent
                        / "project-jobs"
                        / self.id
                        / self.generation
                    )
                    directory.mkdir(parents=True, exist_ok=True)
                    approved = directory / "approved-plan.json"
                    approved_text = json.dumps(handoff_record, indent=2)
                    approved.write_text(approved_text, encoding="utf-8")
                    handoff = dict(
                        phase=phase,
                        obligations=spec.get("obligations") or [row["task"]],
                        evidence_path=str(approved),
                        next_job="implement",
                        digest=fingerprint(handoff_record),
                    )
                    if not memory.accept_handoff(handoff, phase)["started"]:
                        raise ValueError("Incomplete worker handoff")
                    entry = Entry(
                        *load_sealed(),
                        readers={"project-plan": lambda _: memory.recall(approved)},
                    )
                    packet = entry.call("project.plan")
                    if not packet["ok"]:
                        raise ValueError(
                            "The sealed project plan route refused the handoff."
                        )
                    # lean-ctx can terminate its stdout with a newline. Compare to the
                    # approval held in memory, independently of the file we just read.
                    recalled = packet["result"]
                    if recalled not in (approved_text, approved_text + "\n"):
                        raise ValueError(
                            "Worker start blocked: the plan returned by project.plan "
                            "differs from the approved handover."
                        )
                    self.event(
                        "Handover integrity verified · MCP project.plan returned the approved worker instructions"
                    )
                    self.event(
                        "Worker authorized · operator approved "
                        + ", ".join(spec["files"])
                        + (
                            " · attached gate verified " + digest
                            if row["authority"]
                            else ""
                        )
                    )
                    prompt = (
                        SESSION.format(limits="Only the listed files can be written. Any other change is refused and "
                                       "undone. Shell commands are limited to look-only ones, the approved check"
                                       + (": " + effective_check(row["check_cmd"]) if row["check_cmd"] else "")
                                       + (", and approved programs (" + ", ".join(self.programs) + ") started alone"
                                          if self.programs else "")
                                       + ". Helper agents you start work under the same limits.") + "\n"
                        + standing_notes(self.store)
                        + memory_lines(self, row["task"] + " " + str(spec.get("goal") or "") + " "
                                   + " ".join(spec.get("files") or []), "builder") +
                        "Implement this operator-approved plan in the current project. Use your editing tools. "
                        "The controller checked the stored operator approval for this task and worker. "
                        "The following execution record is current. It grants edits only to the listed files.\n"
                        + json.dumps(authorization, ensure_ascii=False)
                        + (
                            "\nThe operator has attached the sealed gate and approved this implementation. "
                            "The controller verified its manifest and file scope. Any requests in the earlier "
                            "plan, task file or human review to attach this gate and approve this plan are fulfilled."
                            if row["authority"]
                            else ""
                        )
                        + ("\nThis task runs unattended. No operator reads along, so do not ask questions. "
                           "Never change the check or the tests it runs to make them pass."
                           if row.get("mode") else "")
                        + "\nHonor all other requirements, including pre-write evidence and separate human checks. "
                        "Preserve unrelated work. If implementation cannot be submitted for verification, start "
                        "your final reply with 'WORKER BLOCKED: ' and the specific reason on the same line, even "
                        "if some files were written. Then report evidence, files changed and remaining work. "
                        "Otherwise report what is ready for independent verification. The harness runs the check "
                        "itself after your turn. You do not have to run it, and a refused check run is not a blocker."
                        + (" Programs approved for this build: " + ", ".join(self.programs) + ". Start each one alone, "
                           "not chained with other commands." if self.programs else "")
                        + " For every plan step you could not carry out, for any reason, add a line that starts with "
                        "'STEP NOT DONE: ' and names the step and the reason. The task does not count as finished "
                        "while such a line exists, so never leave a step out silently."
                        + LESSONS + "\n"
                        f"Task: {row['task']}\nApproved plan and supporting record:\n{recalled}"
                    )
                    answer = self.orchestrate(
                        row["worker"],
                        prompt,
                        writing=True,
                        files=scope,
                        authorization=authorization,
                    ).strip()
                    self.message("Worker · " + WORKERS[row["worker"]][0], answer)
                    keep_lessons(self, row, answer, "builder")
                    asked = self.program_notes()
                    self.refusal_summary()
                    blocker = reported_blocker(answer)
                    if asked and not blocker:
                        # Step by step: a program outside the plan is your decision, not the builder's.
                        self.remember_auto(asked_programs=asked)
                        blocker = ("The builder asked to start " + ", ".join(asked) + ", which the approved plan does not "
                                   "list. /allow permits it and continues the build. Any other text changes the plan.")
                    if row["authority"] and not blocker:
                        missing = [name for name in contract.bindings["candidate_files"]
                                   if not safe_path(Path(self.store.project), name).is_file()]
                        if missing:
                            blocker = "Missing files required by the attached gate: " + ", ".join(missing)
                    if blocker:
                        self.event("Worker blocked · " + blocker)
                        self.event("Automatic verification skipped · resolve the implementation blocker first")
                        self.update(answer=answer, blocker=blocker, phase="Worker blocked",
                                    updated=time.time(), pid=None, host_pid=None, generation="")
                        record_run(self, "Worker blocked", blocker)
                        return
                    self.update(answer=answer)
                ran_worker = phase == "Executing"
                phase = "Worker finished"
                report = self.store.state(self.id)["job"]["answer"] or ""
                skipped = NOT_DONE.findall(report)
                if ran_worker and row.get("mode") and report and row["plan"]:
                    # Unattended, the builder is not the only one who says whether every step was carried out.
                    skipped += [gap for gap in self.second_voice("report", row["lane"], row["plan"], report)
                                if gap not in skipped]
                check_error = ""
                if row["check_cmd"]:
                    self.update(phase="Checking", pid=None)
                    check = effective_check(row["check_cmd"])
                    self.event("Independent project check · " + check)
                    self.check_tail = ""
                    try:
                        code = self.process(check_argv(row["check_cmd"]), check=True, env=operator_env())
                    except OSError as exc:
                        # The command could not start. That is a failed check, not a broken turn.
                        code, self.check_tail = 9009, str(exc)
                        self.event("The check command could not start · " + str(exc))
                    phase = "Check passed" if code == 0 else "Check failed"
                    if code:
                        missing = [name for name in (row["spec"] or {}).get("files", [])
                                   if not (Path(self.store.project) / name).is_file()]
                        check_error = check_failure(code, self.check_tail, missing)
                        self.event(check_error)
                        self.update(error=check_error)
                if skipped:
                    # A passing check does not cover a step the builder left out, and a failing check still keeps those gaps.
                    summary = ("Not finished · " + ("the check passed, but " if phase == "Check passed" else "")
                               + f"{len(skipped)} plan step(s) are not done: " + " | ".join(skipped)[:900])
                    self.event(summary)
                    self.message("Harness", summary)
                    combined = (check_error + "\n" + summary) if phase == "Check failed" and check_error else summary
                    self.update(error=combined)
                    self.check_tail = combined
                    phase = "Check failed"
                if row["authority"] and phase != "Check failed":
                    self.update(phase="Reviewing")
                    code = self.process(
                        [
                            sys.executable,
                            str(Path(__file__).resolve()),
                            "gate",
                            str(self.store.database),
                            self.store.project,
                            self.id,
                            self.generation,
                        ],
                        check=True,
                    )
                    gate = self.store.state(self.id)["job"]["gate"]
                    if code or not gate:
                        raise ValueError(
                            "LiH verification could not finish. Inspect the verification process output."
                        )
                    phase = "Gate " + gate["phase"]
                if phase in ("Check failed", "Gate BLOCKED", "Gate ERROR"):
                    self.event(phase + " · consulting the recovery catalog")
                    recovery = consultant.consult(
                        {"catalog": "stuck", "matched": False}, {}, {}
                    )
                    try:
                        recovery["cpu"] = model_pass.distribution(
                            phase + ". No recovery row matches.",
                            [o["id"] for o in consultant.CATALOGS["stuck"]],
                        )
                    except InterruptedError:
                        raise
                    except Exception as exc:
                        recovery["cpu_error"] = f"{type(exc).__name__}: {exc}"
                    self.update(recovery=json.dumps(recovery))
                self.event(phase)
                record_run(self, phase, self.check_tail[-600:] if phase == "Check failed" else "")
            self.update(phase=phase, updated=time.time(), pid=None, generation="")
        except Exception as exc:
            with self.store.db() as db:
                current = db.execute(
                    "SELECT cancelled,steering FROM project_runs WHERE id=? AND generation=?",
                    (self.id, self.generation),
                ).fetchone()
                if current:
                    if current["steering"] == "replan":
                        generation = uuid.uuid4().hex
                        now = time.time()
                        db.execute(
                            """UPDATE project_runs SET phase='Planning',steering='',cancelled=0,
                            started=?,updated=?,pulse=?,pid=NULL,host_pid=NULL,error='',generation=?,
                            approval='',gate='',recovery='',revision=revision+1 WHERE id=?""",
                            (now, now, now, generation, self.id),
                        )
                        db.execute(
                            "INSERT INTO project_events(id,stamp,message) VALUES (?,?,?)",
                            (
                                self.id,
                                now,
                                "Correction delivered · starting a new planning turn",
                            ),
                        )
                        return generation
                    status = "Stopped" if current["cancelled"] else "Failed"
                    label = status
                    if (
                        not current["cancelled"]
                        and row["phase"] == "Discussing"
                        and row["return_phase"]
                        and row["return_phase"] not in ("Planning", "Discussing", "Executing", "Checking", "Reviewing")
                    ):
                        status = row["return_phase"]
                        label = ("Message failed · saved plan is available" if status == "Plan ready"
                                 else "Message failed · the task is back at " + status)
                    db.execute(
                        "UPDATE project_runs SET phase=?,error=?,pid=NULL,host_pid=NULL,updated=?,generation='' WHERE id=?",
                        (status, clean(exc), time.time(), self.id),
                    )
                    db.execute(
                        "INSERT INTO project_events(id,stamp,message) VALUES (?,?,?)",
                        (self.id, time.time(), f"{label} · {clean(exc)}"),
                    )


if __name__ == "__main__":
    os.environ.setdefault("EHAR_USER_PYTHONPATH", os.environ.get("PYTHONPATH", ""))
    os.environ["PYTHONPATH"] = str(ROOT / "vendor/lih/src")
    db, project, identifier, generation = sys.argv[-4:]
    turn = Turn(Runs(db, project), identifier, generation)
    # A running cockpit from an older release can still launch the updated runner.
    turn.store.setup()
    if sys.argv[1] == "ask":
        answer_question(turn.store, identifier, int(generation))
    elif sys.argv[1] == "gate":
        turn.verify_authority(turn.store.state(identifier)["job"])
    else:
        # The harness connector the agent's CLI starts inherits the same workspace and task.
        os.environ.update(EHAR_CURRENT_PROJECT=project, EHAR_CURRENT_TASK=identifier)
        while generation:
            generation = Turn(turn.store, identifier, generation).run()
        turn.store.state(
            identifier
        )  # Publish the final record even with both views closed.

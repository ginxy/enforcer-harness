"""Task runner: planner turn (read-only) -> approval or automatic decision -> builder turn (write-scoped) -> check.

Manual tasks wait for the operator between steps (plan, approve, revise, discuss, steer, stop).
Auto and goal tasks let `autopilot.decide()` choose the next legal step. The check command, not the
agent, decides whether work is done. A later turn resumes the CLI session when that CLI returned an id.
A repeated failure drops the saved id. The subscription login still owns the process.
"""

from __future__ import annotations

import inspect
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from enforcer.accounts import resolve_lane
from enforcer.autopilot import BUSY_PHASES, decide
from enforcer.law_engine import load_authority
from enforcer.lease import OrchestratorLease, _pid_alive
from enforcer.live import NO_WINDOW, open_session
from enforcer.os_guard import check_command
from enforcer.policy import Policy, program_key
from enforcer.prompts import build_prompt, discuss_prompt, gate_prompt, plan_prompt
from enforcer.project_gate import (
    GATE_FORMAT,
    authority_root,
    decide_gate_attachment,
    parse_gate_proposal,
    prepare_gate as seal_project_gate,
    run_sealed_gate,
)
from enforcer.project_runs import ProjectRuns, project_tests
from enforcer.secrets_guard import redact_text
from enforcer.sessions import SessionError
from enforcer.snapshot import Snapshot, SnapshotError, snapshot_store_dir
from enforcer.types import ContractError, SecurityViolation

CHECK_LIMIT = 900
MAX_DRIVE_STEPS = 400  # Hard bound on automatic decisions in one drive, whatever the policy says.
PublishFn = Callable[[str, dict[str, Any]], None]

_SHELL_OPS_RE = re.compile(r"[|&;<>^%`]")
_QUOTA_ERR_RE = re.compile(r"(429|quota|rate.?limit|limit reached|exhausted|too many requests)", re.I)
_ASKED_PROG_RE = re.compile(r"program '([^']+)' is not in the approved programs list", re.I)


def effective_check(command: str) -> str:
    """Resolve Windows Microsoft Store `python3`/`python` alias stubs to the active interpreter."""
    cmd = str(command or "").strip()
    if not cmd or os.name != "nt":
        return cmd
    match = re.match(r"^(python3|python)(?=$|\s)(.*)$", cmd, re.I)
    if not match:
        return cmd
    exe_name, rest = match.group(1), match.group(2)
    found = shutil.which(exe_name)
    if (exe_name.lower() == "python3" and not found) or (found and "windowsapps" in found.lower()):
        return f'"{sys.executable}"{rest}'
    return cmd


def check_argv(command: str) -> list[str] | None:
    """Split a simple single-command check into argv; return None if shell operators require a shell."""
    cmd = str(command or "").strip()
    if not cmd or "\n" in cmd or "\r" in cmd:
        return None
    try:
        tokens = shlex.split(cmd, posix=(os.name != "nt"))
    except ValueError:
        return None
    if not tokens:
        return None
    cleaned: list[str] = []
    for tok in tokens:
        quoted = len(tok) >= 2 and tok[0] == tok[-1] and tok[0] in ('"', "'")
        if not quoted and _SHELL_OPS_RE.search(tok):
            return None
        cleaned.append(tok[1:-1] if quoted else tok)
    return cleaned


def check_problem(command: str) -> str:
    """Validate a check command string; returns empty string when acceptable."""
    cmd = str(command or "").strip()
    if not cmd:
        return ""
    if "\n" in cmd or "\r" in cmd:
        return "Check command must be a single line."
    if len(cmd) > 8000:
        return "Check command is too long (>8000 chars)."
    verdict = check_command(cmd)
    if not verdict.allowed:
        return verdict.reason
    return ""


def normalize_plan(data: dict[str, Any], project: Path | str | None = None) -> dict[str, Any]:
    files = data.get("files") or []
    if not isinstance(files, list) or not all(isinstance(f, str) for f in files):
        raise ValueError("the plan's files must be a list of paths")
    project_root = Path(project).resolve() if project else None
    clean: set[str] = set()
    for raw in files:
        path = raw.strip().replace("\\", "/")
        if not path:
            raise ValueError(f"the plan names an empty file path: {raw!r}")
        if path.startswith("/") or re.match(r"^[A-Za-z]:", path):
            if project_root is None:
                raise ValueError(f"the plan names a file outside the project: {raw!r}")
            try:
                rel = Path(raw.strip()).resolve().relative_to(project_root).as_posix()
            except ValueError:
                raise ValueError(f"the plan names a file outside the project: {raw!r}") from None
            path = rel
        if ".." in path.split("/"):
            raise ValueError(f"the plan names a file outside the project: {raw!r}")
        clean.add(re.sub(r"^(\./)+", "", path))
    steps = data.get("steps") or []
    if not isinstance(steps, list):
        steps = [str(steps)]
    raw_check = str(data.get("check") or "").strip()
    if "\n" in raw_check or "\r" in raw_check:
        raise ValueError("the plan's check command must be a single line")
    if len(raw_check) > 8000:
        raise ValueError("the plan's check command is too long")
    raw_programs = data.get("programs") or []
    if isinstance(raw_programs, str):
        raw_programs = [raw_programs]
    if not isinstance(raw_programs, list):
        raise ValueError("the plan's programs must be a list of program names")
    programs = sorted({program_key(str(p)) for p in raw_programs if program_key(str(p))})[:20]
    return {
        "summary": str(data.get("summary") or "").strip()[:1000],
        "files": sorted(clean),
        "steps": [str(s).strip()[:500] for s in steps if str(s).strip()][:30],
        "check": raw_check,
        "programs": programs,
        "requires_gate": bool(data.get("requires_gate")),
    }


def parse_plan(text: str, project: Path | str | None = None) -> dict[str, Any]:
    """Read the planner's JSON plan. The planner may wrap it in a code fence."""
    raw = (text or "").strip()
    candidates = []
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", raw, re.S)
    if fence:
        candidates.append(fence.group(1))
    start, end = raw.find("{"), raw.rfind("}")
    if 0 <= start < end:
        candidates.append(raw[start:end + 1])
    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(data, dict):
            return normalize_plan(data, project=project)
    raise ValueError("the planner did not return a JSON plan")


def plan_text(spec: dict[str, Any]) -> str:
    lines = [spec.get("summary", "")]
    lines += [f"- {step}" for step in spec.get("steps", [])]
    lines.append("Files: " + ", ".join(spec.get("files", [])))
    if spec.get("programs"):
        lines.append("Programs: " + ", ".join(spec["programs"]))
    if spec.get("check"):
        lines.append("Check: " + spec["check"])
    return "\n".join(lines)


def run_check(command: str, project: Path) -> tuple[bool, str]:
    problem = check_problem(command)
    if problem:
        return False, "Check refused by OS guard: " + problem
    eff = effective_check(command)
    argv = check_argv(eff)
    use_argv = bool(argv and (Path(argv[0]).exists() or shutil.which(argv[0])))
    try:
        result = subprocess.run(
            argv if use_argv else eff,
            shell=not use_argv,
            cwd=str(project),
            capture_output=True,
            timeout=CHECK_LIMIT,
            creationflags=NO_WINDOW,
        )
    except subprocess.TimeoutExpired:
        return False, f"Check timed out after {CHECK_LIMIT}s."
    except OSError as exc:
        return False, f"Check could not start: {exc}"
    output = (result.stdout + result.stderr).decode("utf-8", "replace").strip()
    report = f"exit code {result.returncode}" + (f"\n{output}" if output else "")
    return result.returncode == 0, redact_text(report[-1500:])


def _accepts_kwarg(fn: Any, kw: str) -> bool:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    if kw in sig.parameters:
        return True
    return any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())


class TaskRunner:
    def __init__(
        self,
        runs: ProjectRuns,
        workspace_dir: Path,
        publish: PublishFn | None = None,
        *,
        audit: Any = None,
        health: Any = None,
    ):
        self.runs = runs
        self.workspace = Path(workspace_dir)
        self.publish = publish or (lambda kind, data: None)
        self.audit = audit
        self.health = health
        self.lease = OrchestratorLease(self.workspace / "lease.sqlite3")
        self.review_fn = None  # Tests inject a second voice. None uses reviewer.review_plan.
        self._stops: dict[str, threading.Event] = {}
        self._threads: dict[str, threading.Thread] = {}
        self._streams: dict[str, str] = {}
        self._usage: dict[str, dict[str, int]] = {}
        self._asked_progs: dict[str, set[str]] = {}
        self._lock = threading.Lock()

    # ---- live state accessors ----------------------------------------------------------------

    def get_stream(self, task_id: str) -> str:
        return self._streams.get(task_id, "")

    def get_usage(self, task_id: str) -> dict[str, int]:
        return dict(self._usage.get(task_id) or {})

    # ---- snapshots ---------------------------------------------------------------------------

    def _take_snapshot(self, project: Path) -> Snapshot | None:
        try:
            snap = Snapshot(project, snapshot_store_dir(project))
            snap.take()
            return snap
        except SnapshotError:
            return None

    def _restore_unscoped(
        self,
        task_id: str,
        snap: Snapshot | None,
        approved_files: list[str] | tuple[str, ...],
        records: Path,
    ) -> list[str]:
        if snap is None:
            return []
        try:
            reverted = snap.restore_unscoped(approved_files, records / "undone")
        except SnapshotError:
            return []
        if reverted:
            self._event(task_id, f"Undone · {', '.join(reverted)}")
        return reverted

    # ---- bookkeeping -------------------------------------------------------------------------

    def _audit(self, actor: str, category: str, payload: dict[str, Any]) -> None:
        if self.audit is not None:
            try:
                self.audit.append(actor, category, payload)
            except Exception:
                pass

    def _stop_event(self, task_id: str) -> threading.Event:
        return self._stops.setdefault(task_id, threading.Event())

    def _records(self, task_id: str, stage: str) -> Path:
        path = self.workspace / "runs" / task_id / f"{stage}-{int(time.time() * 1000)}"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _emit_state(self, task_id: str) -> None:
        try:
            task = self.runs.get(task_id)
            self.publish("state", {"task_id": task_id, "phase": task["phase"], "revision": task["revision"]})
        except Exception:
            pass

    def _event(self, task_id: str, message: str) -> None:
        self.runs.update(task_id, event=message)
        self.publish("task.event", {"task_id": task_id, "message": message})

    def _on_turn_event(self, task_id: str) -> Callable[[str, str], None]:
        def emit(kind: str, text: str) -> None:
            if kind == "text":
                buf = self._streams.get(task_id, "") + text
                self._streams[task_id] = buf[-16000:]
                self.publish("task.text", {"task_id": task_id, "text": text})
            elif kind == "tool":
                self._event(task_id, text)
            elif kind == "refused":
                m = _ASKED_PROG_RE.search(text)
                if m:
                    self._asked_progs.setdefault(task_id, set()).add(m.group(1).lower())
                self._event(task_id, "Refused · " + text)
            elif kind == "usage":
                try:
                    data = json.loads(text)
                    self._usage[task_id] = {"used": int(data.get("used") or 0), "size": int(data.get("size") or 0)}
                    self.publish("task.usage", {"task_id": task_id, **self._usage[task_id]})
                except ValueError:
                    pass
            elif kind == "pid":
                self.publish("task.pid", {"task_id": task_id, "pid": text})

        return emit

    def _consume_resume(self, task_id: str, role: str) -> str:
        """Return the saved session id for this role. A repeated-failure drop clears every saved id."""
        auto = self.runs.get(task_id).get("auto") or {}
        if auto.get("drop_sessions"):
            self.runs.update(
                task_id,
                auto_patch={"drop_sessions": False, "sessions": {}},
                event="Dropped saved CLI sessions after a repeated failure.",
            )
            return ""
        return str((auto.get("sessions") or {}).get(role) or "")

    def _remember_session(self, task_id: str, role: str, session: Any) -> None:
        sid = str(getattr(session, "session_id", "") or "").strip()
        if not sid:
            return
        sessions = dict((self.runs.get(task_id).get("auto") or {}).get("sessions") or {})
        if sessions.get(role) == sid:
            return
        sessions[role] = sid
        self.runs.update(task_id, auto_patch={"sessions": sessions}, event=f"Saved {role} session for the next turn.")

    def _open(self, task_id: str, lane: str, role: str, model: str, policy: Policy, records: Path) -> tuple[str, str, str, Any]:
        """Open one CLI session. The policy is saved before the agent starts, so hooks read the right mode."""
        label, cli, resolved = resolve_lane(lane, role=role, model_override=model)
        stop = self._stop_event(task_id)
        resume = self._consume_resume(task_id, role)

        def tick() -> None:
            if stop.is_set():
                raise InterruptedError("stopped by the operator")

        kwargs: dict[str, Any] = {}
        if resume and _accepts_kwarg(open_session, "resume"):
            kwargs["resume"] = resume
            self._event(task_id, f"Resumed {role} session.")
        if _accepts_kwarg(open_session, "servers"):
            kwargs["servers"] = {
                "eh": [
                    sys.executable,
                    "-m",
                    "enforcer.mcp_entry",
                    "--project",
                    str(policy.project),
                    "--workspace",
                    str(self.workspace),
                ]
            }
        session = open_session(cli, resolved, Path(policy.project), policy, self._on_turn_event(task_id), tick, records, **kwargs)
        return label, cli, resolved, session

    def _guard_phase(self, task_id: str, phase: str, **fields: Any) -> dict[str, Any]:
        out = self.runs.update(task_id, phase=phase, **fields)
        self._emit_state(task_id)
        return out

    # ---- turns -------------------------------------------------------------------------------

    def plan(self, task_id: str, note: str = "") -> dict[str, Any]:
        """One planner turn in read-only mode. Ends in Plan ready, Failed, or Interrupted."""
        task = self.runs.get(task_id)
        project = Path(task["project"])
        orch_id = f"planner-{os.getpid()}"
        try:
            self.lease.acquire(task_id, orch_id)
        except SecurityViolation as exc:
            return self._guard_phase(task_id, "Failed", error=str(exc)[:1000], event=f"Planner refused: {exc}"[:600])

        round_num = self.runs.start_round(task_id, cause=(note[:140] if note else "Initial plan"))
        if note.strip():
            self.runs.add_message(task_id, "You", note.strip(), round_num=round_num)
        self._streams[task_id] = ""
        self.runs.update(
            task_id,
            phase="Planning",
            auto_patch={"stage": "plan", "note": note[:2000], "owner_pid": os.getpid()},
            event=f"Planner started ({task['planner']}{'/' + task['planner_model'] if task['planner_model'] else ''})",
        )
        self._emit_state(task_id)

        detected = project_tests(project) if not task["check_cmd"] else []
        prompt = plan_prompt(
            request=task["request"],
            check_cmd=task["check_cmd"],
            note=note,
            standing=self._standing_lines(),
            mode=task.get("mode") or "",
            detected_tests=detected,
        )
        records = self._records(task_id, "plan")
        snap = self._take_snapshot(project)
        session = None
        turn_seq = 0
        t0 = time.monotonic()
        try:
            _label, cli, resolved, session = self._open(
                task_id, task["planner"], "planner", task["planner_model"], Policy(project, mode="read"), records
            )
            turn_seq = self.runs.record_turn_start(task_id, round_num, "plan", cli, resolved, prompt)
            text = session.run(prompt)
            spec = parse_plan(text, project=project)
            if self.health is not None:
                self.health.record_success(task["planner"], time.monotonic() - t0)
        except InterruptedError:
            self.runs.record_turn_finish(turn_seq, self._streams.get(task_id, ""), "Interrupted")
            self.runs.finish_round(task_id, round_num, "Interrupted", "Stopped by the operator.")
            return self._guard_phase(task_id, "Interrupted", event="Stopped by the operator.")
        except (SessionError, ValueError, OSError) as exc:
            err = str(exc)[:1000]
            if self.health is not None:
                self.health.record_failure(task["planner"], err, is_quota=bool(_QUOTA_ERR_RE.search(err)))
            self.runs.record_turn_finish(turn_seq, self._streams.get(task_id, ""), err)
            self.runs.finish_round(task_id, round_num, "Failed", err)
            return self._guard_phase(task_id, "Failed", error=err, event=f"Planner failed: {err}"[:600])
        finally:
            self._restore_unscoped(task_id, snap, (), records)
            if session is not None:
                self._remember_session(task_id, "planner", session)
            self.lease.release(task_id, orch_id)

        check = task["check_cmd"] or spec["check"]
        problem = check_problem(check)
        if problem:
            self.runs.record_turn_finish(turn_seq, text, f"Invalid check: {problem}")
            self.runs.finish_round(task_id, round_num, "Failed", f"Invalid check: {problem}")
            return self._guard_phase(
                task_id, "Failed", error=f"Invalid check command: {problem}"[:1000],
                event=f"Planner failed: invalid check command ({problem})"[:600],
            )
        self.runs.record_turn_finish(turn_seq, text, "")
        self.runs.add_message(task_id, "Planner", plan_text(spec), round_num=round_num)
        self.runs.finish_round(task_id, round_num, "Plan ready", spec.get("summary", ""))
        self._audit("planner", "plan.ready", {"task_id": task_id, "round": round_num, "files": spec["files"]})
        return self._guard_phase(
            task_id,
            "Plan ready",
            spec=spec,
            check_cmd=check,
            blocker="",
            error="",
            answer=text[:4000],
            auto_patch={"asked_programs": []},
            event=f"Plan ready · {len(spec['files'])} file(s), {len(spec['steps'])} step(s)"
            + (f", check `{check}`" if check else ", no check command"),
        )

    def build(self, task_id: str, worker: str | None = None, check: str | None = None) -> dict[str, Any]:
        """One builder turn in write mode, limited to the plan's files, then the check. Ends in a result phase."""
        task = self.runs.get(task_id)
        spec = task["spec"]
        if not spec:
            raise ContractError("There is no approved plan to build.")
        project = Path(task["project"])
        orch_id = f"builder-{os.getpid()}"
        try:
            self.lease.acquire(task_id, orch_id)
        except SecurityViolation as exc:
            return self._guard_phase(task_id, "Failed", error=str(exc)[:1000], event=f"Builder refused: {exc}"[:600])

        round_num = int(task.get("round") or 1)
        worker = worker or task["worker"]
        check = task["check_cmd"] if check is None else check
        grant = {
            "mode": task["mode"] if task["mode"] in ("auto", "goal") else "",
            "task": task["request"],
            "plan": plan_text(spec),
        }
        records = self._records(task_id, "build")
        grant["log"] = str(records / "grants.log")
        policy = Policy(
            project,
            mode="write",
            files=spec["files"],
            check=effective_check(check),
            programs=spec.get("programs") or (),
            grant=grant,
        )
        self._streams[task_id] = ""
        self._asked_progs[task_id] = set()
        self.runs.update(
            task_id,
            phase="Executing",
            auto_patch={"stage": "build", "worker": worker, "owner_pid": os.getpid(), "asked_programs": []},
            event=f"Builder started ({worker}) on {len(spec['files'])} file(s)",
        )
        self._emit_state(task_id)
        prompt = build_prompt(
            request=task["request"],
            plan=plan_text(spec),
            files=list(spec["files"]),
            check_cmd=check or "",
            standing=self._standing_lines(),
        )
        snap = self._take_snapshot(project)
        session = None
        turn_seq = 0
        t0 = time.monotonic()
        try:
            try:
                _label, cli, resolved, session = self._open(task_id, worker, "worker", task["worker_model"], policy, records)
                turn_seq = self.runs.record_turn_start(task_id, round_num, "build", cli, resolved, prompt)
                text = session.run(prompt)
                if self.health is not None:
                    self.health.record_success(worker, time.monotonic() - t0)
            except InterruptedError:
                self.runs.record_turn_finish(turn_seq, self._streams.get(task_id, ""), "Interrupted")
                self.runs.finish_round(task_id, round_num, "Interrupted", "Stopped by the operator.")
                return self._guard_phase(task_id, "Interrupted", event="Stopped by the operator.")
            except (SessionError, OSError) as exc:
                err = str(exc)[:1000]
                if self.health is not None:
                    self.health.record_failure(worker, err, is_quota=bool(_QUOTA_ERR_RE.search(err)))
                self.runs.record_turn_finish(turn_seq, self._streams.get(task_id, ""), err)
                self.runs.finish_round(task_id, round_num, "Failed", err)
                return self._guard_phase(task_id, "Failed", error=err, event=f"Builder failed: {err}"[:600])
            finally:
                self._restore_unscoped(task_id, snap, spec["files"], records)
                if session is not None:
                    self._remember_session(task_id, "worker", session)

            report = redact_text(text)[:4000]
            self.runs.record_turn_finish(turn_seq, report, "")
            self.runs.add_message(task_id, "Builder", report, round_num=round_num)
            asked = sorted(self._asked_progs.pop(task_id, set()))
            if asked:
                self.runs.update(task_id, auto_patch={"asked_programs": asked})

            if text.lstrip().upper().startswith("BLOCKED"):
                self.runs.finish_round(task_id, round_num, "Worker blocked", report[:300])
                return self._guard_phase(task_id, "Worker blocked", blocker=report[:1000], answer=report,
                                         event="Builder reported BLOCKED.")
            if check:
                self.runs.update(task_id, phase="Checking", answer=report, event=f"Running check `{check}`")
                self._emit_state(task_id)
                passed, output = run_check(check, project)
                self.runs.add_message(task_id, "Harness", f"Check `{check}`: {output[:800]}", round_num=round_num)
                if not passed:
                    self.runs.finish_round(task_id, round_num, "Check failed", output[:300])
                    return self._guard_phase(task_id, "Check failed", error=output, event="Check failed.")
            if task.get("authority") and task.get("authority_pin"):
                self.runs.update(task_id, phase="Checking", answer=report, event="Running sealed gate verification")
                self._emit_state(task_id)
                gate = run_sealed_gate(project, task["authority"], task["authority_pin"])
                self.runs.add_message(task_id, "Harness", gate["summary"], round_num=round_num)
                if gate["allow"]:
                    self.runs.finish_round(task_id, round_num, "Gate DONE", gate["summary"])
                    self._audit("gate", "gate.done", {"task_id": task_id, "pin": task["authority_pin"]})
                    return self._guard_phase(task_id, "Gate DONE", error="", blocker="", event=gate["summary"])
                self.runs.finish_round(task_id, round_num, "Gate BLOCKED", gate["summary"])
                self._audit("gate", "gate.blocked", {"task_id": task_id, "summary": gate["summary"][:200]})
                return self._guard_phase(task_id, "Gate BLOCKED", blocker=gate["summary"], event=gate["summary"])
            if check:
                self.runs.finish_round(task_id, round_num, "Check passed", "Independent check exited 0.")
                self._audit("check", "check.passed", {"task_id": task_id, "check": check[:200]})
                return self._guard_phase(task_id, "Check passed", error="", event="Check passed.")
            self.runs.finish_round(task_id, round_num, "Worker finished", "No check command configured.")
            return self._guard_phase(task_id, "Worker finished", answer=report, event="Builder finished (no check command).")
        finally:
            self.lease.release(task_id, orch_id)

    def discuss(self, task_id: str, question: str) -> dict[str, Any]:
        """Read-only planner answer to an operator question, returning to the previous phase afterwards."""
        task = self.runs.get(task_id)
        prev_phase = task["phase"] if task["phase"] not in BUSY_PHASES else "Plan ready"
        round_num = int(task.get("round") or 0)
        project = Path(task["project"])
        q = (question or "").strip()
        if not q:
            raise ContractError("Enter a question.")
        self.runs.add_message(task_id, "You", q, round_num=round_num)
        self._streams[task_id] = ""
        self.runs.update(task_id, phase="Discussing", event="Planner answering operator question")
        self._emit_state(task_id)
        prompt = discuss_prompt(
            request=task["request"],
            plan=plan_text(task["spec"]) if task.get("spec") else "",
            question=q,
            standing=self._standing_lines(),
        )
        records = self._records(task_id, "discuss")
        snap = self._take_snapshot(project)
        session = None
        turn_seq = 0
        try:
            _label, cli, resolved, session = self._open(
                task_id, task["planner"], "planner", task["planner_model"], Policy(project, mode="read"), records
            )
            turn_seq = self.runs.record_turn_start(task_id, round_num, "discuss", cli, resolved, prompt)
            answer = redact_text(session.run(prompt))[:8000]
            self.runs.record_turn_finish(turn_seq, answer, "")
            self.runs.add_message(task_id, "Planner", answer, round_num=round_num)
            return self._guard_phase(task_id, prev_phase, event="Planner answered question.")
        except InterruptedError:
            self.runs.record_turn_finish(turn_seq, self._streams.get(task_id, ""), "Interrupted")
            return self._guard_phase(task_id, prev_phase, event="Question interrupted.")
        except (SessionError, OSError) as exc:
            err = str(exc)[:600]
            self.runs.record_turn_finish(turn_seq, self._streams.get(task_id, ""), err)
            return self._guard_phase(task_id, prev_phase, event=f"Question failed: {err}")
        finally:
            self._restore_unscoped(task_id, snap, (), records)
            if session is not None:
                self._remember_session(task_id, "planner", session)

    def steer(self, task_id: str, note: str) -> dict[str, Any]:
        """Interrupt any active turn cleanly and replan with the operator's correction."""
        note_clean = (note or "").strip()
        if not note_clean:
            raise ContractError("Provide guidance text for /steer.")
        self.stop(task_id)
        deadline = time.time() + 5.0
        while self.is_running(task_id) and time.time() < deadline:
            time.sleep(0.05)
        self._stop_event(task_id).clear()
        return self.plan(task_id, note=note_clean)

    def recheck(self, task_id: str, check_cmd: str | None = None) -> dict[str, Any]:
        """Re-run the independent check command (and sealed gate if attached) without rebuilding."""
        task = self.runs.get(task_id)
        cmd = task["check_cmd"] if check_cmd is None else check_cmd.strip()
        problem = check_problem(cmd)
        if problem:
            raise ContractError(problem)
        if check_cmd is not None:
            self.runs.update(task_id, check_cmd=cmd, event=f"Operator set check `{cmd}`")
        project = Path(task["project"])
        round_num = int(task.get("round") or 0)
        if cmd:
            self.runs.update(task_id, phase="Checking", event=f"Running check `{cmd}`")
            self._emit_state(task_id)
            passed, output = run_check(cmd, project)
            self.runs.add_message(task_id, "Harness", f"Check `{cmd}`: {output[:800]}", round_num=round_num)
            if not passed:
                return self._guard_phase(task_id, "Check failed", error=output, event="Check failed.")
        if task.get("authority") and task.get("authority_pin"):
            self.runs.update(task_id, phase="Checking", event="Running sealed gate verification")
            self._emit_state(task_id)
            gate = run_sealed_gate(project, task["authority"], task["authority_pin"])
            self.runs.add_message(task_id, "Harness", gate["summary"], round_num=round_num)
            if gate["allow"]:
                return self._guard_phase(task_id, "Gate DONE", error="", blocker="", event=gate["summary"])
            return self._guard_phase(task_id, "Gate BLOCKED", blocker=gate["summary"], event=gate["summary"])
        if cmd:
            return self._guard_phase(task_id, "Check passed", error="", event="Check passed.")
        raise ContractError("No check command or sealed rules configured to run.")

    def allow_program(self, task_id: str, program: str = "") -> dict[str, Any]:
        """Grant a requested program inside the approved plan and retry the build."""
        task = self.runs.get(task_id)
        spec = dict(task.get("spec") or {})
        if not spec:
            raise ContractError("No approved plan exists to update.")
        asked = list(task.get("asked_programs") or [])
        target = program_key(program or (asked[0] if asked else ""))
        if not target:
            raise ContractError("Specify a program name to allow.")
        progs = sorted({*spec.get("programs", []), target})
        spec["programs"] = progs
        self.runs.update(
            task_id,
            spec=spec,
            auto_patch={"asked_programs": [p for p in asked if p != target]},
            event=f"Operator allowed program '{target}' and retried build.",
        )
        self._audit("operator", "program.allow", {"task_id": task_id, "program": target})
        return self.build(task_id)

    def prepare_gate(self, task_id: str) -> dict[str, Any]:
        """Ask the planner for measurable checks, validate them deterministically, and seal them outside the project."""
        task = self.runs.get(task_id)
        spec = task.get("spec")
        if not spec:
            raise ContractError("Cannot prepare a sealed gate without a plan.")
        project = Path(task["project"])
        round_num = int(task.get("round") or 0)
        self.runs.update(task_id, phase="Planning", event="Preparing sealed gate proposal")
        self._emit_state(task_id)
        prompt = gate_prompt(request=task["request"], plan=plan_text(spec), gate_format=GATE_FORMAT)
        records = self._records(task_id, "gate")
        snap = self._take_snapshot(project)
        session = None
        turn_seq = 0
        try:
            _label, cli, resolved, session = self._open(
                task_id, task["planner"], "planner", task["planner_model"], Policy(project, mode="read"), records
            )
            turn_seq = self.runs.record_turn_start(task_id, round_num, "gate", cli, resolved, prompt)
            text = session.run(prompt)
            proposal = parse_gate_proposal(text)
            draft = seal_project_gate(authority_root(task_id), project, spec, proposal)
            self.runs.record_turn_finish(turn_seq, text, "")
        except InterruptedError:
            self.runs.record_turn_finish(turn_seq, self._streams.get(task_id, ""), "Interrupted")
            return self._guard_phase(task_id, "Interrupted", event="Stopped by the operator.")
        except (SessionError, ValueError, ContractError, OSError) as exc:
            err = str(exc)[:1000]
            self.runs.record_turn_finish(turn_seq, self._streams.get(task_id, ""), err)
            return self._guard_phase(task_id, "Plan ready", error=err, event=f"Gate preparation failed: {err}"[:600])
        finally:
            self._restore_unscoped(task_id, snap, (), records)
            if session is not None:
                self._remember_session(task_id, "planner", session)
        self._audit("gate", "gate.prepared", {"task_id": task_id, "pin": draft["pin"], "checks": len(draft["checks"])})
        return self._guard_phase(
            task_id, "Plan ready", auto_patch={"gate_draft": draft}, error="",
            event=f"Sealed gate prepared ({len(draft['checks'])} check(s), pin {draft['pin'][:12]}…)",
        )

    def bind_gate(self, task_id: str, authority: str, pin: str) -> bool:
        """Let the local decision model route `attach` vs `halt` for a validated sealed gate."""
        task = self.runs.get(task_id)
        draft = (task.get("auto") or {}).get("gate_draft") or {"authority": authority, "pin": pin, "checks": []}
        ok, _share, why = decide_gate_attachment(task["request"], task.get("spec") or {}, draft)
        if ok:
            self.runs.update(task_id, authority=authority, authority_pin=pin,
                             event=f"Sealed gate attached ({pin[:12]}…) · {why}")
            self._emit_state(task_id)
            self._audit("gate", "gate.attached", {"task_id": task_id, "pin": pin, "reason": why})
            return True
        self.runs.update(
            task_id,
            auto_patch={"halted": {"why": why, "revision": task["revision"], "at": time.time()}},
            event=f"Automatic mode stopped · {why}",
        )
        self._emit_state(task_id)
        return False

    def attach_gate(self, task_id: str, authority: str = "", pin: str = "", *, manual: bool = False) -> bool:
        """Attach a prepared or existing sealed gate (operator manual attach verifies pin directly)."""
        task = self.runs.get(task_id)
        draft = (task.get("auto") or {}).get("gate_draft") or {}
        auth = authority.strip() or str(draft.get("authority") or "")
        expected_pin = pin.strip() or str(draft.get("pin") or "")
        if not auth or not expected_pin:
            raise ContractError("Prepare sealed rules or provide authority path and SHA-256 pin first.")
        if manual:
            load_authority(Path(auth), expected_pin)
            self.runs.update(
                task_id, authority=auth, authority_pin=expected_pin,
                event=f"Operator attached sealed gate ({expected_pin[:12]}…)",
            )
            self._emit_state(task_id)
            self._audit("operator", "gate.attached", {"task_id": task_id, "pin": expected_pin})
            return True
        return self.bind_gate(task_id, auth, expected_pin)

    def _standing_lines(self) -> list[str]:
        path = self.workspace / "memory.sqlite3"
        if not path.is_file():
            return []
        try:
            from enforcer.memory import Keeper

            return [str(line) for line in Keeper(path).startup().get("lines") or []]
        except Exception:
            return []

    def _review_before_build(self, task_id: str) -> bool:
        """Return True when a second-voice concern replaced the plan and the build must wait."""
        mode = (os.environ.get("EHAR_REVIEWER") or "auto").strip().lower()
        fn = self.review_fn
        if fn is None and mode == "off":
            return False
        task = self.runs.get(task_id)
        auto = task.get("auto") or {}
        if auto.get("reviewed_revision") == task["revision"]:
            return False
        spec = task.get("spec") or {}
        if fn is None:
            from enforcer.reviewer import review_plan as fn
        try:
            kwargs = {"planner_lane": task.get("planner") or ""}
            if _accepts_kwarg(fn, "health"):
                kwargs["health"] = self.health
            result = fn(task["request"], plan_text(spec), **kwargs)
        except Exception as exc:
            self.runs.update(
                task_id,
                auto_patch={"reviewed_revision": task["revision"]},
                event=f"Review skipped · {exc}"[:300],
            )
            return False
        if not isinstance(result, dict):
            result = {}
        if not result.get("ran"):
            self.runs.update(
                task_id,
                auto_patch={"reviewed_revision": task["revision"]},
                event=str(result.get("detail") or "Review skipped.")[:300],
            )
            return False
        if result.get("concern"):
            tries = int(auto.get("review_tries") or 0) + 1
            detail = str(result.get("detail") or "The plan does not cover the request.")
            if tries <= 2:
                self.runs.update(task_id, auto_patch={"review_tries": tries}, event=f"Review concern · replanning ({tries}/2)")
                self.plan(task_id, note="Independent reviewer concern:\n" + detail[:4000])
                return True
            self.runs.update(
                task_id,
                auto_patch={"reviewed_revision": task["revision"], "review_tries": tries},
                event="Review concern repeated; the check command remains the judge.",
            )
            return False
        self.runs.update(
            task_id,
            auto_patch={"reviewed_revision": task["revision"]},
            event=f"Review ok · {result.get('lane') or 'second voice'}",
        )
        return False

    def approve(self, task_id: str) -> dict[str, Any]:
        task = self.runs.get(task_id)
        if task["phase"] != "Plan ready":
            raise ContractError(f"Only a plan that is ready can be approved (phase is '{task['phase']}').")
        return self.build(task_id)

    # ---- automatic driver --------------------------------------------------------------------

    def drive(self, task_id: str) -> None:
        """Let autopilot.decide() choose each step until it halts, finishes, or the operator stops the task."""
        stop = self._stop_event(task_id)
        if self.runs.get(task_id)["phase"] == "Planning":
            self.plan(task_id)
        for _ in range(MAX_DRIVE_STEPS):
            if stop.is_set():
                break
            job = self.runs.get(task_id)
            if (job.get("auto") or {}).get("gate_draft") and not job.get("gate_draft"):
                job = {**job, "gate_draft": job["auto"]["gate_draft"]}
            action = decide(job, time.time())
            if action is None:
                break
            kind = action["action"]
            if kind == "autopilot":
                patch = action.get("patch") or {}
                self.runs.update(task_id, auto_patch=patch, event=action.get("event"))
                self._emit_state(task_id)
                if "halted" in patch or "reached" in patch:
                    break
                if "wait_until" in patch:
                    self._sleep_until(float(patch["wait_until"]), stop)
                    if stop.is_set():
                        break
                    self.runs.update(task_id, auto_patch={"wait_until": 0.0})
                    self._rerun(task_id)
            elif kind == "revise":
                self.runs.update(task_id, auto_patch=action.get("patch") or {}, event=action.get("event"))
                self.plan(task_id, note=action.get("note", ""))
            elif kind == "prepare_gate":
                self.runs.update(task_id, auto_patch=action.get("patch") or {}, event=action.get("event"))
                self.prepare_gate(task_id)
            elif kind == "bind_gate":
                self.runs.update(task_id, event=action.get("event"))
                if not self.bind_gate(task_id, action["authority"], action["pin"]):
                    break
            elif kind == "execute":
                if self._review_before_build(task_id):
                    continue
                self.runs.update(task_id, auto_patch=action.get("patch") or {}, event=action.get("event"))
                self.build(task_id, worker=action.get("worker"), check=action.get("check"))
            else:
                self.runs.update(
                    task_id,
                    auto_patch={"halted": {"why": f"unsupported action: {kind}", "revision": job["revision"], "at": time.time()}},
                    event=f"Automatic mode stopped · unsupported action: {kind}",
                )
                self._emit_state(task_id)
                break

    def _sleep_until(self, when: float, stop: threading.Event) -> None:
        while not stop.is_set() and time.time() < when:
            time.sleep(min(1.0, max(0.0, when - time.time())))

    def _rerun(self, task_id: str) -> None:
        task = self.runs.get(task_id)
        if (task["auto"] or {}).get("stage") == "build":
            self.build(task_id)
        else:
            self.plan(task_id, note=(task["auto"] or {}).get("note", ""))

    # ---- background control for the daemon and TUI -------------------------------------------

    def background(self, task_id: str, fn: Callable[..., Any], *args: Any) -> None:
        with self._lock:
            current = self._threads.get(task_id)
            if current and current.is_alive():
                raise ContractError("This task is already running.")
            self._stop_event(task_id).clear()
            thread = threading.Thread(target=self._guarded, args=(task_id, fn, args), daemon=True,
                                      name=f"task-{task_id}")
            self._threads[task_id] = thread
            thread.start()

    def _guarded(self, task_id: str, fn: Callable[..., Any], args: tuple[Any, ...]) -> None:
        try:
            fn(task_id, *args)
        except ContractError as exc:
            self.publish("task.error", {"task_id": task_id, "message": str(exc)})
            self._emit_state(task_id)
        except Exception as exc:  # Never let a background turn die silently.
            try:
                self.runs.update(task_id, phase="Failed", error=f"{type(exc).__name__}: {exc}"[:1000])
            except ContractError:
                pass
            self.publish("task.error", {"task_id": task_id, "message": f"{type(exc).__name__}: {exc}"})
            self._emit_state(task_id)

    def stop(self, task_id: str) -> None:
        self._stop_event(task_id).set()

    def is_running(self, task_id: str) -> bool:
        thread = self._threads.get(task_id)
        return bool(thread and thread.is_alive())

    def recover(self) -> list[str]:
        """Mark busy tasks whose owning process is gone as Interrupted, so the project is not locked forever."""
        recovered = []
        for task in self.runs.list_tasks(500):
            if task["phase"] not in BUSY_PHASES or self.is_running(task["task_id"]):
                continue
            owner = int((task.get("auto") or {}).get("owner_pid") or 0)
            if owner and _pid_alive(owner) and owner != os.getpid():
                continue  # Another live harness process owns this turn.
            self.runs.update(task["task_id"], phase="Interrupted",
                             event="Recovered: the harness stopped before this turn finished.")
            recovered.append(task["task_id"])
        return recovered

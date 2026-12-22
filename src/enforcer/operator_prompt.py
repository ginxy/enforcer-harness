"""One operator prompt line for the CLI, the TUI, and the browser cockpit.

A plain request plans and waits. /auto and /goal run that same request with no further questions.
/approve, /revise, /steer, /ask, /allow, /stop, /check, /manual, /planner, /worker, and /gate
are the manual interventions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from enforcer.accounts import load_model_prefs, save_model_prefs
from enforcer.autopilot import BUSY_PHASES
from enforcer.project_runs import ProjectRuns
from enforcer.runner import TaskRunner, check_problem
from enforcer.types import ContractError

_CHECK_FLAG = re.compile(r"(?:^|\s)--check(?:\s+|$)")
_VERBS = (
    "/auto, /goal, /approve, /revise, /steer, /ask, /allow, /stop, /check, "
    "/drive, /manual, /planner, /worker, /gate, /remember, /theme, /model, /gui"
)
_CHROME = {"remember", "theme", "model", "gui"}


@dataclass(frozen=True)
class OperatorCommand:
    action: str
    request: str = ""
    mode: str = ""
    check: str = ""
    note: str = ""
    remember: str = ""
    theme: str = ""
    model_role: str = ""
    model_id: str = ""
    program: str = ""
    gate_op: str = ""
    error: str = ""


def _unwrap(text: str) -> str:
    """Drop one matching quote pair that wraps the whole command and nothing else."""
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'" and text[0] not in text[1:-1]:
        return text[1:-1]
    return text


def _split_check(text: str) -> tuple[str, str]:
    match = _CHECK_FLAG.search(text)
    if not match:
        return text.strip(), ""
    return text[: match.start()].strip(), _unwrap(text[match.end() :].strip())


def _too_long(label: str, text: str, limit: int = 8000) -> str:
    if len(text) > limit:
        return f"{label} is longer than {limit} characters."
    return ""


def parse_operator_prompt(text: str) -> OperatorCommand:
    """Parse one prompt line. Does not start a task."""
    raw = (text or "").strip()
    if not raw:
        return OperatorCommand(action="error", error="Enter a prompt.")
    token, _, rest = raw.partition(" ")
    verb = token.lower()
    rest = rest.strip()

    if verb in {"/approve", "/stop", "/drive", "/manual", "/gui"}:
        if rest:
            return OperatorCommand(action="error", error=f"{verb} takes no extra text.")
        return OperatorCommand(action=verb[1:])
    if verb == "/revise":
        return OperatorCommand(action="revise", note=rest)
    if verb == "/steer":
        if not rest:
            return OperatorCommand(action="error", error="Usage: /steer <correction>")
        return OperatorCommand(action="steer", note=rest)
    if verb in {"/ask", "/discuss"}:
        if not rest:
            return OperatorCommand(action="error", error="Usage: /ask <question>")
        return OperatorCommand(action="ask", note=rest)
    if verb == "/allow":
        return OperatorCommand(action="allow", program=rest)
    if verb == "/check":
        check = _unwrap(rest)
        if not check:
            return OperatorCommand(action="error", error="Usage: /check <command>")
        if problem := _too_long("Check command", check):
            return OperatorCommand(action="error", error=problem)
        return OperatorCommand(action="check", check=check)
    if verb == "/gate":
        op = rest.lower().strip() or "prepare"
        if op not in {"require", "prepare", "attach"}:
            return OperatorCommand(action="error", error="Usage: /gate [require|prepare|attach]")
        return OperatorCommand(action="gate", gate_op=op)
    if verb in {"/planner", "/orchestrator"}:
        if not rest:
            return OperatorCommand(action="error", error="Usage: /planner <lane-or-cli:model>")
        return OperatorCommand(action="model", model_role="planner_lane", model_id=rest)
    if verb in {"/worker", "/builder"}:
        if not rest:
            return OperatorCommand(action="error", error="Usage: /worker <lane-or-cli:model>")
        return OperatorCommand(action="model", model_role="worker_lane", model_id=rest)
    if verb == "/remember":
        if not rest:
            return OperatorCommand(action="error", error="Usage: /remember <note>")
        return OperatorCommand(action="remember", remember=rest)
    if verb == "/theme":
        return OperatorCommand(action="theme", theme=rest)
    if verb == "/model":
        role, _, model_id = rest.partition(" ")
        if role not in {"planner", "worker", "reviewer"} or not model_id.strip():
            return OperatorCommand(action="error", error="Usage: /model planner|worker|reviewer <model-id>")
        return OperatorCommand(action="model", model_role=role, model_id=model_id.strip())
    if verb in {"/auto", "/goal"}:
        request, check = _split_check(rest)
        if not request:
            return OperatorCommand(action="error", error=f"Usage: {verb} <request> [--check <command>]")
        if problem := _too_long("Request", request):
            return OperatorCommand(action="error", error=problem)
        if problem := _too_long("Check command", check):
            return OperatorCommand(action="error", error=problem)
        return OperatorCommand(action="new", mode=verb[1:], request=request, check=check)
    if verb.startswith("/"):
        return OperatorCommand(action="error", error=f"Unknown command {verb}. Commands: {_VERBS}")

    request, check = _split_check(raw)
    if not request:
        return OperatorCommand(action="error", error="Enter a task.")
    if problem := _too_long("Request", request):
        return OperatorCommand(action="error", error=problem)
    if problem := _too_long("Check command", check):
        return OperatorCommand(action="error", error=problem)
    return OperatorCommand(action="new", mode="", request=request, check=check)


def apply_chrome(cmd: OperatorCommand, *, workspace: Path, project: Path, keeper=None, memory=None, audit=None) -> str:
    """Apply /remember, /model, /planner, and /worker. /theme is returned to the TUI."""
    if cmd.action == "theme":
        return cmd.theme
    if cmd.action == "remember":
        from enforcer.memory import HybridMemory, Keeper

        store = keeper or Keeper(Path(workspace) / "memory.sqlite3")
        hybrid = memory or HybridMemory(Path(workspace) / "hybrid_memory.sqlite3")
        if not store.admit(cmd.remember, {"acted": True, "selected_option": "instruction"}):
            raise ContractError("That note was not stored.")
        hybrid.put(
            project=str(project),
            kind="instruction",
            title=cmd.remember[:80],
            body=cmd.remember,
            operator_confirmed=True,
        )
        if audit is not None:
            audit.append("operator", "memory.remember", {"len": len(cmd.remember)})
        return "Remembered standing instruction."
    if cmd.action == "model":
        if cmd.model_role == "planner_lane":
            save_model_prefs(workspace, {"planner": cmd.model_id, "planner_model": ""})
            if audit is not None:
                audit.append("operator", "models.update", {"planner": cmd.model_id})
            return f"Set planner lane = {cmd.model_id}"
        if cmd.model_role == "worker_lane":
            save_model_prefs(workspace, {"worker": cmd.model_id, "worker_model": ""})
            if audit is not None:
                audit.append("operator", "models.update", {"worker": cmd.model_id})
            return f"Set worker lane = {cmd.model_id}"
        key = f"{cmd.model_role}_model"
        save_model_prefs(workspace, {key: cmd.model_id})
        if audit is not None:
            audit.append("operator", "models.update", {key: cmd.model_id})
        return f"Set {key} = {cmd.model_id}"
    raise ContractError("That prompt is not a cockpit setting.")


def run_operator_prompt(
    text: str,
    *,
    project: Path,
    workspace: Path,
    runs: ProjectRuns,
    runner: TaskRunner,
    sync: bool,
    planner: str = "",
    planner_model: str = "",
    worker: str = "",
    worker_model: str = "",
    gate_required: bool = False,
    selected_task: str | None = None,
    max_rounds: int = 8,
) -> dict:
    """Run one prompt. sync waits for the turn. Otherwise the turn is a background thread."""
    cmd = parse_operator_prompt(text)
    if cmd.action == "error":
        raise ContractError(cmd.error)
    if cmd.action in _CHROME:
        return {"ok": True, "action": cmd.action, "command": cmd}

    def go(task_id: str, fn, *args) -> None:
        if sync:
            fn(task_id, *args)
        else:
            runner.background(task_id, fn, *args)

    if cmd.action == "new":
        prefs = load_model_prefs(workspace)
        task = runs.create_task(
            project=str(project),
            request=cmd.request,
            mode=cmd.mode,
            planner=planner or prefs["planner"],
            planner_model=planner_model if planner_model != "" else prefs["planner_model"],
            worker=worker or prefs["worker"],
            worker_model=worker_model if worker_model != "" else prefs["worker_model"],
            check_cmd=cmd.check,
            gate_required=gate_required,
            max_rounds=max(1, min(200, max_rounds)),
        )
        task_id = task["task_id"]
        if cmd.mode in ("auto", "goal"):
            go(task_id, runner.drive)
        else:
            go(task_id, runner.plan)
        return {"ok": True, "action": "new", "task_id": task_id, "mode": cmd.mode}

    if selected_task is None:
        latest = runs.latest(str(Path(project).resolve()))
    else:
        latest = runs.get(selected_task) if selected_task else None
        if latest and Path(latest["project"]).resolve() != Path(project).resolve():
            raise ContractError("Choose a task in this project.")
    if not latest:
        raise ContractError("No task yet. Type a prompt first.")
    task_id = latest["task_id"]
    if cmd.action == "stop":
        runner.stop(task_id)
        return {"ok": True, "action": "stop", "task_id": task_id}
    if cmd.action == "steer":
        go(task_id, runner.steer, cmd.note)
        return {"ok": True, "action": "steer", "task_id": task_id}
    if cmd.action == "manual":
        runs.set_mode(task_id, "")
        return {"ok": True, "action": "manual", "task_id": task_id}
    if latest["phase"] in BUSY_PHASES:
        raise ContractError("This task is already running.")
    if cmd.action == "ask":
        go(task_id, runner.discuss, cmd.note)
        return {"ok": True, "action": "ask", "task_id": task_id}
    if cmd.action == "allow":
        go(task_id, runner.allow_program, cmd.program)
        return {"ok": True, "action": "allow", "task_id": task_id}
    if cmd.action == "gate":
        if cmd.gate_op == "require":
            runs.update(task_id, gate_required=True, event="Sealed rules required by operator.")
            return {"ok": True, "action": "gate", "task_id": task_id}
        if cmd.gate_op == "attach":
            runner.attach_gate(task_id, manual=True)
            return {"ok": True, "action": "gate", "task_id": task_id}
        go(task_id, runner.prepare_gate)
        return {"ok": True, "action": "gate", "task_id": task_id}
    if cmd.action == "check":
        problem = check_problem(cmd.check)
        if problem:
            raise ContractError(problem)
        changed = cmd.check != latest.get("check_cmd")
        was_result = latest["phase"] in {"Check passed", "Check failed", "Gate DONE", "Gate BLOCKED"}
        runs.update(task_id, check_cmd=cmd.check, event=f"Operator set check `{cmd.check}`",
                    phase="Worker finished" if changed and was_result else None)
        return {"ok": True, "action": "check", "task_id": task_id}
    if cmd.action == "approve":
        if latest["phase"] != "Plan ready":
            raise ContractError(f"Only a plan that is ready can be approved (phase is '{latest['phase']}').")
        go(task_id, runner.approve)
        return {"ok": True, "action": "approve", "task_id": task_id}
    if cmd.action == "revise":
        go(task_id, runner.plan, cmd.note)
        return {"ok": True, "action": "revise", "task_id": task_id}
    if cmd.action == "drive":
        if latest["mode"] not in ("auto", "goal"):
            raise ContractError("Drive is for /auto and /goal tasks. Approve a manual plan instead.")
        go(task_id, runner.drive)
        return {"ok": True, "action": "drive", "task_id": task_id}
    raise ContractError(cmd.error or "Unsupported prompt.")

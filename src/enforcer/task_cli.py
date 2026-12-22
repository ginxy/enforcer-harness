"""`ehar task ...`: run one task in the terminal, step by step or automatically.

Manual (default): `new` plans, then `approve` builds. Use `revise` to plan again with a note.
Auto / goal: `new --auto` or `new --goal` lets the autopilot drive every step to the end.
Each step prints its events as they happen. Ctrl+C stops the running step and marks it Interrupted.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from enforcer.accounts import load_model_prefs
from enforcer.project_runs import ProjectRuns
from enforcer.runner import TaskRunner
from enforcer.types import ContractError


def _printer(kind: str, data: dict[str, Any]) -> None:
    if kind == "task.text":
        sys.stdout.write(data.get("text", ""))
        sys.stdout.flush()
    elif kind == "task.event":
        sys.stdout.write(f"\n  · {data.get('message', '')}\n")
        sys.stdout.flush()
    elif kind == "task.error":
        sys.stdout.write(f"\n  ! {data.get('message', '')}\n")
        sys.stdout.flush()


def _runner(workspace: Path) -> tuple[ProjectRuns, TaskRunner]:
    from enforcer.audit import AuditLedger

    runs = ProjectRuns(workspace / "operator.sqlite3")
    audit = AuditLedger(workspace / "audit.sqlite3")
    runner = TaskRunner(runs, workspace, publish=_printer, audit=audit)
    for task_id in runner.recover():
        print(f"Recovered an interrupted step of {task_id}.")
    return runs, runner


def _show(task: dict[str, Any]) -> None:
    print(f"\n{task['task_id']} · phase: {task['phase']} · mode: {task['mode'] or 'manual'} · revision {task['revision']}")
    print(f"request: {task['request']}")
    spec = task.get("spec")
    if spec:
        print(f"summary: {spec.get('summary', '')}")
        for step in spec.get("steps", []):
            print(f"  - {step}")
        print("files:   " + (", ".join(spec.get("files", [])) or "none"))
    if task.get("check_cmd"):
        print(f"check:   {task['check_cmd']}")
    for label in ("blocker", "error"):
        if task.get(label):
            print(f"{label}:  {str(task[label])[:600]}")
    print("recent events:")
    for event in task.get("events", [])[-8:]:
        print(f"  {event['message']}")


def _next_step(task: dict[str, Any]) -> str:
    phase = task["phase"]
    if phase == "Plan ready":
        return f"Next: ehar task approve {task['task_id']}  (or ehar task revise … to plan again)"
    if phase in ("Failed", "Interrupted", "Worker blocked", "Check failed"):
        return f"Next: ehar task plan {task['task_id']} --note \"…\"  to plan again"
    return ""


def run_task(project: Path, workspace: Path, args: Any) -> int:
    runs, runner = _runner(workspace)
    action = args.task_action or "list"
    if action in ("plan", "revise", "approve", "drive", "show") and not getattr(args, "task_id", ""):
        latest = runs.latest(str(project))
        if not latest:
            print("No task in this project yet. Create one with: ehar task new \"...\"")
            return 2
        args.task_id = latest["task_id"]
    try:
        if action == "list":
            for task in runs.list_tasks(20):
                print(f"{task['task_id']}  {task['phase']:<16} {task['mode'] or 'manual':<7} {task['request'][:70]}")
            return 0

        if action == "new":
            prefs = load_model_prefs(workspace)
            mode = "auto" if args.auto else "goal" if args.goal else ""
            task = runs.create_task(
                project=str(project), request=args.request, mode=mode,
                planner=args.planner or prefs["planner"], planner_model=args.planner_model or prefs["planner_model"],
                worker=args.worker or prefs["worker"], worker_model=args.worker_model or prefs["worker_model"],
                check_cmd=args.check or "", max_rounds=args.max_rounds,
            )
            if getattr(args, "gate", False):
                runs.update(task["task_id"], gate_required=True, event="Sealed-rule gate required.")
            args.task_id = task["task_id"]
            print(f"Created {task['task_id']} ({mode or 'manual'}).")
            if mode:
                runner.drive(task["task_id"])
            else:
                runner.plan(task["task_id"])
        elif action == "plan":
            runner.plan(args.task_id, note=args.note or "")
        elif action == "revise":
            runner.plan(args.task_id, note=args.note or "")
        elif action == "approve":
            runner.approve(args.task_id)
        elif action == "drive":
            runner.drive(args.task_id)
        elif action == "show":
            pass
        else:
            print(f"Unknown task action: {action}")
            return 2

        task = runs.get(args.task_id) if getattr(args, "task_id", None) else runs.latest(str(project))
        if task:
            _show(task)
            hint = _next_step(task)
            if hint and not task["mode"]:
                print(hint)
        return 0 if task and task["phase"] not in ("Failed",) else 1
    except ContractError as exc:
        print(f"Refused: {exc}")
        return 2
    except KeyboardInterrupt:
        target = getattr(args, "task_id", None)
        if target:
            runs.update(target, phase="Interrupted", event="Stopped from the terminal (Ctrl+C).")
        print("\nStopped.")
        return 130

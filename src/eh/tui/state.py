"""Shared plain-English task state helpers mirroring src/eh/ui/project.js.

Keeps the Textual TUI, Inline Rich CLI, and Browser Cockpit 100% consistent in
phase labels, stage rails, next-step guidance, and action prompts.
"""
from __future__ import annotations

import re
import time
from datetime import datetime

BUSY_PHASES = frozenset({"Planning", "Discussing", "Executing", "Checking", "Reviewing"})
MODE_NAMES = {"": "Step by step", "auto": "Automatic", "goal": "Goal"}
TRY_AGAIN = "Your last turn did not finish. Continue from my most recent request and deliver the plan."

PHASE_LABELS = {
    "Planning": "Planning",
    "Discussing": "Answering you",
    "Executing": "Building",
    "Checking": "Running the check",
    "Reviewing": "Verifying against the sealed rules",
    "Plan ready": "Plan ready for your approval",
    "Plan needs input": "The planner has a question for you",
    "Worker finished": "Built · not checked yet",
    "Worker blocked": "The builder is stuck",
    "Check passed": "Check passed",
    "Check failed": "Check failed",
    "Gate DONE": "Verified",
    "Gate BLOCKED": "Verification failed",
    "Gate ERROR": "Verification could not run",
    "Failed": "The turn failed",
    "Stopped": "Stopped",
    "Interrupted": "Interrupted",
}

SLASH_COMMANDS: list[tuple[str, str, str]] = [
    ("/approve", "", "Approve the displayed plan and start the builder (same as 'yes')"),
    ("/execute", "", "Approve the displayed plan and start the builder"),
    ("/revise", "<note>", "Ask the planner to revise the current plan"),
    ("/steer", "<note>", "Interrupt an active turn and replan with your correction"),
    ("/ask", "<question>", "Ask a question while a turn is running (work continues)"),
    ("/stop", "", "Stop the active turn cleanly"),
    ("/resolve", "", "Ask the planner to investigate a worker blocker or check failure"),
    ("/allow", "", "Permit the program the builder asked to start and retry build"),
    ("/check", "[cmd]", "Run or re-run the independent check command"),
    ("/test", "<cmd>", "Set or clear the check command before approving"),
    ("/plan", "", "Show the current plan summary"),
    ("/diff", "", "Switch to Live Diff & Scope view"),
    ("/auto", "[request]", "Automatic mode: one pass without approvals"),
    ("/goal", "[N] [--check CMD] [request]", "Goal mode: repeat plan/build/check up to N attempts"),
    ("/manual", "", "Return to Step-by-step approval mode"),
    ("/rounds", "", "Show summary of every round in this task"),
    ("/planner", "[id]", "List or switch the planner / orchestrator lane"),
    ("/orchestrator", "[id]", "Alias for /planner"),
    ("/worker", "[id]", "List or switch the implementation builder lane"),
    ("/builder", "[id]", "Alias for /worker"),
    ("/gate", "[require|prepare|review|attach|DIGEST DIR]", "Manage sealed LiH verification rules"),
    ("/draft", "", "Open the Draft / OPA Preview / Monotone-Seal workbench"),
    ("/memory", "[query]", "Search project memory (OpenSearch RRF + Standing Notes)"),
    ("/remember", "<text>", "Add a lesson to project memory"),
    ("/forget", "<id>", "Remove a stored memory entry by id"),
    ("/accounts", "", "Check subscription CLI installation and sign-in status"),
    ("/login", "<agy|grok|codex|claude>", "Launch vendor browser sign-in window"),
    ("/status", "", "Show current task phase, pulse, gate, and next step"),
    ("/setup", "", "Show project folder, workspace, models, check, and gate setup"),
    ("/activity", "", "Switch to Safeguards & Step-by-step Activity log"),
    ("/agents", "", "List active delegated helper agents and process history"),
    ("/laws", "", "Show obligations / sealed rules for the task or demo run"),
    ("/enforcer", "", "Show LiH gate verdict, authority, and teeth status"),
    ("/decision", "", "Switch to CPU Decision Model (Qwen3-4B) consultant"),
    ("/mcp", "", "Show sealed MCP routes and live connector traffic"),
    ("/history", "", "Browse and switch between saved tasks in this project"),
    ("/open", "<number>", "Open a task by number from /history"),
    ("/new", "", "Start a fresh task"),
    ("/gui", "", "Open the synchronized browser cockpit for this task"),
    ("/theme", "[name]", "Open the theme picker or switch color theme (e.g. obsidian-iris, tokyo-night)"),
    ("/shutdown", "", "Stop the background cockpit daemon and exit"),
    ("/help", "", "Show keyboard shortcuts and slash command reference"),
    ("/quit", "", "Exit the terminal (keeps cockpit alive if a run is active)"),
]


def project_busy(phase: str | None) -> bool:
    return bool(phase in BUSY_PHASES)


def project_label(phase: str | None) -> str:
    return PHASE_LABELS.get(phase or "", phase or "Ready")


def age_str(stamp: float | None, now: float | None = None) -> str:
    if not stamp:
        return "0s"
    cur = time.time() if now is None else now
    seconds = max(0, int(cur - stamp))
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m {seconds % 60}s"
    return f"{seconds // 3600}h {(seconds % 3600) // 60}m"


def clock_str(stamp: float | None) -> str:
    if not stamp:
        return ""
    return datetime.fromtimestamp(stamp).strftime("%H:%M:%S")


def gate_missing(job: dict | None) -> bool:
    if not job:
        return False
    spec = job.get("spec") or {}
    return bool((job.get("gate_required") or spec.get("requires_gate")) and not job.get("authority"))


def project_streams(job: dict | None) -> list[tuple[str, str]]:
    if not job:
        return []
    streams = job.get("streams") or {}
    out: list[tuple[str, str]] = []
    if job.get("phase") in ("Executing", "Planning", "Discussing") and streams.get("turn"):
        label = "Builder" if job.get("phase") == "Executing" else "Planner"
        out.append((label, str(streams["turn"])))
    if streams.get("chat"):
        out.append(("Planner, answering you", str(streams["chat"])))
    return out


def project_gate(job: dict | None, binding: dict | None = None) -> str:
    if not job:
        return "Sealed rules are set for new tasks" if (binding or {}).get("authority") else "No task selected"
    if job.get("gate_draft") and not job.get("authority"):
        return "Prepared · waiting for your review"
    if gate_missing(job):
        return "Required · attach sealed rules before the builder starts"
    if not job.get("authority") or not job.get("pin"):
        return "Not used for this task"
    if job.get("phase") == "Reviewing":
        return "Running"
    if job.get("gate"):
        return "Decision recorded · " + project_label("Gate " + str(job["gate"].get("phase", "")))
    if job.get("phase") in ("Failed", "Stopped", "Interrupted", "Check failed", "Worker blocked", "Plan needs input"):
        return "Not run · " + project_label(job.get("phase"))
    return "Waits for the build" + (" and a passing check" if job.get("check_cmd") else "")


def project_stages(job: dict | None) -> list[tuple[str, str]]:
    phase = (job or {}).get("phase")
    spec = (job or {}).get("spec")
    approval = (job or {}).get("approval")
    answer = (job or {}).get("answer")
    blocker = (job or {}).get("blocker")
    has_gate = bool((job or {}).get("authority") or (job or {}).get("gate_required") or (spec or {}).get("requires_gate"))

    plan_s = "blocked" if phase == "Plan needs input" else "active" if phase == "Planning" else "done" if spec else "pending"
    app_s = "done" if approval else "active" if (phase == "Plan ready" and spec) else "pending"
    bld_s = (
        "active" if phase == "Executing"
        else "blocked" if (blocker and phase in ("Worker blocked", "Check failed"))
        else "done" if (approval and answer)
        else "pending"
    )
    chk_s = (
        "active" if phase == "Checking"
        else "blocked" if phase == "Check failed"
        else "done" if phase in ("Check passed", "Reviewing", "Gate DONE", "Gate BLOCKED", "Gate ERROR")
        else "pending"
    )
    stages = [("Plan", plan_s), ("Approve", app_s), ("Build", bld_s), ("Check", chk_s)]
    if has_gate:
        gate_s = (
            "active" if phase == "Reviewing"
            else "done" if phase == "Gate DONE"
            else "blocked" if phase in ("Gate BLOCKED", "Gate ERROR")
            else "pending"
        )
        stages.append(("Gate", gate_s))
    return stages


def project_auto(job: dict | None) -> dict:
    mode = (job or {}).get("mode") or ""
    a = (job or {}).get("auto") or {}
    if not mode:
        return {"on": False, "mode": "", "label": "", "halted": "", "reached": False, "attempts": 0, "budget": 1, "wait_until": 0, "check": ""}
    attempts = int(a.get("attempts") or 0)
    max_rounds = int(a.get("max_rounds") or 1)
    halted_obj = a.get("halted") or {}
    halted = halted_obj.get("why", "") if halted_obj.get("revision") == (job or {}).get("revision") else ""
    return {
        "on": True,
        "mode": mode,
        "attempts": attempts,
        "budget": max_rounds,
        "repeats": int(a.get("repeats") or 0),
        "label": f"Goal mode · attempt {max(attempts, 1)}/{max_rounds}" if mode == "goal" else "Automatic mode",
        "halted": halted,
        "reached": a.get("reached") == (job or {}).get("revision"),
        "verified": bool(a.get("verified")),
        "wait_until": float(a.get("wait_until") or 0),
        "check": a.get("check") or "",
    }


def project_rounds(job: dict | None, now: float | None = None) -> list[dict]:
    if not job:
        return []
    cur_now = time.time() if now is None else now
    out = []
    for r in job.get("rounds") or []:
        is_current = r.get("round") == job.get("round")
        outcome = job.get("phase") if is_current else r.get("outcome")
        tone = (
            "done" if outcome in ("Check passed", "Gate DONE")
            else "active" if (is_current and project_busy(outcome))
            else "pending" if outcome in ("Plan ready", "Worker finished")
            else "blocked"
        )
        end_t = (cur_now if project_busy(outcome) else (job.get("updated") or cur_now)) if is_current else (r.get("finished") or cur_now)
        out.append(
            {
                "round": r.get("round"),
                "current": is_current,
                "tone": tone,
                "label": project_label(outcome),
                "cause": r.get("cause") or "",
                "detail": "" if is_current else (r.get("detail") or ""),
                "started": r.get("started") or 0,
                "took": age_str(r.get("started") or end_t, end_t),
            }
        )
    return out


def plain_error(text: str | None) -> str:
    s = str(text or "").strip()
    if re.search(r"single project check command|check command must be one line", s, re.I):
        return "The planner wrote a check command the harness could not accept. Ask it to revise the plan."
    if re.search(r"differs from the operator approval", s, re.I):
        return "The plan changed after approval. Review and approve the current plan again."
    if re.search(r"task changed\. Review", s, re.I):
        return "The task moved on while you acted. Review the current state and try again."
    return s


def project_progress(job: dict | None, now: float | None = None) -> dict:
    cur_now = time.time() if now is None else now
    phase = (job or {}).get("phase")
    active = project_busy(phase)
    events = (job or {}).get("events") or []
    last = events[-1] if events else None
    started = float((job or {}).get("started") or 0)
    op_re = re.compile(r"^(Tool · |Tool refused|Undone · |Independent project check|Handover integrity verified|LiH is checking)")
    operation = ""
    for ev in reversed(events):
        if float(ev.get("stamp") or 0) >= started and op_re.match(ev.get("message") or ""):
            operation = ev.get("message") or ""
            break
    stale = bool(active and (not (job or {}).get("pulse") or cur_now - float((job or {}).get("pulse") or 0) > 10))
    live_parts = []
    if active:
        live_parts.append(f"{age_str(started, cur_now)} elapsed")
        if stale:
            live_parts.append(f"No pulse for {age_str((job or {}).get('pulse') or started, cur_now)}")
        if last:
            live_parts.append(f"last activity {age_str(last.get('stamp'), cur_now)} ago")

    failure = ""
    if phase == "Check failed":
        start_idx = -1
        for i in range(len(events) - 1, -1, -1):
            if (events[i].get("message") or "").startswith("Independent project check · "):
                start_idx = i
                break
        if start_idx >= 0:
            output = events[start_idx + 1 :]
            exit_idx = next((i for i, e in enumerate(output) if re.match(r"^Process \d+ exited with code -?\d+$", e.get("message") or "")), -1)
            if exit_idx >= 0:
                code = output[exit_idx]["message"].split()[-1]
                detail = next(
                    (e["message"] for e in reversed(output[:exit_idx]) if (e.get("message") or "").strip() and not e["message"].startswith("Started ")),
                    "",
                )
                failure = f"Check exited with code {code}" + (f" · {detail[:220]}" if detail else "")

    return {
        "active": active,
        "stale": stale,
        "live": " · ".join(live_parts),
        "failure": failure,
        "operation": operation,
    }


def project_now(job: dict | None, progress: dict, now: float | None = None) -> dict:
    """Return {tone, title, text, actions} for the Now Banner."""
    cur_now = time.time() if now is None else now
    base = _manual_now(job, progress)
    auto = project_auto(job)
    if not auto["on"] or not job:
        return base
    manual_btn = {"id": "btn_manual", "label": "Step-by-step [F4]", "action": "mode", "mode": "", "primary": False}
    lower_title = base["title"][0].lower() + base["title"][1:] if base["title"] else ""
    if project_busy(job.get("phase")):
        return {
            **base,
            "title": f"{auto['label']} · {lower_title}",
            "text": (base["text"] + " " if base["text"] else "") + "The harness approves and continues automatically.",
            "actions": [*base["actions"], manual_btn],
        }
    if auto["reached"]:
        plural = "" if auto["attempts"] == 1 else "s"
        prefix = "Goal reached · " if auto["verified"] else ""
        return {
            **base,
            "title": f"{prefix}{lower_title}",
            "text": f"{MODE_NAMES[auto['mode']]} mode finished after {auto['attempts']} build attempt{plural}. {base['text']}",
        }
    if auto["halted"]:
        label = "Goal mode" if auto["mode"] == "goal" else "Automatic mode"
        return {
            "tone": "bad",
            "title": f"{label} stopped · needs you",
            "text": f"{auto['halted']} Type instructions below or continue automatically.",
            "actions": [
                {"id": "btn_continue_auto", "label": "Continue Auto [Ctrl+Y]", "action": "mode", "mode": auto["mode"], "primary": True},
                *[dict(a, primary=False) for a in base["actions"] if a.get("action") != "stop"],
                manual_btn,
            ],
        }
    waiting = auto["wait_until"] > cur_now
    return {
        "tone": "work",
        "title": auto["label"] + (f" · retrying at {clock_str(auto['wait_until'])}" if waiting else " · taking next step"),
        "text": plain_error(job.get("error")) if waiting else f"No approval needed. Last state: {project_label(job.get('phase'))}.",
        "actions": [manual_btn],
    }


def _manual_now(job: dict | None, progress: dict) -> dict:
    if not job:
        return {
            "tone": "you",
            "title": "What do you want done?",
            "text": "Describe your task below (type @ to attach files, / for commands). Nothing changes until you approve the plan.",
            "actions": [],
        }
    p = job.get("phase")
    spec = job.get("spec") or {}
    files = ", ".join(spec.get("files") or []) or "the approved files"
    stop_btn = {"id": "btn_stop", "label": "Stop [Ctrl+X]", "action": "stop", "primary": False}
    steer_btn = {"id": "btn_steer", "label": "Steer [Ctrl+S]", "action": "steer_hint", "primary": False}

    if p == "Planning":
        return {"tone": "work", "title": "Planner is analyzing the project", "text": "Read-only turn — nothing can change yet. Type below to ask a side question while it works.", "actions": [stop_btn, steer_btn]}
    if p == "Discussing":
        return {"tone": "work", "title": "Planner is answering you", "text": "Streaming reply live below.", "actions": [stop_btn]}
    if p == "Executing":
        return {"tone": "work", "title": "Builder is editing approved files", "text": f"Scoped strictly to: {files}. Every other write is refused and undone.", "actions": [stop_btn, steer_btn]}
    if p == "Checking":
        return {"tone": "work", "title": "Harness is running the independent check", "text": job.get("check_cmd") or "", "actions": [stop_btn]}
    if p == "Reviewing":
        return {"tone": "work", "title": "LiH is verifying against sealed rules", "text": "Deterministic OPA gate evaluation in progress.", "actions": [stop_btn]}
    if p == "Plan needs input":
        return {"tone": "you", "title": "Planner has a question for you", "text": (job.get("blocker") or "") + " Type your answer below.", "actions": []}
    if p == "Plan ready":
        if not spec:
            return {"tone": "you", "title": "No usable plan yet", "text": "Describe what you want below so the planner can write a scoped plan.", "actions": []}
        if gate_missing(job):
            if job.get("gate_draft"):
                return {
                    "tone": "you",
                    "title": "Review & attach sealed rules",
                    "text": "Inspect the proposed checks in Tab [4] Rules & LiH, then attach them before approving the build.",
                    "actions": [{"id": "btn_attach_gate", "label": "Attach Rules [Ctrl+G]", "action": "bind_gate", "binding": job["gate_draft"], "primary": True}],
                }
            return {
                "tone": "you",
                "title": "Sealed rules required first",
                "text": "Prepare sealed verification rules with the planner before the builder can start.",
                "actions": [{"id": "btn_prepare_gate", "label": "Prepare Rules [Ctrl+G]", "action": "prepare_gate", "primary": True}],
            }
        return {
            "tone": "you",
            "title": "Plan ready · review & approve",
            "text": f"Builder scope: {files}. Press Ctrl+Y (or type 'yes') to start, Ctrl+T to edit check, or type feedback.",
            "actions": [
                {"id": "btn_approve", "label": "Approve & Build [Ctrl+Y]", "action": "execute", "primary": True},
                {"id": "btn_edit_check", "label": "Edit Check [Ctrl+T]", "action": "edit_check", "primary": False},
            ],
        }
    if p == "Worker blocked":
        asked = ((job.get("auto") or {}).get("asked_programs") or [])
        if asked:
            prog_list = ", ".join(asked)
            return {
                "tone": "you",
                "title": f"Builder asks to run: {prog_list}",
                "text": "Refused because it wasn't listed in the plan. Allow it to retry the build, or let the planner revise.",
                "actions": [
                    {"id": "btn_allow", "label": f"Allow {prog_list} [Ctrl+A]", "action": "allow", "primary": True},
                    {"id": "btn_resolve", "label": "Fix Plan [Ctrl+R]", "action": "resolve", "primary": False},
                ],
            }
        return {
            "tone": "bad",
            "title": "Builder stopped with a blocker",
            "text": job.get("blocker") or "Read the builder report below.",
            "actions": [{"id": "btn_resolve", "label": "Let Planner Fix [Ctrl+R]", "action": "resolve", "primary": True}],
        }
    if p == "Check failed":
        return {
            "tone": "bad",
            "title": "Independent check failed",
            "text": job.get("blocker") or progress.get("failure") or plain_error(job.get("error")),
            "actions": [
                {
                    "id": "btn_fix_check",
                    "label": "Let Planner Fix [Ctrl+R]",
                    "action": "resolve" if job.get("blocker") else "revise",
                    "note": f"The check failed: {progress.get('failure') or job.get('error') or 'see activity'}. Find out why and deliver a corrected plan.",
                    "primary": True,
                },
                {"id": "btn_recheck", "label": "Re-run Check [F5]", "action": "check", "primary": False},
            ],
        }
    if p == "Worker finished":
        if job.get("check_cmd") or job.get("authority"):
            return {"tone": "you", "title": "Built · not checked yet", "text": "Review the diff in Tab [2] or run the check.", "actions": [{"id": "btn_recheck", "label": "Run Check [F5]", "action": "check", "primary": True}]}
        return {"tone": "done", "title": "Built", "text": "Review the builder report and Diff [Alt+2], or type a follow-up request.", "actions": []}
    if p == "Check passed":
        return {"tone": "done", "title": "Done · independent check passed", "text": "Review the diff in Tab [2] or type a follow-up change below.", "actions": []}
    if p == "Gate DONE":
        return {"tone": "done", "title": "Done & Verified (LiH receipt issued)", "text": "Inspect the receipt in Tab [4] or type a new request below.", "actions": []}
    if p == "Gate BLOCKED":
        return {
            "tone": "bad",
            "title": "Verification failed · sealed rule blocked",
            "text": "Inspect the failed rules in Tab [4], then let the planner revise the plan.",
            "actions": [
                {
                    "id": "btn_fix_gate",
                    "label": "Let Planner Fix [Ctrl+R]",
                    "action": "revise",
                    "note": "The result failed the sealed rules. Find out which rule failed and why, and deliver a corrected plan.",
                    "primary": True,
                }
            ],
        }
    if p == "Gate ERROR":
        return {"tone": "bad", "title": "Verification could not run", "text": plain_error(job.get("error")), "actions": [{"id": "btn_recheck", "label": "Retry Verification [F5]", "action": "check", "primary": True}]}
    return {
        "tone": "bad",
        "title": "You stopped this turn" if p == "Stopped" else "Last step did not finish",
        "text": plain_error(job.get("error")) or "Inspect Activity [Alt+3] and retry.",
        "actions": [{"id": "btn_retry", "label": "Try Again [Ctrl+R]", "action": "revise", "note": TRY_AGAIN, "primary": True}],
    }


def project_message(m: dict, job: dict | None) -> dict:
    """Format one stored conversation message consistently with project.js."""
    text = m.get("text") or ""
    role = m.get("role") or ""
    if role == "You":
        who, kind = "You", "user"
    elif role.startswith("Worker"):
        who, kind = role.replace("Worker", "Builder", 1), "builder"
    elif role == "Harness":
        first = text.splitlines()[0] if text else ""
        short = first[:220] + "…" if len(first) > 220 else first
        return {"who": "Harness", "kind": "note", "text": short, "full": text}
    else:
        who, kind = f"Planner · {role}", "agent"

    if kind == "user" and text.startswith("Investigate this blocker"):
        return {"who": who, "kind": "note", "text": "You asked the planner to investigate and fix the plan.", "full": text}
    if kind == "user" and text.startswith("Prepare the verification gate"):
        return {"who": who, "kind": "note", "text": "You asked the planner to prepare sealed verification rules.", "full": text}
    if kind == "user" and text == TRY_AGAIN:
        return {"who": who, "kind": "note", "text": "You asked the planner to try again.", "full": text}
    if kind != "user" and re.search(r"\nFiles: [^\n]*\nAcceptance:", text):
        same = text == (job or {}).get("plan")
        return {"who": who, "kind": "note", "text": "Delivered the current plan (shown in Plan Card)." if same else "Delivered an earlier plan revision.", "full": text}
    cut = -1 if kind == "user" else (re.search(r'```json|\{\s*"(?:goal|needs_input|eh_gate)"', text).start() if re.search(r'```json|\{\s*"(?:goal|needs_input|eh_gate)"', text) else -1)
    if cut > 0:
        return {"who": who, "kind": kind, "text": text[:cut].strip(), "full": text}
    return {"who": who, "kind": kind, "text": text, "full": text}

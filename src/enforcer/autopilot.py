"""Deterministic Unattended Autopilot (`/auto` and `/goal N`).

Nothing here judges acceptance. The independent check command and the deterministic law engine do.
Autopilot only chooses the next legal command from a fixed table and halts on ambiguity,
budget exhaustion, or repeated failure signatures.
"""

from __future__ import annotations

import re
from typing import Any

BUSY_PHASES = {"Planning", "Discussing", "Executing", "Checking", "Reviewing"}
DONE_PHASES = {"Check passed", "Gate DONE"}
RETRY_WAITS = (20, 60, 180, 600, 1800, 1800)
SAME_FAILURE_LIMIT = 4


def failure_signature(phase: str, text: str) -> str:
    """Two failures match when they differ only in numbers."""
    return phase + "|" + re.sub(r"\d+", "#", " ".join((text or "").lower().split()))[:240]


def decide(job: dict[str, Any], now: float, rules: tuple[dict[str, Any], ...] = ()) -> dict[str, Any] | None:
    """Return next legal autopilot command, or None if idle/busy/waiting/halted."""
    mode = job.get("mode") or ""
    phase = job.get("phase") or ""
    auto = job.get("auto") or {}
    if not mode or phase in BUSY_PHASES:
        return None
    revision = int(job.get("revision", 0))
    if (auto.get("halted") or {}).get("revision") == revision or float(auto.get("wait_until", 0.0)) > now:
        return None

    goal = mode == "goal"
    attempts = int(auto.get("attempts", 0))
    budget = int(auto.get("max_rounds", 8 if goal else 1))
    reason = (job.get("blocker") or job.get("error") or "").strip()

    def halt(why: str) -> dict[str, Any]:
        return {
            "action": "autopilot",
            "patch": {"halted": {"why": why, "revision": revision, "at": now}},
            "event": f"Automatic mode stopped · {why}",
        }

    def replan(note: str, cause: str, **patch: Any) -> dict[str, Any]:
        return {
            "action": "revise",
            "note": note[:6000],
            "cause": cause,
            "patch": patch,
            "event": f"Automatic decision · {cause}",
        }

    # Terminal success.
    if phase in DONE_PHASES or (phase == "Worker finished" and not goal):
        if auto.get("reached") == revision:
            return None
        verified = phase in DONE_PHASES
        if verified and goal:
            msg = "Goal reached"
        elif verified:
            msg = "Check passed"
        else:
            msg = "Built (no check command configured)"
        return {
            "action": "autopilot",
            "patch": {"reached": revision, "verified": verified, "retries": 0},
            "event": f"Automatic mode finished · {msg}",
        }

    # Plan ready -> attach gate / require check / execute.
    if phase == "Plan ready":
        spec = job.get("spec")
        if not spec:
            return replan(f"No usable plan delivered: {reason}", "No usable plan · asking again")
        if (job.get("gate_required") or spec.get("requires_gate")) and not job.get("authority"):
            draft = job.get("gate_draft")
            if draft:
                return {
                    "action": "bind_gate",
                    "authority": draft["authority"],
                    "pin": draft["pin"],
                    "event": "Automatic decision · attaching prepared sealed rules",
                }
            if int(auto.get("gate_tries", 0)) >= 2:
                return halt("Planner could not prepare required sealed rules in two tries.")
            return {
                "action": "prepare_gate",
                "patch": {"gate_tries": int(auto.get("gate_tries", 0)) + 1},
                "event": "Automatic decision · preparing sealed rules",
            }
        if goal and not job.get("check_cmd") and not job.get("authority"):
            if int(auto.get("check_asks", 0)) >= 2:
                return halt("Goal mode requires a check command or sealed rules.")
            return replan(
                "Goal mode requires a check command that exits 0 only when the goal is met.",
                "Plan lacked check command",
                check_asks=int(auto.get("check_asks", 0)) + 1,
            )
        if goal and attempts >= budget:
            return halt(f"All {budget} build attempts used without reaching goal.")
        return {
            "action": "execute",
            "worker": auto.get("worker") or job.get("worker") or "codex",
            "check": job.get("check_cmd") or "",
            "patch": {"attempts": attempts + 1, "gate_tries": 0, "check_asks": 0, "retries": 0},
            "event": f"Automatic decision · build attempt {attempts + 1}" + (f" of {budget}" if goal else ""),
        }

    # Failure / blocked in goal mode -> signature check + replan.
    if phase in ("Check failed", "Gate BLOCKED", "Worker blocked"):
        if not goal:
            return halt(f"Automatic pass ended in phase '{phase}'.")
        if attempts >= budget:
            return halt(f"All {budget} build attempts used ({phase}).")
        sig = failure_signature(phase, reason)
        prev_sigs = list(auto.get("signatures") or [])
        prev_sigs.append(sig)
        same_count = sum(1 for s in prev_sigs if s == sig)
        if same_count >= SAME_FAILURE_LIMIT:
            return halt(f"Same failure repeated {same_count} times: {reason[:160]}")
        drop_sessions = (same_count == 3) or (attempts > 0 and attempts % 10 == 0)
        return replan(
            f"Attempt {attempts} ended with {phase}: {reason}",
            f"Replanning after {phase}",
            signatures=prev_sigs[-20:],
            drop_sessions=drop_sessions,
        )

    # Provider / transient failure -> exponential backoff.
    if phase in ("Failed", "Interrupted"):
        retries = int(auto.get("retries", 0))
        limit = 12 if goal else 4
        if retries >= limit:
            return halt(f"Provider failures exceeded retry limit ({limit}).")
        wait = RETRY_WAITS[min(retries, len(RETRY_WAITS) - 1)]
        return {
            "action": "autopilot",
            "patch": {"retries": retries + 1, "wait_until": now + wait},
            "event": f"Automatic retry · waiting {wait}s before retry {retries + 1}/{limit}",
        }

    return None

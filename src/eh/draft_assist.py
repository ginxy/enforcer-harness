"""Native Hermes-free operator assistant for inspecting LiH runs, blockers, and drafts.

Replaces the legacy `ehar chat` / `ehar --ask` Hermes subprocess path by invoking
one of the operator's installed subscription CLIs (read-only in an empty temp dir)
against the live Operator inspection payload.
"""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from eh.task_desk import invoke, lanes


SYSTEM_BRIEF = (
    "You are the Enforcer Harness operator assistant. Answer concisely and accurately "
    "based strictly on the recorded Logic-in-Harness (LiH) run evidence, teeth table, "
    "and sealed authority below. You cannot issue PASS or weaken a sealed rule; only "
    "the independent LiH gate issues verification verdicts."
)


def pick_assistant_lane(preferred: str | None = None) -> str:
    available = [row["id"] for row in lanes() if row.get("installed")]
    if not available:
        raise RuntimeError(
            "No supported subscription CLI (agy, grok, codex, claude) is installed on PATH."
        )
    if preferred and preferred in available:
        return preferred
    return available[0]


def compact_context(inspect_data: dict) -> dict:
    """Keep only high-signal fields so one-shot assistant queries stay fast and focused."""
    rules = [
        {
            "id": r.get("id"),
            "status": r.get("status"),
            "statement": r.get("statement"),
            "detail": r.get("detail") or r.get("reason") or "",
        }
        for r in inspect_data.get("rules", [])
    ]
    teeth = [
        {"id": t.get("id"), "status": t.get("status"), "program": t.get("program")}
        for t in inspect_data.get("teeth", [])
    ]
    return {
        "run": inspect_data.get("run"),
        "phase": (inspect_data.get("controller") or {}).get("phase"),
        "authority_pin": inspect_data.get("authority_pin"),
        "rules": rules,
        "teeth": teeth,
        "draft_count": len(inspect_data.get("drafts") or []),
        "routes": list((inspect_data.get("routes") or {}).keys()),
    }


def ask_assistant(
    operator,
    run: str,
    question: str,
    *,
    lane: str | None = None,
    invoker=invoke,
) -> dict:
    """Ask an installed subscription lane a question about an inspected LiH run."""
    if not (question or "").strip():
        raise ValueError("Enter a question to ask the operator assistant.")
    chosen = pick_assistant_lane(lane)
    inspected = operator.execute(run, "inspect", {})
    context = compact_context(inspected)
    prompt = (
        f"{SYSTEM_BRIEF}\n\n"
        f"Recorded evidence for run '{run}':\n"
        f"```json\n{json.dumps(context, indent=2)}\n```\n\n"
        f"Operator question: {question.strip()}\n"
    )
    with TemporaryDirectory(prefix="eh-assist-") as temp_dir:
        reply = invoker(chosen, prompt, Path(temp_dir))
    return {
        "run": run,
        "lane": chosen,
        "phase": context["phase"],
        "answer": (reply or "").strip(),
    }

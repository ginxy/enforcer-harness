"""Presentation shared by the terminal and browser. Never infers success from model text."""

QUESTIONS = ("What do you want accomplished?", "What will change?",
             "What is happening?", "Did it work?")


def task_guide(task):
    if not task:
        return dict(stage=0, question=QUESTIONS[0], evidence="", manual=[], progress="")
    phase = task.get("phase")
    result = phase in {"Worker finished", "Check passed", "Gate DONE", "Check failed", "Gate BLOCKED"}
    stage = 3 if result else 1 if phase == "Plan ready" else 2
    draft = (task.get("auto") or {}).get("gate_draft") or {}
    pinned = draft.get("pin") and draft["pin"] == task.get("authority_pin")
    manual = (draft.get("manual") or []) if pinned else []
    evidence = []
    if phase == "Worker finished":
        evidence.append("The current check has not run." if task.get("check_cmd") else
                        "The builder finished without an independent check.")
    if phase in ("Check failed", "Gate BLOCKED"):
        evidence.append(task.get("error" if phase == "Check failed" else "blocker") or phase)
    if phase in ("Check passed", "Gate DONE", "Gate BLOCKED") and task.get("check_cmd"):
        prefix = f"Check `{task['check_cmd']}`: "
        for message in reversed(task.get("messages") or []):
            if (message.get("role") == "Harness" and message.get("round") == task.get("round")
                    and message.get("text", "").startswith(prefix)):
                evidence.append(message["text"])
                break
    if phase == "Gate DONE":
        events = task.get("events") or []
        if events:
            evidence.append(events[-1]["message"])
        evidence.append(f"Verified gate: {task.get('authority_pin') or 'sealed rules'}")
    progress = (task.get("events") or [{}])[-1].get("message", "")
    return dict(stage=stage, question=QUESTIONS[stage], evidence="\n".join(evidence),
                manual=manual, progress=progress)

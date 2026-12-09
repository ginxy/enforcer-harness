"""Portable folder binding and readable task records in a dedicated planning workspace."""

import json
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile


MARKER = "enforcer-project.json"
PROTOCOL = 13


def read_binding(folder):
    path = Path(folder) / MARKER
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or data.get("format") != "enforcer-project-v1":
        raise ValueError(f"Unrecognized project binding in {path}")
    if not all(
        isinstance(data.get(k), str) and Path(data[k]).is_absolute()
        for k in ("project", "demo")
    ):
        raise ValueError(f"Invalid folder paths in {path}")
    return data


def bind_folder(workspace, project, demo):
    workspace.mkdir(parents=True, exist_ok=True)
    if read_binding(workspace):
        return  # Shared stores keep their original default project.
    record = dict(format="enforcer-project-v1", project=str(project), demo=str(demo))
    try:
        with (workspace / MARKER).open("x", encoding="utf-8") as stream:
            json.dump(record, stream, indent=2)
    except FileExistsError:
        pass


def write_task_record(workspace, job):
    binding = read_binding(workspace)
    if not binding or Path(binding["project"]) != Path(job["project"]):
        return None
    path = workspace / ("Task-" + job["id"] + ".md")
    parts = [
        "# Project task",
        job["task"],
        "## Session",
        f"Editable project folder: `{job['project']}`\n\nPlanning folder: `{workspace}`",
        f"Task ID: `{job['id']}`\n\nOrchestrator: {job['lane']}\n\nRecorded phase: {job['phase']}",
        "Open PowerShell here and run `ehar` to see live activity or send a correction.",
    ]
    if job.get("mode"):
        auto = job.get("auto") or {}
        parts.extend(["## How it runs",
                      ("Goal mode. The harness repeats plan, build and check until the check passes. "
                       f"Build attempts used: {auto.get('attempts', 0)} of {auto.get('max_rounds', 1)}."
                       if job["mode"] == "goal" else
                       "Automatic mode. One pass. The harness approves the plan and runs the build and the check.")
                      + (f"\n\nMeasured by: `{auto['check']}`" if auto.get("check") else "")
                      + (f"\n\nStopped: {auto['halted']['why']}"
                         if (auto.get("halted") or {}).get("revision") == job.get("revision") else "")])
    if len(job.get("rounds") or []) > 1:
        parts.extend(["## Rounds", "\n".join(
            f"{r['round']}. {r['outcome'] or job['phase']} · started by: {r['cause']}"
            + (f" · {r['detail']}" if r["detail"] else "") for r in job["rounds"])])
    notes = [
        m["text"]
        for m in job["messages"]
        if m["role"] == "You" and m["text"] != job["task"] and m.get("channel") != "chat"
    ]
    if notes:
        parts.extend(["## Operator messages", "\n\n".join(notes)])
    if job.get("gate_required") and not job["authority"]:
        parts.extend(
            [
                "## Outstanding setup",
                "A pinned gate is required. Attach the sealed authority and its independently approved manifest digest before starting the worker.",
            ]
        )
    approval = job.get("approval")
    if approval:
        stamp = datetime.fromtimestamp(
            approval["approved_at"], timezone.utc
        ).isoformat()
        parts.extend(
            [
                "## Recorded worker approval",
                f"The operator approved {approval['worker']} for this plan at {stamp}.",
                "Approved file scope:\n\n"
                + "\n".join(
                    "- `" + f + "`"
                    for f in (approval.get("spec") or {}).get("files", [])
                ),
            ]
        )
        if job["authority"]:
            parts.append(
                "Gate attachment and worker approval are complete. Earlier requests for these two steps in the plan and review notes were recorded before approval. The independent check, gate verdict and human review have their own outcomes."
            )
    parts.extend(
        [
            "## Plan as proposed",
            job["plan"] or "Awaiting the orchestrator’s proposed plan.",
        ]
    )
    if job.get("gate_draft"):
        draft = job["gate_draft"]
        parts.extend(
            [
                "## Prepared verification",
                f"Sealed authority: `{draft['authority']}`\n\nManifest SHA-256: `{draft['pin']}`",
                "Automated conditions:\n\n```json\n"
                + json.dumps(draft["checks"], indent=2)
                + "\n```",
                "Human review recorded when the gate was proposed:\n\n"
                + "\n".join("- " + item for item in draft["manual"]),
            ]
        )
    if job.get("authority"):
        parts.extend(
            [
                "## Attached authority",
                f"`{job['authority']}`\n\nApproved digest: `{job['pin']}`",
            ]
        )
    if job["answer"]:
        parts.extend(["## Worker report", job["answer"]])
    if job.get("blocker") and job["phase"] in ("Worker blocked", "Check failed", "Plan needs input"):
        parts.extend(["## Blocker", job["blocker"]])
    if job["error"]:
        parts.extend(["## Last error", job["error"]])
    content = "\n\n".join(parts) + "\n"
    if not path.exists() or path.read_text(encoding="utf-8") != content:
        with NamedTemporaryFile(
            dir=workspace, mode="w", encoding="utf-8", delete=False
        ) as stream:
            stream.write(content)
        tmp = Path(stream.name)
        try:
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
    return str(path)

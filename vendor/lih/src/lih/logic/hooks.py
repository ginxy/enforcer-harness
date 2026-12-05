"""Copilot CLI hook handlers. They translate tool calls into facts; Rego decides."""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

from lih.logic import opa, shell
from lih.logic.workspace import Workspace

PATH_KEYS = {"path", "file_path", "filePath", "filename", "file", "target", "paths", "files"}
SHELL_KEYS = ("command", "cmd", "script")
PATCH_PATHS = re.compile(r"^\*\*\* (?:Add|Update|Delete) File: (.+)$|^\*\*\* Move to: (.+)$", re.M)


def _args(payload: dict) -> dict:
    raw = payload.get("toolArgs", payload.get("tool_input", {}))
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            return {"<raw>": raw}
    return raw if isinstance(raw, dict) else {"<raw>": raw}


def _paths(args: dict) -> list[str]:
    found: list[str] = []
    for key, value in args.items():
        if key in PATH_KEYS:
            if isinstance(value, str):
                found.append(value)
            elif isinstance(value, list):
                found.extend(v for v in value if isinstance(v, str))
        if isinstance(value, str):
            for match in PATCH_PATHS.finditer(value):
                found.append((match.group(1) or match.group(2)).strip())
    return found


def _log(ws: Workspace, record: dict) -> None:
    with (ws.state_dir / "actions.jsonl").open("a") as handle:
        handle.write(json.dumps(record, sort_keys=True, default=str) + "\n")


def _brief(args: dict) -> dict:
    out = {}
    for key, value in args.items():
        if isinstance(value, str) and len(value) > 300:
            value = value[:300] + f"… ({len(value)} chars)"
        out[key] = value
    return out


def action_input(ws: Workspace, payload: dict) -> dict:
    state = ws.state()
    tool = str(payload.get("toolName", payload.get("tool_name", "")))
    args = _args(payload)
    cwd = Path(payload.get("cwd") or ws.candidate)
    document: dict = {
        "tool": tool,
        "paths": [shell.classify(p, cwd, ws.candidate) for p in _paths(args)],
        "context": {
            "active": state["active"],
            "scope_globs": state.get("scope_globs", []),
            "protected": ws.protected(),
        },
    }
    command = next((args[k] for k in SHELL_KEYS if isinstance(args.get(k), str)), None)
    if command is not None:
        document["shell"] = shell.parse(command, cwd, ws.candidate)
    else:
        document["shell"] = {"error": "no command", "flags": {}, "segments": [], "redirects": []}
    return document


def pre_tool_use(ws: Workspace, payload: dict) -> dict:
    document = action_input(ws, payload)
    decision = opa.evaluate("data.lih.v2.actions.decision", document, ws.rego)
    _log(
        ws,
        {
            "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "session": payload.get("sessionId"),
            "agent": payload.get("agentId"),
            "tool": document["tool"],
            "args": _brief(_args(payload)),
            "allow": decision["allow"],
            "reasons": decision["reasons"],
            "active": document["context"]["active"],
        },
    )
    if decision["allow"]:
        return {}
    return {
        "permissionDecision": "deny",
        "permissionDecisionReason": "LiH: " + "; ".join(decision["reasons"]),
    }


MAX_STOP_BLOCKS = 5


def agent_stop(ws: Workspace, payload: dict) -> dict:
    stop = opa.evaluate("data.lih.v2.work.stop", ws.work_input(ws.state()), ws.rego)
    _log(
        ws,
        {
            "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "session": payload.get("sessionId"),
            "tool": "<agentStop>",
            "allow": stop["allow"],
            "reasons": [stop["reason"]],
        },
    )
    if stop["allow"]:
        return {}
    # A session that keeps stopping without acceptance is released; drive then submits for it
    # and the rejection costs an attempt, so the budget still ends in escalation.
    path = ws.state_dir / "stop_blocks.json"
    counts = json.loads(path.read_text()) if path.is_file() else {}
    session = str(payload.get("sessionId"))
    counts[session] = counts.get(session, 0) + 1
    path.write_text(json.dumps(counts, indent=1))
    if counts[session] > MAX_STOP_BLOCKS:
        return {}
    return {"decision": "block", "reason": "LiH: " + stop["reason"]}


def session_start(ws: Workspace, payload: dict) -> dict:
    state = ws.state()
    work = ws.work(state)
    accepted = len(ws.accepted(state))
    text = [
        f"LiH governs this repository ({ws.bundle.map['name']}: {accepted}/"
        f"{len(ws.bundle.features)} features accepted, state {work['state']}).",
        "Read AGENTS.md first. The engine decides what to build and judges it; follow ./lih.",
    ]
    if state["active"]:
        text.append(f"Active feature: {state['active']}. Run ./lih next to print its work package.")
    _log(
        ws,
        {
            "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "session": payload.get("sessionId"),
            "tool": "<sessionStart>",
            "allow": True,
            "reasons": [],
        },
    )
    return {"additionalContext": "\n".join(text)}


HANDLERS = {
    "pre-tool-use": pre_tool_use,
    "agent-stop": agent_stop,
    "session-start": session_start,
}


def main(event: str, state_dir: Path) -> int:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
        ws = Workspace(state_dir)
        result = HANDLERS[event](ws, payload)
    except Exception as exc:  # fail closed for tool use, open for stop/start
        if event == "pre-tool-use":
            result = {
                "permissionDecision": "deny",
                "permissionDecisionReason": f"LiH hook error ({type(exc).__name__}: {exc})",
            }
        else:
            result = {}
    sys.stdout.write(json.dumps(result))
    return 0

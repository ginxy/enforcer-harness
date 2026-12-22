"""Fail-closed PreToolUse hook for `agy` and `claude` subscription CLI sessions.

Reads EHAR_POLICY JSON, judges the incoming stdin tool payload via `Policy.judge_tool`,
and returns an explicit deny on ANY parse, missing-policy, or runtime error.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

# Ensure package import works even under `python -I`.
_SRC = str(Path(__file__).resolve().parents[1])
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from enforcer.policy import Policy  # noqa: E402


def _deny(flavor: str, reason: str) -> dict[str, Any]:
    if flavor == "claude":
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }
    return {"decision": "deny", "reason": reason}


def _allow(flavor: str, reason: str) -> dict[str, Any]:
    if flavor == "claude":
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "allow",
                "permissionDecisionReason": reason,
            }
        }
    return {"decision": "allow", "reason": reason}


def evaluate_hook(flavor: str, payload: dict[str, Any], policy_path: str) -> dict[str, Any]:
    if not policy_path or not Path(policy_path).is_file():
        return _deny(flavor, "Refused by Enforcer Harness: EHAR_POLICY missing or unreadable.")
    try:
        policy = Policy.load(policy_path)
        if flavor == "claude":
            tool_name = str(payload.get("tool_name") or "")
            tool_args = payload.get("tool_input") or {}
        else:
            tc = payload.get("toolCall") or payload
            tool_name = str(tc.get("name") or payload.get("tool_name") or "")
            tool_args = tc.get("args") or tc.get("arguments") or payload.get("tool_input") or {}
        if not isinstance(tool_args, dict):
            return _deny(flavor, "Refused by Enforcer Harness: malformed tool arguments.")
        verdict = policy.judge_tool(tool_name, tool_args, flavor=flavor)
        _log_decision(policy_path, tool_name, tool_args, verdict.allowed, verdict.reason)
        return _allow(flavor, verdict.reason) if verdict.allowed else _deny(flavor, verdict.reason)
    except Exception as exc:
        return _deny(flavor, f"Refused by Enforcer Harness: internal hook error ({type(exc).__name__}).")


def _log_decision(policy_path: str, tool_name: str, tool_args: dict[str, Any], ok: bool, reason: str) -> None:
    """One JSON line per decision, read by the live session so the operator sees what was refused."""
    target = ""
    for key, value in tool_args.items():
        if isinstance(value, str) and value and re.search(r"path|file|command|cmdline|target", key, re.I):
            target = value
            break
    try:
        with open(policy_path + ".log", "a", encoding="utf-8") as log:
            log.write(json.dumps({"ok": ok, "tool": tool_name, "target": target[:300], "reason": reason[:500]}) + "\n")
    except OSError:
        pass


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    flavor = args[0] if args else "agy"
    policy_path = os.environ.get("EHAR_POLICY", "")
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        if not isinstance(payload, dict):
            reply = _deny(flavor, "Refused by Enforcer Harness: stdin JSON was not an object.")
        else:
            reply = evaluate_hook(flavor, payload, policy_path)
    except Exception as exc:
        reply = _deny(flavor, f"Refused by Enforcer Harness: hook parse error ({type(exc).__name__}).")
    sys.stdout.write(json.dumps(reply) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

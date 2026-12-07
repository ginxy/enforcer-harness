"""Before-tool hook the harness registers with agy and claude. It answers allow or deny for one tool call.

The CLI starts this file as its own process for every tool call. A session the harness
started carries EHAR_POLICY, the path of the turn's policy file. Any failure here is a deny.
"""

import json
import os
import sys
import time
from pathlib import Path


def answer(flavor, ok, reason):
    if flavor == "claude":
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                       "permissionDecision": "allow" if ok else "deny",
                                       "permissionDecisionReason": reason}}
    return {"decision": "allow" if ok else "deny", "reason": reason}


def main():
    flavor = sys.argv[1] if len(sys.argv) > 1 else "agy"
    policy_file = os.environ.get("EHAR_POLICY")
    if not policy_file:
        # Not a harness session: a hook entry left behind must not decide for the user's own work.
        print(json.dumps({} if flavor == "claude" else {"decision": "ask"}))
        return
    name, target = "?", ""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from eh.policy import Policy

        policy = Policy.load(policy_file)
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        if flavor == "claude":
            name, arguments = payload["tool_name"], payload.get("tool_input") or {}
            ok, reason = policy.claude(name, arguments)
        else:
            call = payload["toolCall"]
            name, arguments = call["name"], call.get("args") or {}
            ok, reason = policy.agy(name, arguments)
        target = str(arguments.get("CommandLine") or arguments.get("command") or arguments.get("Path")
                     or arguments.get("file_path") or arguments.get("TargetFile") or "")[:400]
    except Exception as exc:  # A broken hook must refuse, never wave a tool through.
        ok, reason = False, f"Refused by Enforcer Harness: the request could not be evaluated ({type(exc).__name__})."
    try:
        with open(policy_file + ".log", "a", encoding="utf-8") as log:
            log.write(json.dumps({"t": time.time(), "tool": name, "target": target, "ok": ok, "reason": reason}) + "\n")
    except OSError:
        pass
    print(json.dumps(answer(flavor, ok, reason)))


if __name__ == "__main__":
    main()

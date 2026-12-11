"""Controllable JSON-RPC 2.0 ACP provider for real end-to-end Enforcer Harness tests.

Invoked via a temporary `grok.cmd` shim on PATH so the full real stack executes:
EnforcerTuiApp -> cockpit.py (HTTP + SSE) -> Runs (SQLite) -> project_job.py
(run & concurrent ask) -> autopilot.tick -> Policy -> Snapshot -> this ACP wire.
"""
from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time
from pathlib import Path

INBOX: queue.Queue[dict | None] = queue.Queue()
CANCELLED = threading.Event()
NEXT_REQ_ID = 500


def _stdin_reader() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if msg.get("method") == "session/cancel":
            CANCELLED.set()
        INBOX.put(msg)
    INBOX.put(None)


def send(message: dict) -> None:
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def emit_text(session_id: str, text: str) -> None:
    send(
        {
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "sessionId": session_id,
                "update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text}},
            },
        }
    )


def request_perm(session_id: str, kind: str, raw: dict) -> str:
    global NEXT_REQ_ID
    req_id = NEXT_REQ_ID
    NEXT_REQ_ID += 1
    send(
        {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": "session/request_permission",
            "params": {
                "sessionId": session_id,
                "toolCall": {"toolCallId": f"tc-{req_id}", "kind": kind, "title": kind, "rawInput": raw},
                "options": [
                    {"optionId": "yes", "kind": "allow_once"},
                    {"optionId": "no", "kind": "reject_once"},
                ],
            },
        }
    )
    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline:
        try:
            msg = INBOX.get(timeout=0.1)
        except queue.Empty:
            continue
        if msg is None:
            return "no"
        if msg.get("id") == req_id and "result" in msg:
            return msg["result"].get("outcome", {}).get("optionId", "no")
        if msg.get("method") == "session/cancel":
            CANCELLED.set()
            return "no"
    return "no"


def extract_prompt(params: dict) -> str:
    blocks = params.get("prompt") or []
    parts = []
    for blk in blocks:
        if isinstance(blk, dict) and blk.get("type") == "text":
            parts.append(str(blk.get("text") or ""))
        elif isinstance(blk, str):
            parts.append(blk)
    return "\n".join(parts)


def bump_counter(counter_file: str) -> int:
    p = Path(counter_file)
    try:
        n = int(p.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        n = 0
    n += 1
    p.write_text(str(n), encoding="utf-8")
    return n


def wait_for_release(started_file: str, release_file: str, timeout: float = 15.0) -> bool:
    if started_file:
        Path(started_file).write_text("started", encoding="utf-8")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if CANCELLED.is_set():
            return False
        if release_file and Path(release_file).exists():
            return True
        time.sleep(0.05)
    return True


def handle_prompt(session_id: str, prompt: str, scenario: dict) -> str:
    CANCELLED.clear()
    cwd = Path.cwd()
    kind = scenario.get("scenario", "")

    # 1. Concurrent mid-task `ask` question to the orchestrator
    if "while a task is running" in prompt.lower() or "what step are you working on" in prompt.lower():
        reply = scenario.get("ask_reply", "Currently executing step 1 on the approved file; everything is on track.")
        emit_text(session_id, reply)
        return "end_turn"

    # 2. Builder (write) turn
    if "Implement this operator-approved plan" in prompt:
        if scenario.get("build_started_file") and scenario.get("build_release_file"):
            emit_text(session_id, "Starting scoped build step 1... ")
            if not wait_for_release(scenario["build_started_file"], scenario["build_release_file"]):
                return "cancelled"

        if kind == "plan_revise_build_undo":
            # Allowed edit to greeting.txt
            ok = request_perm(session_id, "edit", {"file_path": "greeting.txt"})
            if ok == "yes":
                (cwd / "greeting.txt").write_text("Hello World\n", encoding="utf-8")
            # Unauthorized ACP edit (refused by Policy!)
            _ = request_perm(session_id, "edit", {"file_path": "sneaky.txt"})
            # Also simulate rogue direct disk write so Snapshot proves it puts it back into undone/
            (cwd / "sneaky.txt").write_text("unauthorized agent write\n", encoding="utf-8")
            emit_text(session_id, "Updated greeting.txt with Hello World.")
            return "end_turn"

        if kind == "concurrent_ask":
            ok = request_perm(session_id, "edit", {"file_path": "build_target.txt"})
            if ok == "yes":
                (cwd / "build_target.txt").write_text("DONE_OK\n", encoding="utf-8")
            emit_text(session_id, "Finished writing build_target.txt.")
            return "end_turn"

        if kind == "auto_mode":
            ok = request_perm(session_id, "edit", {"file_path": "auto_result.txt"})
            if ok == "yes":
                (cwd / "auto_result.txt").write_text("AUTO_OK\n", encoding="utf-8")
            emit_text(session_id, "Wrote auto_result.txt.")
            return "end_turn"

        if kind == "goal_mode":
            attempt = bump_counter(scenario["build_counter_file"])
            ok = request_perm(session_id, "edit", {"file_path": "goal.txt"})
            if ok == "yes":
                content = "FAIL_1\n" if attempt == 1 else "PASS\n"
                (cwd / "goal.txt").write_text(content, encoding="utf-8")
            emit_text(session_id, f"Attempt {attempt}: wrote goal.txt.")
            return "end_turn"

        emit_text(session_id, "Completed build.")
        return "end_turn"

    # 3. Planner / Discussing (read-only) turn
    if kind == "steer_replan":
        if "steered_file.txt" in prompt:
            plan = {
                "goal": "Create steered_file.txt",
                "steps": ["Create steered_file.txt with steered content"],
                "files": ["steered_file.txt"],
                "obligations": ["steered_file.txt exists"],
                "check": f'"{sys.executable}" -c "import pathlib; assert pathlib.Path(\'steered_file.txt\').exists()"',
                "memory": [],
                "programs": [],
                "requires_gate": False,
                "setup": [],
            }
            emit_text(session_id, "Revised plan after your steering.\n```json\n" + json.dumps(plan) + "\n```")
            return "end_turn"
        emit_text(session_id, "Analyzing original request slowly... ")
        if not wait_for_release(scenario["plan_started_file"], scenario["plan_release_file"]):
            return "cancelled"
        plan = {
            "goal": "Create slow_orig.txt",
            "steps": ["Create slow_orig.txt"],
            "files": ["slow_orig.txt"],
            "obligations": ["slow_orig.txt exists"],
            "check": "",
            "memory": [],
            "programs": [],
            "requires_gate": False,
            "setup": [],
        }
        emit_text(session_id, "```json\n" + json.dumps(plan) + "\n```")
        return "end_turn"

    if kind == "plan_revise_build_undo":
        if "greeting.txt" in prompt.lower():
            plan = {
                "goal": "Create greeting.txt containing Hello World",
                "steps": ["Write Hello World into greeting.txt"],
                "files": ["greeting.txt"],
                "obligations": ["greeting.txt contains Hello World"],
                "check": f'"{sys.executable}" -c "import pathlib; assert \'Hello World\' in pathlib.Path(\'greeting.txt\').read_text()"',
                "memory": [],
                "programs": [],
                "requires_gate": False,
                "setup": [],
            }
            emit_text(session_id, "Updated the plan to target greeting.txt.\n```json\n" + json.dumps(plan) + "\n```")
            return "end_turn"
        if "why did you pick draft.txt" in prompt.lower():
            emit_text(session_id, "I chose draft.txt initially as a placeholder until you confirmed the final filename.")
            return "end_turn"
        plan = {
            "goal": "Create draft.txt",
            "steps": ["Write draft.txt"],
            "files": ["draft.txt"],
            "obligations": ["draft.txt exists"],
            "check": f'"{sys.executable}" -c "import pathlib; assert pathlib.Path(\'draft.txt\').exists()"',
            "memory": [],
            "programs": [],
            "requires_gate": False,
            "setup": [],
        }
        emit_text(session_id, "Proposed initial draft plan.\n```json\n" + json.dumps(plan) + "\n```")
        return "end_turn"

    if kind == "concurrent_ask":
        plan = {
            "goal": "Create build_target.txt",
            "steps": ["Write DONE_OK to build_target.txt"],
            "files": ["build_target.txt"],
            "obligations": ["build_target.txt contains DONE_OK"],
            "check": f'"{sys.executable}" -c "import pathlib; assert \'DONE_OK\' in pathlib.Path(\'build_target.txt\').read_text()"',
            "memory": [],
            "programs": [],
            "requires_gate": False,
            "setup": [],
        }
        emit_text(session_id, "Plan ready for build_target.txt.\n```json\n" + json.dumps(plan) + "\n```")
        return "end_turn"

    if kind == "auto_mode":
        plan = {
            "goal": "Create auto_result.txt",
            "steps": ["Write AUTO_OK to auto_result.txt"],
            "files": ["auto_result.txt"],
            "obligations": ["auto_result.txt contains AUTO_OK"],
            "check": f'"{sys.executable}" -c "import pathlib; assert \'AUTO_OK\' in pathlib.Path(\'auto_result.txt\').read_text()"',
            "memory": [],
            "programs": [],
            "requires_gate": False,
            "setup": [],
        }
        emit_text(session_id, "Automatic plan ready.\n```json\n" + json.dumps(plan) + "\n```")
        return "end_turn"

    if kind == "goal_mode":
        # Even if planner tries to weaken check on round 2, harness MUST keep locked --check!
        weakened_check = "echo fake_always_pass" if "FAIL_1" in prompt else scenario["goal_check"]
        plan = {
            "goal": "Make goal.txt hold PASS",
            "steps": ["Write PASS to goal.txt"],
            "files": ["goal.txt"],
            "obligations": ["goal.txt contains PASS"],
            "check": weakened_check,
            "memory": [],
            "programs": [],
            "requires_gate": False,
            "setup": [],
        }
        emit_text(session_id, "Goal plan ready.\n```json\n" + json.dumps(plan) + "\n```")
        return "end_turn"

    emit_text(session_id, "No scenario matched.")
    return "end_turn"


def main() -> None:
    threading.Thread(target=_stdin_reader, daemon=True).start()
    scenario_path = os.environ.get("EHAR_TEST_SCENARIO", "")
    scenario = json.loads(Path(scenario_path).read_text(encoding="utf-8")) if scenario_path else {}

    while True:
        msg = INBOX.get()
        if msg is None:
            break
        method = msg.get("method")
        ident = msg.get("id")
        if method == "initialize":
            send({"jsonrpc": "2.0", "id": ident, "result": {"protocolVersion": 1}})
        elif method == "session/new":
            send({"jsonrpc": "2.0", "id": ident, "result": {"sessionId": "sess-1"}})
        elif method == "session/resume":
            send({"jsonrpc": "2.0", "id": ident, "result": {}})
        elif method == "session/set_model":
            send({"jsonrpc": "2.0", "id": ident, "result": {}})
        elif method == "session/prompt":
            session_id = (msg.get("params") or {}).get("sessionId", "sess-1")
            prompt = extract_prompt(msg.get("params") or {})
            # Reload scenario on each prompt so tests can update scenario JSON dynamically
            if scenario_path and Path(scenario_path).is_file():
                scenario = json.loads(Path(scenario_path).read_text(encoding="utf-8"))
            stop_reason = handle_prompt(session_id, prompt, scenario)
            send({"jsonrpc": "2.0", "id": ident, "result": {"stopReason": stop_reason}})


if __name__ == "__main__":
    main()

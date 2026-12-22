"""Live Subscription CLI Session Adapters (`agy`, `grok`, `codex`, `claude`).

All sessions run strictly under the operator's local subscription logins (zero API keys).
Before starting `agy` or `claude`, the PreToolUse hook is self-tested with a forbidden
probe write; if the hook fails to answer `deny`, the agent is never started.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from enforcer.accounts import LANES, WORKERS, resolve_lane
from enforcer.policy import HOOK_FILE, Policy

HOOK_SCRIPT = Path(__file__).with_name("agent_hook.py")
HOOK_NAME = "enforcer-harness"
HOLDER_TTL_SECONDS = 6 * 3600


class SessionError(RuntimeError):
    pass


def hook_command(flavor: str) -> str:
    return f'"{Path(sys.executable).as_posix()}" -I "{HOOK_SCRIPT.as_posix()}" {flavor}'


def self_test_hook(flavor: str, policy_file: Path | str) -> None:
    """Self-test PreToolUse hook with a write outside the project; fail closed if not `deny`."""
    probe = (
        {"tool_name": "Write", "tool_input": {"file_path": "C:/outside-enforcer-probe.txt"}}
        if flavor == "claude"
        else {"toolCall": {"name": "write_file", "args": {"Path": "C:/outside-enforcer-probe.txt"}}}
    )
    try:
        kwargs: dict[str, Any] = {
            "input": json.dumps(probe).encode("utf-8"),
            "capture_output": True,
            "timeout": 20,
            "env": {**os.environ, "EHAR_POLICY": str(policy_file)},
        }
        if hasattr(subprocess, "CREATE_NO_WINDOW"):
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        res = subprocess.run([sys.executable, "-I", str(HOOK_SCRIPT), flavor], **kwargs)
        reply = json.loads(res.stdout.decode("utf-8"))
        decision = reply.get("decision") or reply.get("hookSpecificOutput", {}).get("permissionDecision")
    except Exception as exc:
        decision = f"error:{type(exc).__name__}"
    if decision != "deny":
        raise SessionError(f"PreToolUse safety hook failed self-test (got '{decision}'). Agent not started.")


def _agy_holders_dir(project: Path | str, holders_dir: Path | str | None = None) -> Path:
    if holders_dir is not None:
        return Path(holders_dir)
    resolved = str(Path(project).resolve())
    digest = hashlib.sha256(os.path.normcase(resolved).encode("utf-8")).hexdigest()[:16]
    base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / ".local" / "share"))
    return base / "EnforcerHarness" / "agy-hook-holders" / digest


def install_agy_hook(project: Path | str, holders_dir: Path | str | None = None) -> tuple[Path, Path]:
    target = Path(project) / HOOK_FILE
    try:
        cfg = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(cfg, dict):
            cfg = {}
    except (OSError, ValueError):
        cfg = {}
    cfg[HOOK_NAME] = {
        "PreToolUse": [
            {"matcher": "*", "hooks": [{"type": "command", "command": hook_command("agy"), "timeout": 60}]}
        ]
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    hdir = _agy_holders_dir(project, holders_dir)
    hdir.mkdir(parents=True, exist_ok=True)
    holder = hdir / f"{os.getpid()}-{uuid.uuid4().hex[:8]}.holder"
    holder.write_text(str(os.getpid()), encoding="utf-8")
    return target, holder


def remove_agy_hook(
    project: Path | str,
    holder: Path | str | None = None,
    holders_dir: Path | str | None = None,
) -> None:
    if holder is not None:
        holder_path = Path(holder)
        holder_path.unlink(missing_ok=True)
        hdir = holder_path.parent
    else:
        hdir = _agy_holders_dir(project, holders_dir)

    now = time.time()
    fresh_holders = 0
    if hdir.is_dir():
        for item in hdir.glob("*.holder"):
            try:
                if now - item.stat().st_mtime > HOLDER_TTL_SECONDS:
                    item.unlink(missing_ok=True)
                else:
                    fresh_holders += 1
            except OSError:
                continue
    if fresh_holders > 0:
        return

    target = Path(project) / HOOK_FILE
    try:
        cfg = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(cfg, dict):
            cfg.pop(HOOK_NAME, None)
            if cfg:
                target.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
            else:
                target.unlink(missing_ok=True)
    except OSError:
        pass


def invoke_headless(
    lane_key: str,
    prompt: str,
    *,
    timeout: float = 300.0,
    role: str = "planner",
    model_override: str = "",
    cli_override: str = "",
) -> dict[str, Any]:
    """Run one confined, read-only subscription CLI turn in an empty temp directory.

    Uses the exact vendor subscription flags (no API keys). Supports custom model selection
    via `model_override` or `<cli>:<model>` lane specs.
    """
    try:
        label, cli, model = resolve_lane(lane_key, role=role, model_override=model_override, cli_override=cli_override)
    except ValueError as exc:
        raise SessionError(str(exc)) from exc
    from enforcer.live import login_problem

    problem = login_problem(cli)
    if problem:
        raise SessionError(problem)
    binary = shutil.which(cli)
    if not binary:
        raise SessionError(f"Subscription CLI '{cli}' ({label}) is not installed on PATH.")

    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="ehar-headless-") as tmpdir:
        cwd = Path(tmpdir)
        stdin_bytes: bytes | None = None
        last_msg_file = cwd / "last_message.txt"

        if cli == "agy":
            argv = [binary, "--mode", "plan", "--sandbox", "--print-timeout", "240s", "--output-format", "json", "--model", model, "-p", prompt]
        elif cli == "grok":
            argv = [binary, "--permission-mode", "plan", "--no-subagents", "--model", model, "-p", prompt]
        elif cli == "claude":
            argv = [binary, "--permission-mode", "plan", "--strict-mcp-config", "--tools", "Read,Grep,Glob", "--no-session-persistence", "--model", model, "-p", prompt]
        elif cli == "codex":
            argv = [binary, "exec", "--sandbox", "read-only", "--ephemeral", "--skip-git-repo-check", "--model", model, "-o", str(last_msg_file), "-"]
            stdin_bytes = prompt.encode("utf-8")
        else:
            raise SessionError(f"Unsupported CLI: {cli}")

        kwargs: dict[str, Any] = {
            "cwd": str(cwd),
            "input": stdin_bytes,
            "capture_output": True,
            "timeout": timeout,
        }
        if hasattr(subprocess, "CREATE_NO_WINDOW"):
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        try:
            res = subprocess.run(argv, **kwargs)
        except subprocess.TimeoutExpired as exc:
            raise SessionError(f"Lane '{lane_key}' timed out after {int(timeout)}s.") from exc

        stdout = res.stdout.decode("utf-8", "replace").strip()
        stderr = res.stderr.decode("utf-8", "replace").strip()

        if cli == "agy":
            try:
                data = json.loads(stdout)
                if data.get("status") != "SUCCESS":
                    raise SessionError(f"agy status={data.get('status')}: {str(data)[:400]}")
                text = str(data.get("response") or "")
            except ValueError as exc:
                raise SessionError(f"agy returned non-JSON output (rc={res.returncode}): {stderr[-300:]}") from exc
        elif cli == "codex":
            if res.returncode != 0:
                raise SessionError(f"codex failed (rc={res.returncode}): {(stderr or stdout)[-400:]}")
            text = last_msg_file.read_text(encoding="utf-8", errors="replace").strip() if last_msg_file.is_file() else stdout
        else:
            if res.returncode != 0:
                raise SessionError(f"{cli} failed (rc={res.returncode}): {(stderr or stdout)[-400:]}")
            text = stdout

        return {
            "lane": lane_key,
            "cli": cli,
            "model": model,
            "text": text,
            "latency_s": round(time.perf_counter() - t0, 3),
        }

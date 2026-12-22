"""Loopback Daemon Lifecycle Manager (auto-start, reuse, active-work detection, clean stop)."""

from __future__ import annotations

import json
import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from enforcer import PROTOCOL_VERSION
from enforcer.autopilot import BUSY_PHASES
from enforcer.client import CockpitClient


def _probe_health(url: str, timeout: float = 0.6) -> dict[str, Any] | None:
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(f"{url.rstrip('/')}/api/health", timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data if isinstance(data, dict) else None
    except (HTTPError, URLError, ValueError, TimeoutError, OSError):
        return None


def _pick_port(preferred: int | None = None) -> int:
    candidates = [preferred] if preferred is not None else list(range(8765, 8776))
    for port in candidates:
        if port == 0:
            return 0
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return 0


def read_daemon_meta(workspace_dir: Path) -> dict[str, Any] | None:
    meta = Path(workspace_dir) / "daemon.json"
    if not meta.is_file():
        return None
    try:
        data = json.loads(meta.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def ensure_daemon(project_dir: Path, workspace_dir: Path, *, port: int | None = None) -> dict[str, Any]:
    """Reuse a healthy daemon matching project+workspace+protocol, or spawn a detached one."""
    proj = Path(project_dir).resolve()
    ws = Path(workspace_dir).resolve()
    ws.mkdir(parents=True, exist_ok=True)

    meta = read_daemon_meta(ws)
    if meta and meta.get("url") and meta.get("token"):
        health = _probe_health(str(meta["url"]))
        if (
            health
            and health.get("ok")
            and health.get("protocol") == PROTOCOL_VERSION
            and Path(str(health.get("project", ""))).resolve() == proj
            and Path(str(health.get("workspace", ""))).resolve() == ws
        ):
            return {**meta, "started_by_us": False}

    target_port = _pick_port(port)
    log_path = ws / "daemon.log"
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    cmd = [
        sys.executable,
        "-m",
        "enforcer.cli",
        "--project",
        str(proj),
        "--workspace",
        str(ws),
        "daemon",
        "--port",
        str(target_port),
    ]
    # Windows virtualenv launchers spawn a second Python process. Its PID
    # differs from Popen.pid, so identify this launch across the wrapper.
    launch_id = secrets.token_hex(16)
    with log_path.open("ab") as log_fh:
        proc = subprocess.Popen(
            cmd,
            env={**os.environ, "EHAR_DAEMON_LAUNCH_ID": launch_id},
            stdin=subprocess.DEVNULL,
            stdout=log_fh,
            stderr=log_fh,
            creationflags=creationflags if os.name == "nt" else 0,
            close_fds=True,
        )

    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"Daemon exited prematurely (code {proc.returncode}). Check {log_path}")
        meta = read_daemon_meta(ws)
        if meta and meta.get("url") and meta.get("token") and meta.get("launch_id") == launch_id:
            health = _probe_health(str(meta["url"]))
            if (health and health.get("ok") and health.get("pid") == meta.get("pid")
                    and health.get("protocol") == PROTOCOL_VERSION
                    and Path(health["project"]).resolve() == proj
                    and Path(health["workspace"]).resolve() == ws):
                return {**meta, "started_by_us": True}
        time.sleep(0.15)
    raise RuntimeError(f"Daemon did not start within 15s. Check {log_path}")


def has_active_work(info: dict[str, Any]) -> bool:
    """Return True if any task in this daemon is busy or running unattended auto/goal mode."""
    try:
        client = CockpitClient(str(info["url"]), str(info.get("token") or ""))
        snap = client.status()
        for t in snap.get("tasks") or []:
            if t.get("phase") in BUSY_PHASES:
                return True
        task = snap.get("task")
        if task:
            if task.get("phase") in BUSY_PHASES:
                return True
            mode = task.get("mode") or ""
            auto = task.get("auto") or {}
            rev = task.get("revision")
            halted = (auto.get("halted") or {}).get("revision") == rev
            reached = auto.get("reached") == rev
            if mode in ("auto", "goal") and not halted and not reached:
                return True
    except Exception:
        return False
    return False


def stop_daemon(workspace_dir: Path) -> bool:
    """Cleanly shut down a running daemon via authenticated POST /api/shutdown."""
    meta = read_daemon_meta(workspace_dir)
    if not meta or not meta.get("url") or not meta.get("token"):
        return False
    try:
        client = CockpitClient(str(meta["url"]), str(meta["token"]))
        client.shutdown()
        return True
    except Exception:
        return False

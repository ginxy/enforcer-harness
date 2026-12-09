from __future__ import annotations

import os
import signal
import subprocess
from contextlib import ExitStack
from pathlib import Path


def spawn(
    command: list[str],
    *,
    cwd: Path,
    stdout,
    stderr,
    env: dict[str, str] | None = None,
) -> subprocess.Popen:
    """Start a command in its own group. Windows has no start_new_session."""
    kwargs: dict = {}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen(
        command,
        cwd=cwd,
        stdout=stdout,
        stderr=stderr,
        env=env,
        **kwargs,
    )


def _signal_group(process: subprocess.Popen, number: int) -> None:
    # macOS answers EPERM when the group only holds an exited (zombie) leader.
    try:
        os.killpg(process.pid, number)
    except (ProcessLookupError, PermissionError):
        pass


def stop(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],
            capture_output=True,
            check=False,
        )
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)
        return
    _signal_group(process, signal.SIGTERM)
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        _signal_group(process, signal.SIGKILL)
        process.wait(timeout=3)


def run_command(
    command: list[str],
    cwd: Path,
    log: Path,
    timeout: int,
    *,
    env: dict[str, str] | None = None,
    stderr_log: Path | None = None,
) -> int:
    with log.open("wb") as stream, ExitStack() as stack:
        errors = stack.enter_context(stderr_log.open("wb")) if stderr_log else subprocess.STDOUT
        process = spawn(
            command,
            cwd=cwd,
            stdout=stream,
            stderr=errors,
            env=env,
        )
        try:
            return process.wait(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"Command exceeded its {timeout}s limit; see {log.name}") from exc
        finally:
            stop(process)

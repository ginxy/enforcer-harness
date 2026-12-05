from __future__ import annotations

import os
import signal
import subprocess
from contextlib import ExitStack
from pathlib import Path


def _signal_group(process: subprocess.Popen, number: int) -> None:
    # macOS answers EPERM when the group only holds an exited (zombie) leader.
    try:
        os.killpg(process.pid, number)
    except (ProcessLookupError, PermissionError):
        pass


def stop(process: subprocess.Popen) -> None:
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
        process = subprocess.Popen(
            command,
            cwd=cwd,
            stdout=stream,
            stderr=errors,
            start_new_session=True,
            env=env,
        )
        try:
            return process.wait(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"Command exceeded its {timeout}s limit; see {log.name}") from exc
        finally:
            stop(process)

"""Print the next new DONE or FAILED board line, then exit.

A process that stays up and only prints does not open a new session turn.
The process exiting does. Restart this watcher after each alert.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

BOARD = Path(__file__).resolve().parents[1] / "docs" / "board" / "inbox.log"
STATE = Path.home() / ".grok" / "long-running-background-tasks"
CURSOR = STATE / "eh-board.offset"
LOG = STATE / "eh-board.log"
PREFIXES = ("DONE ", "FAILED ")


def trace(message: str) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(message + "\n")


def load_offset(size: int) -> int:
    try:
        offset = int(CURSOR.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return size
    if offset < 0 or offset > size:
        return 0
    return offset


def save_offset(offset: int) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    CURSOR.write_text(str(offset), encoding="utf-8")


def main() -> int:
    BOARD.parent.mkdir(parents=True, exist_ok=True)
    BOARD.touch(exist_ok=True)
    offset = load_offset(BOARD.stat().st_size)
    save_offset(offset)
    trace(f"armed offset={offset} size={BOARD.stat().st_size}")
    while True:
        data = BOARD.read_bytes()
        if len(data) < offset:
            offset = 0
        if len(data) == offset:
            time.sleep(0.5)
            continue
        newline = data.find(b"\n", offset)
        if newline < 0:
            time.sleep(0.2)
            continue
        line = data[offset:newline].decode("utf-8", errors="replace").strip("\r")
        offset = newline + 1
        save_offset(offset)
        if line.startswith(PREFIXES):
            trace("alert " + line)
            sys.stdout.write("ACTION_REQUIRED " + line + "\n")
            sys.stdout.flush()
            return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Background Enforcer Scheduler (closes v2's 'No five-minute scheduler' gap).

Wakes immediately on event notification AND runs a periodic sweep (default 300s = 5 minutes).
The clock NEVER chooses a transition — it only invokes idempotent controller ticks.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable


class EnforcerScheduler:
    """Event-driven + periodic wake scheduler for idempotent enforcer ticks."""

    def __init__(self, tick_fn: Callable[[], Any], *, interval_seconds: float = 300.0):
        self._tick_fn = tick_fn
        self._interval = max(0.05, float(interval_seconds))
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self.tick_count = 0
        self.last_tick_at = 0.0
        self.last_error = ""

    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, name="enforcer-scheduler", daemon=True)
            self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop.set()
        self._wake.set()
        with self._lock:
            t = self._thread
        if t and t.is_alive():
            t.join(timeout=timeout)

    def notify(self) -> None:
        """Immediate wake when a new JSONL event or task state change is written."""
        self._wake.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            self._wake.wait(timeout=self._interval)
            self._wake.clear()
            if self._stop.is_set():
                break
            try:
                self._tick_fn()
                self.last_error = ""
            except Exception as exc:
                self.last_error = f"{type(exc).__name__}: {exc}"
            finally:
                self.tick_count += 1
                self.last_tick_at = time.time()

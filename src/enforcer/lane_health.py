"""Subscription Lane Health & Quota Circuit Breaker.

Tracks rate-limit / quota failures and latency per subscription lane WITHOUT account rotation.
Feeds live open/cooldown lane eligibility into the Jev `lane` consultant catalog.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

COOLDOWN_LADDER = (30.0, 120.0, 300.0, 900.0, 1800.0)


@dataclass
class LaneState:
    lane_id: str
    consecutive_failures: int = 0
    cooldown_until: float = 0.0
    last_error: str = ""
    avg_latency_s: float = 0.0
    samples: int = 0

    def is_open(self, now: float | None = None) -> bool:
        ts = time.time() if now is None else now
        return ts >= self.cooldown_until

    def to_dict(self, now: float | None = None) -> dict[str, Any]:
        ts = time.time() if now is None else now
        remaining = max(0.0, round(self.cooldown_until - ts, 1))
        return {
            "lane_id": self.lane_id,
            "open": remaining == 0.0,
            "cooldown_remaining_s": remaining,
            "consecutive_failures": self.consecutive_failures,
            "last_error": self.last_error,
            "avg_latency_s": round(self.avg_latency_s, 3),
        }


class LaneHealthTracker:
    def __init__(self) -> None:
        self._lanes: dict[str, LaneState] = {}

    def _get(self, lane_id: str) -> LaneState:
        if lane_id not in self._lanes:
            self._lanes[lane_id] = LaneState(lane_id=lane_id)
        return self._lanes[lane_id]

    def record_success(self, lane_id: str, latency_s: float = 0.0) -> None:
        st = self._get(lane_id)
        st.consecutive_failures = 0
        st.cooldown_until = 0.0
        st.last_error = ""
        st.samples += 1
        st.avg_latency_s = ((st.avg_latency_s * (st.samples - 1)) + float(latency_s)) / st.samples

    def record_failure(self, lane_id: str, error: str, *, is_quota: bool = False, now: float | None = None) -> float:
        ts = time.time() if now is None else now
        st = self._get(lane_id)
        st.consecutive_failures += 1
        st.last_error = str(error)[:240]
        idx = min(st.consecutive_failures - 1, len(COOLDOWN_LADDER) - 1)
        wait = COOLDOWN_LADDER[idx] * (2.0 if is_quota else 1.0)
        st.cooldown_until = ts + wait
        return wait

    def is_open(self, lane_id: str, now: float | None = None) -> bool:
        return self._get(lane_id).is_open(now=now)

    def open_lanes(self, candidates: list[str], now: float | None = None) -> list[str]:
        return [lid for lid in candidates if self.is_open(lid, now=now)]

    def snapshot(self, now: float | None = None) -> dict[str, dict[str, Any]]:
        return {lid: st.to_dict(now=now) for lid, st in self._lanes.items()}

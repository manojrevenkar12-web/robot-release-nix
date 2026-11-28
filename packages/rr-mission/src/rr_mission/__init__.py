"""Mission queue: accepts goals and dispatches them only while navigation is healthy."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from rr_msgs import Goal

__all__ = ["MissionQueue", "http_health", "Outcome"]


@dataclass
class Outcome:
    dispatched: list[str] = field(default_factory=list)
    held: list[str] = field(default_factory=list)


def http_health(url: str, timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status == 200 and json.loads(r.read()).get("status") == "ok"
    except (urllib.error.URLError, OSError, ValueError):
        return False


class MissionQueue:
    """FIFO of goals. A goal is never handed to a navigator that reports unhealthy."""

    def __init__(self, nav_healthy: Callable[[], bool], max_len: int = 100) -> None:
        self._queue: deque[Goal] = deque()
        self._healthy = nav_healthy
        self.max_len = max_len

    def submit(self, goal: Goal) -> None:
        if any(g.mission_id == goal.mission_id for g in self._queue):
            raise ValueError(f"duplicate mission {goal.mission_id}")
        if len(self._queue) >= self.max_len:
            raise OverflowError("mission queue full")
        self._queue.append(goal)

    def __len__(self) -> int:
        return len(self._queue)

    def tick(self, dispatch: Callable[[Goal], None]) -> Outcome:
        out = Outcome()
        if not self._healthy():
            out.held = [g.mission_id for g in self._queue]
            return out
        while self._queue:  # dispatch everything queued while nav is healthy
            g = self._queue.popleft()
            dispatch(g)
            out.dispatched.append(g.mission_id)
        return out

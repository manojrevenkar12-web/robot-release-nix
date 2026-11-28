"""Navigation server: plans with rr-planner, follows with rr-controller."""

from __future__ import annotations

import configparser
import os
from dataclasses import dataclass

from rr_controller import PurePursuit
from rr_mapping import Grid
from rr_msgs import Path, Pose2D
from rr_planner import NoPath, plan

__version__ = "3.2.0"
__all__ = ["NavConfig", "Navigator", "SELF_TEST_MAP", "__version__"]

SELF_TEST_MAP = """
..........
.####.###.
..........
"""


@dataclass(frozen=True)
class NavConfig:
    footprint_m: float = 0.3
    lookahead_m: float = 0.6
    max_speed: float = 1.2

    @classmethod
    def from_file(cls, path: str | None) -> NavConfig:
        if not path:
            return cls()
        parser = configparser.ConfigParser()
        if not parser.read(path):
            raise FileNotFoundError(path)
        s = parser["nav"]
        return cls(s.getfloat("footprint_m", 0.3), s.getfloat("lookahead_m", 0.6), s.getfloat("max_speed", 1.2))


class Navigator:
    def __init__(self, config: NavConfig, fault: bool | None = None) -> None:
        self.config = config
        self.follower = PurePursuit(config.lookahead_m, config.max_speed)
        # Fault injection for rollout tests: RR_NAV_FAULT=1 makes the
        # navigator report itself unhealthy, like a bad release would.
        self.fault = os.environ.get("RR_NAV_FAULT") == "1" if fault is None else fault

    def plan(self, grid_text: str, start: Pose2D, goal: Pose2D, resolution: float = 0.5) -> Path:
        grid = Grid.from_ascii(grid_text, resolution).inflate(self.config.footprint_m)
        return plan(grid, start, goal)

    def self_test(self) -> tuple[bool, str]:
        if self.fault:
            return False, "fault injected (RR_NAV_FAULT=1)"
        try:
            path = self.plan(SELF_TEST_MAP, Pose2D(0.25, 0.25), Pose2D(4.75, 1.25))
        except NoPath as exc:
            return False, f"self-test plan failed: {exc}"
        cmd = self.follower.command(path.poses[0], path)
        if cmd.linear <= 0 and cmd.angular == 0:
            return False, "controller produced no motion"
        return True, f"ok ({len(path)} poses)"

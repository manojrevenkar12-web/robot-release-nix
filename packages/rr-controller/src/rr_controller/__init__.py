"""Pure-pursuit path follower producing velocity commands."""

from __future__ import annotations

import math

from rr_geometry import distance, to_local
from rr_msgs import Path, Pose2D, Twist

__all__ = ["PurePursuit"]


class PurePursuit:
    def __init__(self, lookahead_m: float = 0.6, max_speed: float = 1.2, max_turn: float = 1.5) -> None:
        if lookahead_m <= 0:
            raise ValueError("lookahead must be positive")
        self.lookahead = lookahead_m
        self.max_speed = max_speed
        self.max_turn = max_turn

    def target(self, pose: Pose2D, path: Path) -> Pose2D:
        for p in path.poses:
            if distance(pose, p) >= self.lookahead:
                return p
        return path.poses[-1]

    def command(self, pose: Pose2D, path: Path) -> Twist:
        if not path.poses or distance(pose, path.poses[-1]) < 0.05:
            return Twist(0.0, 0.0)
        local = to_local(pose, self.target(pose, path))
        d2 = local.x**2 + local.y**2
        curvature = 2 * local.y / d2 if d2 else 0.0
        speed = self.max_speed / (1 + 2 * abs(curvature))
        if local.x < 0:  # target behind: turn on the spot
            speed = 0.0
            return Twist(0.0, math.copysign(self.max_turn, local.y or 1.0))
        turn = max(-self.max_turn, min(self.max_turn, speed * curvature))
        return Twist(speed, turn)

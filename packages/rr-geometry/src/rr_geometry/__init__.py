"""2D rigid transforms. Poses are (x, y, theta) in metres and radians."""

from __future__ import annotations

import math

from rr_msgs import Pose2D

__all__ = ["wrap", "compose", "inverse", "distance", "bearing", "to_local"]


def wrap(angle: float) -> float:
    """Wrap an angle to [-pi, pi)."""
    return (angle + math.pi) % (2 * math.pi) - math.pi


def compose(a: Pose2D, b: Pose2D) -> Pose2D:
    """Pose b expressed in a's frame, mapped to the world frame."""
    c, s = math.cos(a.theta), math.sin(a.theta)
    return Pose2D(a.x + c * b.x - s * b.y, a.y + s * b.x + c * b.y, wrap(a.theta + b.theta))


def inverse(p: Pose2D) -> Pose2D:
    c, s = math.cos(p.theta), math.sin(p.theta)
    return Pose2D(-c * p.x - s * p.y, s * p.x - c * p.y, wrap(-p.theta))


def to_local(frame: Pose2D, p: Pose2D) -> Pose2D:
    return compose(inverse(frame), p)


def distance(a: Pose2D, b: Pose2D) -> float:
    return math.hypot(b.x - a.x, b.y - a.y)


def bearing(a: Pose2D, b: Pose2D) -> float:
    return wrap(math.atan2(b.y - a.y, b.x - a.x) - a.theta)

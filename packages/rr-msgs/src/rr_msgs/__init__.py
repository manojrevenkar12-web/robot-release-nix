"""Message types shared across the robot stack (a tiny stand-in for ROS msgs)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

__all__ = ["Pose2D", "Twist", "Goal", "Path", "dumps", "loads"]


@dataclass(frozen=True)
class Pose2D:
    x: float
    y: float
    theta: float = 0.0


@dataclass(frozen=True)
class Twist:
    linear: float
    angular: float


@dataclass(frozen=True)
class Goal:
    mission_id: str
    target: Pose2D
    tolerance_m: float = 0.1


@dataclass(frozen=True)
class Path:
    poses: tuple[Pose2D, ...] = field(default_factory=tuple)

    def __len__(self) -> int:
        return len(self.poses)


_TYPES = {cls.__name__: cls for cls in (Pose2D, Twist, Goal, Path)}


def dumps(msg: object) -> str:
    """Serialise a message with its type name so it round-trips."""
    return json.dumps({"type": type(msg).__name__, "data": asdict(msg)}, sort_keys=True)


def loads(text: str) -> object:
    raw = json.loads(text)
    kind, data = raw["type"], raw["data"]
    if kind == "Goal":
        return Goal(data["mission_id"], Pose2D(**data["target"]), data["tolerance_m"])
    if kind == "Path":
        return Path(tuple(Pose2D(**p) for p in data["poses"]))
    if kind not in _TYPES:
        raise ValueError(f"unknown message type {kind!r}")
    return _TYPES[kind](**data)

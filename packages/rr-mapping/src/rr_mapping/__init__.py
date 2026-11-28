"""Occupancy grids built from ASCII maps, with obstacle inflation."""

from __future__ import annotations

from dataclasses import dataclass

from rr_geometry import distance
from rr_msgs import Pose2D

__all__ = ["Grid"]


@dataclass(frozen=True)
class Grid:
    width: int
    height: int
    resolution: float
    blocked: frozenset[tuple[int, int]]

    @classmethod
    def from_ascii(cls, text: str, resolution: float = 0.5) -> Grid:
        rows = [r for r in text.strip("\n").splitlines()]
        width = max(len(r) for r in rows)
        blocked = {(x, y) for y, row in enumerate(rows) for x, ch in enumerate(row) if ch == "#"}
        return cls(width, len(rows), resolution, frozenset(blocked))

    def inside(self, cell: tuple[int, int]) -> bool:
        x, y = cell
        return 0 <= x < self.width and 0 <= y < self.height

    def free(self, cell: tuple[int, int]) -> bool:
        return self.inside(cell) and cell not in self.blocked

    def inflate(self, radius_m: float) -> Grid:
        """Block every cell closer than radius_m to an obstacle (robot footprint)."""
        r = int(radius_m / self.resolution + 0.999)
        grown = set(self.blocked)
        for bx, by in self.blocked:
            for dx in range(-r, r + 1):
                for dy in range(-r, r + 1):
                    c = (bx + dx, by + dy)
                    if self.inside(c) and distance(self.center(c), self.center((bx, by))) <= radius_m + 1e-9:
                        grown.add(c)
        return Grid(self.width, self.height, self.resolution, frozenset(grown))

    def center(self, cell: tuple[int, int]) -> Pose2D:
        return Pose2D((cell[0] + 0.5) * self.resolution, (cell[1] + 0.5) * self.resolution)

    def cell_of(self, pose: Pose2D) -> tuple[int, int]:
        return int(pose.x / self.resolution), int(pose.y / self.resolution)

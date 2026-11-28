"""A* global planner on an occupancy grid (8-connected, no corner cutting)."""

from __future__ import annotations

import heapq
import math

from rr_mapping import Grid
from rr_msgs import Path, Pose2D

__all__ = ["plan", "NoPath"]

_MOVES = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]


class NoPath(RuntimeError):
    pass


def plan(grid: Grid, start: Pose2D, goal: Pose2D) -> Path:
    s, g = grid.cell_of(start), grid.cell_of(goal)
    if not grid.free(s) or not grid.free(g):
        raise NoPath("start or goal is blocked")
    frontier: list[tuple[float, float, tuple[int, int]]] = [(0.0, 0.0, s)]
    came: dict[tuple[int, int], tuple[int, int] | None] = {s: None}
    cost = {s: 0.0}
    while frontier:
        _, c, cur = heapq.heappop(frontier)
        if cur == g:
            break
        if c > cost[cur]:
            continue
        for dx, dy in _MOVES:
            nxt = (cur[0] + dx, cur[1] + dy)
            if not grid.free(nxt):
                continue
            if dx and dy and not (grid.free((cur[0] + dx, cur[1])) and grid.free((cur[0], cur[1] + dy))):
                continue
            nc = c + math.hypot(dx, dy)
            if nc < cost.get(nxt, math.inf):
                cost[nxt] = nc
                came[nxt] = cur
                heapq.heappush(frontier, (nc + math.hypot(g[0] - nxt[0], g[1] - nxt[1]), nc, nxt))
    if g not in came:
        raise NoPath("goal unreachable")
    cells, cur = [], g
    while cur is not None:
        cells.append(cur)
        cur = came[cur]
    return Path(tuple(grid.center(c) for c in reversed(cells)))

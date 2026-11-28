import pytest
from rr_mapping import Grid
from rr_msgs import Pose2D
from rr_planner import NoPath, plan

AISLE = """
.......
.#####.
.......
"""


def test_plans_around_rack():
    g = Grid.from_ascii(AISLE, resolution=1.0)
    path = plan(g, Pose2D(0.5, 1.5), Pose2D(6.5, 1.5))
    cells = [g.cell_of(p) for p in path.poses]
    assert cells[0] == (0, 1) and cells[-1] == (6, 1)
    assert all(g.free(c) for c in cells)


def test_unreachable_goal():
    g = Grid.from_ascii("..#..\n..#..\n..#..", resolution=1.0)
    with pytest.raises(NoPath):
        plan(g, Pose2D(0.5, 0.5), Pose2D(4.5, 0.5))

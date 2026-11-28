from rr_mapping import Grid
from rr_msgs import Pose2D

MAP = """
.....
..#..
.....
"""


def test_parse_and_free():
    g = Grid.from_ascii(MAP)
    assert (g.width, g.height) == (5, 3)
    assert not g.free((2, 1)) and g.free((0, 0)) and not g.free((9, 9))


def test_inflate_grows_obstacles():
    g = Grid.from_ascii(MAP, resolution=1.0).inflate(1.0)
    assert {(1, 1), (3, 1), (2, 0), (2, 2)} <= g.blocked
    assert (0, 0) not in g.blocked


def test_cell_round_trip():
    g = Grid.from_ascii(MAP, resolution=0.5)
    assert g.cell_of(g.center((3, 2))) == (3, 2)
    assert g.cell_of(Pose2D(0.1, 0.1)) == (0, 0)

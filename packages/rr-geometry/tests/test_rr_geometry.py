import math

import pytest
from rr_geometry import bearing, compose, distance, inverse, to_local, wrap
from rr_msgs import Pose2D


def close(a, b):
    return (
        a.x == pytest.approx(b.x, abs=1e-9)
        and a.y == pytest.approx(b.y, abs=1e-9)
        and wrap(a.theta - b.theta) == pytest.approx(0, abs=1e-9)
    )


def test_wrap_range():
    for a in (-10.0, -math.pi, 0.0, math.pi, 7.5):
        assert -math.pi <= wrap(a) < math.pi


def test_compose_with_inverse_is_identity():
    p = Pose2D(1.5, -2.0, 0.7)
    assert close(compose(p, inverse(p)), Pose2D(0, 0, 0))


def test_to_local_and_bearing():
    robot = Pose2D(1, 1, math.pi / 2)
    local = to_local(robot, Pose2D(1, 3))
    assert close(local, Pose2D(2, 0, -math.pi / 2))
    assert bearing(robot, Pose2D(1, 3)) == pytest.approx(0)
    assert distance(robot, Pose2D(4, 5)) == pytest.approx(5)

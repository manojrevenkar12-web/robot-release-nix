import pytest
from rr_msgs import Goal, Path, Pose2D, Twist, dumps, loads


@pytest.mark.parametrize(
    "msg",
    [Pose2D(1.0, 2.0, 0.5), Twist(0.4, -0.1), Goal("m-1", Pose2D(3, 4), 0.2), Path((Pose2D(0, 0), Pose2D(1, 1)))],
)
def test_round_trip(msg):
    assert loads(dumps(msg)) == msg


def test_unknown_type_rejected():
    with pytest.raises(ValueError):
        loads('{"type": "Laser", "data": {}}')

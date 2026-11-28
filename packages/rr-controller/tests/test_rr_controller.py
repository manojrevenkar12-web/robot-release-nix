import pytest
from rr_controller import PurePursuit
from rr_msgs import Path, Pose2D

STRAIGHT = Path(tuple(Pose2D(x * 0.5, 0) for x in range(10)))


def test_straight_line_drives_forward():
    cmd = PurePursuit().command(Pose2D(0, 0), STRAIGHT)
    assert cmd.linear > 1.0 and cmd.angular == pytest.approx(0)


def test_turns_toward_offset_path():
    cmd = PurePursuit().command(Pose2D(0, -0.5), STRAIGHT)
    assert cmd.angular > 0


def test_stops_at_goal_and_rejects_bad_lookahead():
    assert PurePursuit().command(Pose2D(4.5, 0), STRAIGHT).linear == 0
    with pytest.raises(ValueError):
        PurePursuit(lookahead_m=0)

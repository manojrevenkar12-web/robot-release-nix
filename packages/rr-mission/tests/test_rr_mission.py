import pytest
from rr_mission import MissionQueue, http_health
from rr_msgs import Goal, Pose2D


def goal(i):
    return Goal(f"m-{i}", Pose2D(i, 0))


def test_dispatches_when_healthy():
    q = MissionQueue(lambda: True)
    q.submit(goal(1))
    q.submit(goal(2))
    sent = []
    out = q.tick(sent.append)
    assert out.dispatched == ["m-1", "m-2"] and len(q) == 0 and len(sent) == 2


def test_holds_when_nav_unhealthy():
    q = MissionQueue(lambda: False)
    q.submit(goal(1))
    out = q.tick(lambda g: pytest.fail("must not dispatch"))
    assert out.held == ["m-1"] and len(q) == 1


def test_rejects_duplicates_and_overflow():
    q = MissionQueue(lambda: True, max_len=1)
    q.submit(goal(1))
    with pytest.raises(ValueError):
        q.submit(goal(1))
    with pytest.raises(OverflowError):
        q.submit(goal(2))


def test_http_health_unreachable():
    assert http_health("http://127.0.0.1:9/healthz", timeout=0.5) is False

import pytest

from rrn import rollout
from rrn.config import load


@pytest.fixture
def fleet():
    return rollout.robots_with_site(load("fleet.yaml"))


def test_canaries_cover_every_cell(fleet):
    plan = rollout.plan(fleet, "nav", load("rollout.yaml"))
    canary = {r["id"]: r for r in fleet if r["id"] in plan.waves[0].robots}
    cells = {(r["model"], r["hw_rev"], r["aisle"]) for r in fleet}
    assert {(r["model"], r["hw_rev"], r["aisle"]) for r in canary.values()} == cells


def test_waves_partition_the_fleet(fleet):
    plan = rollout.plan(fleet, "platform", load("rollout.yaml"))
    ids = [i for w in plan.waves for i in w.robots]
    assert sorted(ids) == sorted(r["id"] for r in fleet) and len(ids) == len(set(ids))
    assert plan.waves[-1].soak_hours == 0


def test_soak_grows_with_risk(fleet):
    cfg = load("rollout.yaml")
    assert rollout.plan(fleet, "safety", cfg).total_soak_hours > rollout.plan(fleet, "tooling", cfg).total_soak_hours


def test_spread_round_robins_sites(fleet):
    picked = rollout.spread(fleet, set(), 3)
    sites = {next(r["site"] for r in fleet if r["id"] == i) for i in picked}
    assert len(sites) == 3

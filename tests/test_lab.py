import json
import re
import shutil
from pathlib import Path

import pytest

from rrn import config
from rrn.lab import ci_sim, evaluate, rollout_sim, triage_sim, world

ROOT = Path(__file__).resolve().parents[1]
W = world.load("world")


def test_tools_cannot_read_the_hidden_world():
    with pytest.raises(PermissionError):
        config.load("lab/world.yaml")


def test_only_the_lab_reads_config_lab():
    offenders = []
    for py in (ROOT / "src" / "rrn").rglob("*.py"):
        if "lab" in py.relative_to(ROOT / "src" / "rrn").parts[:1]:
            continue
        text = py.read_text()
        if re.search(r"config/lab|['\"]lab['\"]\s*/|/\s*['\"]lab['\"]|['\"]lab/", text) and py.name != "config.py":
            offenders.append(py.name)
    assert offenders == []
    # inside the lab, only world.py builds the path to the hidden files
    for py in (ROOT / "src" / "rrn" / "lab").glob("*.py"):
        if py.name != "world.py":
            assert not re.search(r"/\s*['\"]lab['\"]", py.read_text()), py.name


def test_same_seed_same_result():
    assert ci_sim.simulate(W["ci"], 11, "platform") == ci_sim.simulate(W["ci"], 11, "platform")
    assert rollout_sim.simulate(W["rollout"], 11, "platform") == rollout_sim.simulate(W["rollout"], 11, "platform")


def test_ci_invariants():
    build_all = ci_sim.simulate(W["ci"], 12, "build-all")
    path = ci_sim.simulate(W["ci"], 12, "path-based")
    plat = ci_sim.simulate(W["ci"], 12, "platform")
    unf = ci_sim.simulate(W["ci"], 12, "nix-unfiltered-src")
    # Building everything and Nix never ship a stale package; path-based CI does.
    assert build_all["missed_rebuilds_per_100_commits"] == 0 and plat["missed_rebuilds_per_100_commits"] == 0
    assert path["missed_rebuilds_per_100_commits"] > 0
    assert plat["compute_min_per_commit"] < unf["compute_min_per_commit"] < build_all["compute_min_per_commit"]
    assert plat["lock_bump_pr_wall"] < path["lock_bump_pr_wall"]


def test_makespan_bounds():
    repo = ci_sim.make_repo(W["ci"], 11)
    cost = {i: 1.0 for i in range(repo.n)}
    m = ci_sim.makespan(repo, cost, 4)
    assert m >= repo.n / 4 and m <= repo.n


def test_rollout_auto_rollback_beats_manual():
    manual = rollout_sim.simulate(W["rollout"], 13, "big-bang-manual")
    auto = rollout_sim.simulate(W["rollout"], 13, "big-bang-auto-rollback")
    assert auto["robot_hours_lost_per_release"] <= manual["robot_hours_lost_per_release"]


def test_triage_generator_truth_and_agent():
    metas = triage_sim.lab_packages(11)
    failures = triage_sim.generate(W["triage"], 11, metas)
    assert len(failures) == W["triage"]["failures"]
    assert {f.cls for f in failures} == set(W["triage"]["mix"])
    res = triage_sim.simulate(W["triage"], 11, "platform")
    assert res["right_owner_share"] > triage_sim.simulate(W["triage"], 11, "keyword-grep")["right_owner_share"]


def test_heldout_lock_detects_edits(tmp_path, monkeypatch):
    result = tmp_path / "heldout.json"
    lock = tmp_path / "heldout.lock"
    evaluate.write({"x": 1}, result)
    evaluate.lock_heldout(result, lock)
    assert evaluate.check_lock(result, lock) == []
    result.write_text(json.dumps({"x": 2}))
    assert evaluate.check_lock(result, lock) == ["reports/heldout.json changed after the held-out run"]


def test_committed_heldout_is_locked():
    if not (ROOT / "reports" / "heldout.json").exists():
        pytest.skip("held-out not run yet")
    assert evaluate.check_lock(ROOT / "reports" / "heldout.json", ROOT / "reports" / "heldout.lock") == []


def test_readme_block_is_generated(tmp_path):
    if not (ROOT / "reports" / "dev.json").exists():
        pytest.skip("dev results not generated yet")
    for name in ("README.md",):
        shutil.copy(ROOT / name, tmp_path / name)
    (tmp_path / "reports").mkdir()
    for f in ("dev.json", "heldout.json", "nix-ci.json"):
        if (ROOT / "reports" / f).exists():
            shutil.copy(ROOT / "reports" / f, tmp_path / "reports" / f)
    from rrn.lab import report

    report.write_all(tmp_path)
    assert (tmp_path / "README.md").read_text() == (ROOT / "README.md").read_text(), (
        "README lab block is stale: run `rrn lab report`"
    )

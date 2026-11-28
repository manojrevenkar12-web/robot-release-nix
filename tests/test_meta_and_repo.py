import json
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

from rrn import meta, nixcli

ROOT = Path(__file__).resolve().parents[1]
PKGS = meta.discover(ROOT)


def test_graph_is_valid_and_complete():
    assert meta.problems(PKGS) == []
    assert set(PKGS) == {
        "fleet-agent",
        "rr-bringup",
        "rr-controller",
        "rr-geometry",
        "rr-mapping",
        "rr-mission",
        "rr-msgs",
        "rr-nav",
        "rr-params",
        "rr-planner",
        "rr-safety",
    }


def test_dependents_are_transitive():
    assert meta.dependents(PKGS, "rr-msgs") == {
        "rr-geometry",
        "rr-mapping",
        "rr-planner",
        "rr-controller",
        "rr-nav",
        "rr-mission",
    }
    assert meta.dependents(PKGS, "rr-safety") == {"rr-params"}


def test_store_path_maps_to_package_and_owner():
    drv = "/nix/store/" + "a" * 32 + "-python3.13-rr-nav-3.2.0.drv"
    assert meta.package_of(PKGS, drv) == "rr-nav"
    assert meta.owner_of(PKGS, drv) == ("@navigation",)
    assert meta.package_of(PKGS, "/nix/store/" + "b" * 32 + "-rr-mission-1.0.3.drv") == "rr-mission"
    assert meta.package_of(PKGS, "/nix/store/" + "c" * 32 + "-glibc-2.40.drv") is None


def test_problems_are_reported():
    bad = dict(PKGS)
    bad["rr-nav"] = meta.Package("rr-nav", "python", "1", "nav", (), ("rr-params", "ghost"))
    probs = meta.problems(bad)
    assert "rr-nav: no owners" in probs
    assert "rr-nav: depends on unknown package 'ghost'" in probs
    assert "rr-nav: python package cannot depend on non-python 'rr-params'" in probs


@pytest.mark.parametrize("name", sorted(n for n, p in PKGS.items() if p.kind == "python"))
def test_python_versions_match_meta(name):
    pyproject = tomllib.loads((ROOT / "packages" / name / "pyproject.toml").read_text())
    assert pyproject["project"]["version"] == PKGS[name].version
    assert sorted(pyproject["project"]["dependencies"]) == sorted(PKGS[name].deps)


def test_every_package_documented_and_scripts_strict():
    for name in PKGS:
        assert (ROOT / "packages" / name / "README.md").exists(), name
    for script in list((ROOT / "scripts").glob("*.sh")) + list((ROOT / "packages" / "rr-bringup" / "bin").iterdir()):
        text = script.read_text()
        assert text.startswith("#!/usr/bin/env bash"), script
        assert "set -euo pipefail" in text, script


def test_budgets_and_flake_pin():
    budgets = json.loads((ROOT / "config" / "budgets.json").read_text())
    assert budgets["carrier"] > 0 and budgets["picker"] > 0
    assert re.search(r"github:NixOS/nixpkgs/nixos-\d\d\.\d\d", (ROOT / "flake.nix").read_text())


@pytest.mark.nix
@pytest.mark.skipif(not nixcli.have_nix(), reason="nix not installed")
def test_nix_lib_unit_tests_pass():
    out = subprocess.run(
        ["nix", "eval", "--json", "--file", str(ROOT / "nix/lib/tests.nix")], capture_output=True, text=True, check=True
    )
    assert json.loads(out.stdout) == []


@pytest.mark.nix
@pytest.mark.skipif(not nixcli.have_nix(), reason="nix not installed")
def test_python_mirror_matches_nix_discovery():
    expr = (
        f"let l = import {ROOT}/nix/lib; in builtins.mapAttrs "
        f"(n: m: {{ inherit (m) kind version risk owners deps; }}) (l.discover {ROOT}/packages)"
    )
    out = subprocess.run(
        ["nix", "eval", "--impure", "--json", "--expr", expr], capture_output=True, text=True, check=True
    )
    assert meta.from_nix_meta(json.loads(out.stdout)) == PKGS

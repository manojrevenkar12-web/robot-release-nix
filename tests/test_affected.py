import json
import shutil
import subprocess
from pathlib import Path

import pytest

from rrn import affected, meta, nixcli

ROOT = Path(__file__).resolve().parents[1]
P = meta.Package


def metas():
    return {
        "msgs": P("msgs", "python", "1", "nav", ("@core",)),
        "nav": P("nav", "python", "1", "nav", ("@nav",), ("msgs",)),
        "params": P("params", "data", "1", "safety", ("@safety",)),
    }


def test_compare_direct_and_via_deps():
    base = {"msgs": "a", "nav": "b", "params": "c"}
    head = {"msgs": "a2", "nav": "b2", "params": "c"}
    r = affected.compare(base, head, metas(), ["packages/msgs/src/x.py"])
    assert r.changed == ["msgs", "nav"] and r.direct == ["msgs"] and r.via_deps == ["nav"]
    assert r.unchanged == ["params"] and r.risk == "nav" and not r.mass_rebuild
    assert "2 derivation(s) to build" in r.markdown()


def test_nothing_changed():
    same = {"msgs": "a", "nav": "b"}
    r = affected.compare(same, same, metas(), ["packages/msgs/README.md"])
    assert r.changed == [] and "nothing to build" in r.markdown()


def test_mass_rebuild_needs_global_input():
    base = {"msgs": "a", "nav": "b", "params": "c"}
    head = {"msgs": "x", "nav": "y", "params": "z"}
    r = affected.compare(base, head, metas(), ["flake.lock"], global_inputs=("flake.lock",))
    assert r.mass_rebuild and r.risk == "safety"
    r2 = affected.compare(base, head, metas(), ["packages/msgs/a.py"], global_inputs=("flake.lock",))
    assert not r2.mass_rebuild


def test_added_removed_and_hosts():
    r = affected.compare(
        {"msgs": "a", "old": "o"},
        {"msgs": "a", "nav": "n"},
        metas(),
        [],
        base_hosts={"carrier": "1", "picker": "2"},
        head_hosts={"carrier": "1", "picker": "3"},
    )
    assert r.added == ["nav"] and r.removed == ["old"] and r.hosts_changed == ["picker"]
    assert json.loads(r.to_json())["added"] == ["nav"]


# --- real Nix: a tiny monorepo flake evaluated at two commits ----------------


def git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def write_pkg(repo: Path, name: str, deps: list[str], body: str):
    d = repo / "packages" / name
    (d / "src").mkdir(parents=True, exist_ok=True)
    (d / "meta.json").write_text(
        json.dumps({"name": name, "kind": "python", "version": "1.0", "deps": deps, "risk": "nav", "owners": ["@t"]})
    )
    (d / "src" / "main.py").write_text(body)
    (d / "README.md").write_text(f"# {name}\n")


@pytest.fixture
def mini_repo(tmp_path):
    repo = tmp_path / "mono"
    shutil.copytree(ROOT / "tests" / "fixtures" / "mini", repo)
    shutil.copytree(ROOT / "nix" / "lib", repo / "nix" / "lib", ignore=shutil.ignore_patterns("test-fixtures"))
    write_pkg(repo, "base", [], "x = 1\n")
    write_pkg(repo, "mid", ["base"], "y = 2\n")
    write_pkg(repo, "top", ["mid"], "z = 3\n")
    write_pkg(repo, "lone", [], "w = 4\n")
    git(repo, "init", "-q")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", ".")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init")
    return repo


def commit(repo, msg):
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", msg)


CFG = {
    "drv_attr": "legacyPackages.x86_64-linux.rrDrvPaths",
    "host_attr": "legacyPackages.x86_64-linux.hostDrvPaths",
    "meta_attr": "legacyPackages.x86_64-linux.rrMeta",
    "mass_rebuild_fraction": 0.6,
    "global_inputs": ["flake.nix", "flake.lock", "nix/lib/default.nix"],
}


@pytest.mark.nix
@pytest.mark.skipif(not nixcli.have_nix(), reason="nix not installed")
def test_real_nix_docs_and_owner_edits_build_nothing(mini_repo):
    (mini_repo / "packages" / "base" / "README.md").write_text("# base\nbetter docs\n")
    meta_path = mini_repo / "packages" / "base" / "meta.json"
    m = json.loads(meta_path.read_text())
    m["owners"] = ["@new-owner"]
    meta_path.write_text(json.dumps(m))
    commit(mini_repo, "docs and owners")
    r = affected.from_git(mini_repo, "HEAD~1", "HEAD", CFG)
    assert r.changed == []


@pytest.mark.nix
@pytest.mark.skipif(not nixcli.have_nix(), reason="nix not installed")
def test_real_nix_source_edit_rebuilds_dependents_only(mini_repo):
    (mini_repo / "packages" / "base" / "src" / "main.py").write_text("x = 10\n")
    commit(mini_repo, "change base")
    r = affected.from_git(mini_repo, "HEAD~1", "HEAD", CFG)
    assert r.changed == ["base", "mid", "top"]
    assert r.direct == ["base"] and r.via_deps == ["mid", "top"] and "lone" in r.unchanged


@pytest.mark.nix
@pytest.mark.skipif(not nixcli.have_nix(), reason="nix not installed")
def test_real_nix_working_tree_and_first_commit(mini_repo):
    (mini_repo / "packages" / "top" / "src" / "main.py").write_text("z = 30\n")
    git(mini_repo, "add", "-A")  # flakes see tracked files only
    r = affected.from_git(mini_repo, "HEAD", None, CFG)
    assert r.changed == ["top"]


@pytest.mark.nix
@pytest.mark.skipif(not nixcli.have_nix(), reason="nix not installed")
def test_real_nix_missing_base_means_everything_is_new(mini_repo):
    r = affected.from_git(mini_repo, "HEAD~5", "HEAD", CFG)
    assert r.added == ["base", "lone", "mid", "top"] and r.changed == r.added

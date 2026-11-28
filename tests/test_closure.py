from pathlib import Path

from rrn import closure, meta

ROOT = Path(__file__).resolve().parents[1]
H = "0" * 32


def sp(name: str) -> str:
    return f"/nix/store/{H[:31]}{len(name) % 10}-{name}"


def info(*entries):
    return {sp(n): {"narSize": size, "closureSize": 0} for n, size in entries}


def test_parse_name_like_nix():
    assert closure.parse_name(f"/nix/store/{H}-python3.13-rr-nav-3.2.0") == ("python3.13-rr-nav", "3.2.0")
    assert closure.parse_name(f"/nix/store/{H}-glibc-2.40-218") == ("glibc", "2.40-218")
    assert closure.parse_name(f"/nix/store/{H}-etc") == ("etc", "")


def test_accepts_both_path_info_shapes():
    as_list = [{"path": sp("bash-5.2"), "narSize": 10}]
    assert closure.normalise(as_list) == {sp("bash-5.2"): as_list[0]}
    assert closure.normalise({"x": {"narSize": 1}}) == {"x": {"narSize": 1}}


def test_diff_upgrade_add_remove_and_download():
    old = info(("python3.13-rr-nav-3.2.0", 100), ("glibc-2.40", 1000), ("old-tool-1.0", 50))
    new = info(("python3.13-rr-nav-3.3.0", 120), ("glibc-2.40", 1000), ("fleet-agent-0.6.0", 30))
    d = closure.diff(old, new, meta.discover(ROOT))
    assert [(a.version, b.version) for a, b in d.upgraded] == [("3.2.0", "3.3.0")]
    assert [e.name for e in d.added] == ["fleet-agent"] and [e.name for e in d.removed] == ["old-tool"]
    assert d.download_bytes == 150 and d.size_delta == 0
    assert d.robot_packages == ["fleet-agent", "rr-nav"] and d.risk == "nav"
    md = closure.markdown(d)
    assert "| python3.13-rr-nav | 3.2.0 | 3.3.0 |" in md and "downloads" in md


def test_identical_closures():
    a = info(("bash-5.2", 5))
    d = closure.diff(a, a)
    assert d.download_bytes == 0 and "nothing to roll out" in closure.markdown(d)

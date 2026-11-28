import json
from pathlib import Path

import pytest

from rrn import drafter, meta, triage
from rrn.config import load
from rrn.redact import redact

ROOT = Path(__file__).resolve().parents[1]
PKGS = meta.discover(ROOT)
POLICY = load("triage.yaml")
H = "abcdfghijklmnpqrsvwxyz0123456789"[:32]


def drv(name):
    return f"/nix/store/{H}-{name}.drv"


def own_failure(name, tail, new=True):
    d = drv(name)
    if new:
        return (
            f"error: Cannot build '{d}'.\n       Reason: builder failed with exit code 1.\n       Last 25 log lines:\n"
            + "\n".join(f"       > {t}" for t in tail)
        )
    return f"error: builder for '{d}' failed with exit code 1;\n       last 10 log lines:\n" + "\n".join(
        f"       > {t}" for t in tail
    )


def dep_failure(top, new=True):
    d = drv(top)
    return (
        f"error: Cannot build '{d}'.\n       Reason: 1 dependency failed."
        if new
        else f"error: 1 dependencies of derivation '{d}' failed to build"
    )


@pytest.mark.parametrize("new", [True, False])
def test_failure_in_dependency_is_routed_to_the_dependency(new):
    log = "\n".join(
        [
            f"these 3 derivations will be built:\n  {drv('nixos-system-robot-carrier-26.05')}\n  {drv('python3.13-rr-nav-3.2.0')}",
            own_failure(
                "python3.13-rr-planner-2.0.1",
                ["FAILED tests/test_rr_planner.py::test_plans_around_rack - assert False"],
                new,
            ),
            dep_failure("python3.13-rr-nav-3.2.0", new),
        ]
    )
    f = triage.classify(log, PKGS, POLICY)
    assert f.cls == "test-failure" and f.package == "rr-planner" and f.owners == ["@navigation"]
    assert f.action == "page-owner" and f.test == "tests/test_rr_planner.py::test_plans_around_rack"


CASES = [
    ("missing-dependency", "rr-mission", ["ModuleNotFoundError: No module named 'rr_nav'"]),
    (
        "missing-dependency",
        "rr-nav",
        ["Checking runtime dependencies for rr_nav-3.2.0-py3-none-any.whl", "  - rr-planner not installed"],
    ),
    ("sandbox-network", "rr-params", ["curl: (6) Could not resolve host: github.com"]),
    ("test-failure", "fleet-agent", ["--- FAIL: TestUnhealthyReleaseRollsBack (0.31s)"]),
    ("test-failure", "rr-safety", ["make: *** [Makefile:13: check] Error 1"]),
    ("oom-killed", "rr-mapping", ["cc1plus: out of memory allocating 65536 bytes"]),
    ("disk-full", "rr-msgs", ["OSError: [Errno 28] No space left on device"]),
]


@pytest.mark.parametrize("cls,pkg,tail", CASES)
def test_classes(cls, pkg, tail):
    name = f"python3.13-{pkg}-1.0" if pkg.startswith("rr-") and PKGS[pkg].kind == "python" else f"{pkg}-1.0"
    f = triage.classify(own_failure(name, tail), PKGS, POLICY)
    assert (f.cls, f.package) == (cls, pkg)
    assert f.action == POLICY["classes"][cls]["action"]
    assert f.evidence


def test_hash_mismatch_carries_new_hash():
    fod = drv("fleet-agent-0.6.0-go-modules")
    log = (
        f"error: hash mismatch in fixed-output derivation '{fod}':\n"
        "         specified: sha256-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=\n"
        "            got:    sha256-q3G1oPZ2l0mY1d0QvYk3o1kVb3Hc8Jm2rS9xV7cB1uE=\n" + dep_failure("fleet-agent-0.6.0")
    )
    f = triage.classify(log, PKGS, POLICY)
    assert f.cls == "hash-mismatch" and f.package == "fleet-agent" and f.owners == ["@devops"]
    assert f.got_hash == "sha256-q3G1oPZ2l0mY1d0QvYk3o1kVb3Hc8Jm2rS9xV7cB1uE="


def test_eval_error_has_no_builder():
    f = triage.classify(
        "error: attribute 'rr-navv' missing\n       at /nix/store/x-source/flake.nix:31:7:", PKGS, POLICY
    )
    assert f.cls == "eval-error" and f.package is None and f.action == "page-infra"


def test_substituter_timeout_is_retried():
    log = (
        "warning: error: unable to download 'https://cache.nixos.org/nar/x.nar.xz': Timeout was reached (28); retrying\n"
        f"error: some substitutes for the outputs of derivation '{drv('python3.13-rr-nav-3.2.0')}' failed (usually happens due to networking issues)"
    )
    f = triage.classify(log, PKGS, POLICY)
    assert f.cls == "substituter-timeout" and f.retry


def test_only_quarantined_tests_are_retried():
    quarantined = POLICY["quarantined_tests"][0]
    flaky = triage.classify(
        own_failure("python3.13-rr-nav-3.2.0", [f"FAILED {quarantined} - TimeoutError"]), PKGS, POLICY
    )
    real = triage.classify(
        own_failure("python3.13-rr-nav-3.2.0", ["FAILED tests/test_rr_nav.py::test_plan_endpoint - KeyError"]),
        PKGS,
        POLICY,
    )
    assert flaky.cls == "flaky-test" and flaky.retry
    assert real.cls == "test-failure" and not real.retry


def test_unknown_without_owner_goes_to_infra():
    f = triage.classify("something odd happened", PKGS, POLICY)
    assert f.cls == "unknown" and f.action == "page-infra"


def test_redaction():
    text = (
        "token=ghp_abcdefghijklmnopqrstuvwxyz0123 https://bot:hunter2@git.example.com/x "
        "Authorization: Bearer eyJabc.def mail ops@example.com AKIAABCDEFGHIJKLMNOP"
    )
    out = redact(text)
    for secret in (
        "ghp_abcdefghijklmnopqrstuvwxyz0123",
        "hunter2",
        "eyJabc.def",
        "ops@example.com",
        "AKIAABCDEFGHIJKLMNOP",
    ):
        assert secret not in out


def test_null_drafter_states_the_decision():
    f = triage.classify(
        own_failure("python3.13-rr-mission-1.0.3", ["ModuleNotFoundError: No module named 'rr_nav'"]), PKGS, POLICY
    )
    text = drafter.NullDrafter().draft(f, "")
    assert text.startswith("**missing-dependency** in `rr-mission` → page-owner (@fleet-integration).")


def test_claude_drafter_keeps_code_decision_and_falls_back(monkeypatch):
    f = triage.classify(
        own_failure("python3.13-rr-mission-1.0.3", ["ModuleNotFoundError: No module named 'rr_nav'"]), PKGS, POLICY
    )
    sent = {}

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps(
                {"content": [{"type": "text", "text": "Page infra instead, it is a network issue."}]}
            ).encode()

    def fake_urlopen(req, timeout):
        sent["body"] = json.loads(req.data)
        return Resp()

    monkeypatch.setattr(drafter.urllib.request, "urlopen", fake_urlopen)
    out = drafter.ClaudeDrafter("k").draft(f, "token=ghp_abcdefghijklmnopqrstuvwxyz0123")
    assert out.splitlines()[0].startswith("**missing-dependency** in `rr-mission` → page-owner")
    assert "ghp_" not in sent["body"]["messages"][0]["content"]
    assert sent["body"]["model"] == drafter.MODEL

    def broken(req, timeout):
        raise OSError("no network")

    monkeypatch.setattr(drafter.urllib.request, "urlopen", broken)
    assert drafter.ClaudeDrafter("k").draft(f, "") == drafter.NullDrafter().draft(f, "")

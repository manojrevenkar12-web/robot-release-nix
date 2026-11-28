"""Build-failure triage for Nix CI logs.

Reads a failed `nix build` log, finds the derivation whose own builder
failed (not the top-level that merely had a failed dependency), names the
failure class, the package and its owners, and picks the action from
config/triage.yaml. A language model may write the explanation (drafter.py);
it never chooses the class, the owner or the action.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .meta import Package, owner_of, package_of

_DRV = r"'(/nix/store/[0-9a-z]{32}-[^']+\.drv)'"
# Builder failures, in the wording of current and older Nix releases.
_OWN_FAILURE = [
    re.compile(r"error: Cannot build " + _DRV + r"\.\s*\n\s*Reason: builder failed"),
    re.compile(r"error: builder for " + _DRV + r" failed"),
]
_DEP_FAILURE = [
    re.compile(r"error: Cannot build " + _DRV + r"\.\s*\n\s*Reason: \d+ dependenc"),
    re.compile(r"error: \d+ dependencies of derivation " + _DRV + r" failed to build"),
]
_FOD = re.compile(r"hash mismatch in fixed-output derivation " + _DRV)
_GOT = re.compile(r"got:\s*(sha256-[A-Za-z0-9+/=]+)")
_PYTEST_FAILED = re.compile(r"FAILED (\S+::\S+)")
_GO_FAIL = re.compile(r"--- FAIL: (\S+)")

# Ordered: the first matching class wins. Each entry: class, patterns.
SIGNATURES: list[tuple[str, list[re.Pattern]]] = [
    ("disk-full", [re.compile(r"No space left on device")]),
    ("oom-killed", [re.compile(r"(?i)out of memory"), re.compile(r"\bKilled\b"), re.compile(r"signal 9\b")]),
    (
        "substituter-timeout",
        [
            re.compile(r"unable to download '[^']*': (Timeout was reached|Couldn't connect|HTTP error 50\d)"),
            re.compile(r"some substitutes for the outputs of derivation .* failed"),
        ],
    ),
    (
        "sandbox-network",
        [
            re.compile(r"Could not resolve host"),
            re.compile(r"Temporary failure in name resolution"),
            re.compile(r"dial tcp: lookup \S+.*no such host"),
            re.compile(r"(?i)network is unreachable"),
        ],
    ),
    (
        "missing-dependency",
        [
            re.compile(r"ModuleNotFoundError: No module named"),
            re.compile(r"ImportError: cannot import name"),
            re.compile(r": command not found"),
            re.compile(r"fatal error: \S+\.h: No such file or directory"),
            re.compile(r"^\s*>?\s*- \S+ not installed", re.M),
            re.compile(r"cannot find package"),
        ],
    ),
    ("test-failure", [_PYTEST_FAILED, _GO_FAIL, re.compile(r"make: \*\*\* \[\S*:\d+: check\]")]),
]
_EVAL = [
    re.compile(r"error: attribute '[^']+' missing"),
    re.compile(r"error: undefined variable '[^']+'"),
    re.compile(r"error: The option `[^`]+' does not exist"),
    re.compile(r"error: infinite recursion encountered"),
]


@dataclass
class Finding:
    cls: str
    package: str | None
    owners: list[str]
    action: str
    hint: str
    failed_drv: str | None
    test: str | None = None
    got_hash: str | None = None
    evidence: list[str] = field(default_factory=list)

    @property
    def retry(self) -> bool:
        return self.action == "retry"


def failed_derivations(log: str) -> tuple[list[str], list[str]]:
    own = [m.group(1) for p in _OWN_FAILURE for m in p.finditer(log)]
    dep = [m.group(1) for p in _DEP_FAILURE for m in p.finditer(log)]
    return own, dep


def _evidence(log: str, patterns: list[re.Pattern], limit: int = 3) -> list[str]:
    lines = []
    for line in log.splitlines():
        if any(p.search(line) for p in patterns):
            lines.append(line.strip()[:200])
            if len(lines) >= limit:
                break
    return lines


def classify(log: str, metas: dict[str, Package], policy: dict) -> Finding:
    own, dep = failed_derivations(log)
    fod = _FOD.search(log)
    drv = fod.group(1) if fod else (own[0] if own else (dep[0] if dep else None))
    cls, evidence, test, got = "unknown", [], None, None

    if fod:
        cls = "hash-mismatch"
        g = _GOT.search(log)
        got = g.group(1) if g else None
        evidence = _evidence(log, [_FOD, _GOT])
    elif not own and not dep and any(p.search(log) for p in _EVAL):
        cls, evidence = "eval-error", _evidence(log, _EVAL)
    else:
        for name, patterns in SIGNATURES:
            if any(p.search(log) for p in patterns):
                cls, evidence = name, _evidence(log, patterns)
                break
        if cls == "test-failure":
            t = _PYTEST_FAILED.search(log) or _GO_FAIL.search(log)
            test = t.group(1) if t else None
            if test and test in set(policy.get("quarantined_tests", [])):
                cls = "flaky-test"

    pkg = package_of(metas, drv) if drv else None
    if fod and pkg is None and own:
        # A fetcher (…-source.drv) belongs to the package that uses it.
        pkg = package_of(metas, own[0])
    owners = list(owner_of(metas, pkg)) if pkg else []
    rule = policy["classes"].get(cls, policy["classes"]["unknown"])
    action = rule["action"]
    if action == "page-owner" and not owners:
        action = "page-infra"
    return Finding(cls, pkg, owners, action, rule["hint"], drv, test, got, evidence)

"""Failed Nix builds: does the triage reach the right person with the right action?

The generator writes realistic `nix build` logs from templates: progress
noise, the failing derivation (often a dependency of the job's target), and
class-specific evidence. Variants a/b are what the rules were written
against; the held-out world uses variant c wording the rules have not seen.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..config import load as load_config
from ..meta import Package
from ..triage import classify
from .rng import stream

STRATEGIES = ["retry-then-job-owner", "keyword-grep", "platform"]
LABELS = {
    "retry-then-job-owner": "Re-run every failed job, then page the job's owner",
    "keyword-grep": "Keyword grep over the whole log",
    "platform": "Platform: triage agent (deepest failed drv, ordered signatures, policy table)",
}
INFRA = {"oom-killed", "disk-full", "substituter-timeout"}
TRANSIENT = {"substituter-timeout": 0.9, "flaky-test": 0.8}  # chance a retry passes

TEAMS = ["@navigation", "@perception", "@safety", "@robot-core", "@fleet-integration", "@devops"]


@dataclass
class Failure:
    cls: str
    package: str
    target: str
    log: str
    test: str | None


def lab_packages(seed: int, n: int = 40) -> dict[str, Package]:
    rng = stream(seed, "triage-packages")
    out = {}
    for i in range(n):
        name = f"rr-pkg{i:02d}"
        out[name] = Package(name, "python", f"1.{i}.0", "nav", (TEAMS[int(rng.integers(len(TEAMS)))],), ())
    return out


def _hash(rng) -> str:
    alphabet = "0123456789abcdfghijklmnpqrsvwxyz"
    return "".join(alphabet[int(i)] for i in rng.integers(0, 32, 32))


def _drv(rng, name: str) -> str:
    return f"/nix/store/{_hash(rng)}-{name}.drv"


NOISE = [
    "building '{drv}'...",
    "copying path '/nix/store/{h}-python3.13-numpy-2.3.1' from 'https://cache.nixos.org'...",
    "> Running phase: unpackPhase",
    "> Running phase: patchPhase",
    "> Running phase: buildPhase",
    "> tests/test_hash_roundtrip.py::test_hash_stable PASSED",
    "> warning: the 'timeout' argument is deprecated, use 'deadline'",
    "> collected 42 items",
    "> Successfully built wheel",
    "warning: Git tree '/home/runner/work/robot-release-nix' is dirty",
    "> checking for gcc... gcc",
    "> memory pool initialised (64 MiB)",
    "> retrying flaky network-free fixture setup",
    "these 14 derivations will be built:",
    "  {drv}",
]

EVIDENCE = {
    "missing-dependency": {
        "a": ["> ModuleNotFoundError: No module named 'rr_pkg{dep}'"],
        "b": [
            "> Checking runtime dependencies for rr_pkg{n}-1.0.0-py3-none-any.whl",
            ">   - rr-pkg{dep} not installed",
        ],
        "c": ["> /build/source/configure: line 12: pkg-config: not found"],
    },
    "sandbox-network": {
        "a": ["> curl: (6) Could not resolve host: github.com"],
        "b": [
            "> pip._vendor.urllib3.exceptions.NewConnectionError: Failed to establish a new connection: [Errno -3] Temporary failure in name resolution"
        ],
        "c": [
            '> go: github.com/fleet/x@v1.2.0: Get "https://proxy.golang.org/...": dial tcp: lookup proxy.golang.org on [::1]:53: read: connection refused'
        ],
    },
    "test-failure": {
        "a": ["> FAILED {test} - AssertionError: assert 3 == 4", "> ===== 1 failed, 41 passed in 3.2s ====="],
        "b": ["> --- FAIL: {gotest} (0.31s)", "> FAIL"],
        "c": ["> ./rr-safety-check tests/short_field.conf; test $? -eq 1", "> make: *** [Makefile:13: check] Error 1"],
    },
    "oom-killed": {
        "a": ["> cc1plus: out of memory allocating 65536 bytes after a total of 2147483648 bytes"],
        "b": ["> /nix/store/{h}-stdenv-linux/setup: line 1712:  2342 Killed                  python -m pytest"],
        "c": ["> c++: fatal error: Killed signal terminated program cc1plus"],
    },
    "disk-full": {
        "a": ["error: writing to file: No space left on device"],
        "b": ["> OSError: [Errno 28] No space left on device: '/build/source/dist'"],
        "c": [
            "> tar: rr-pkg{n}/data.bin: Wrote only 4096 of 10240 bytes",
            "> tar: Error is not recoverable: exiting now",
            "> write error: No space left on device",
        ],
    },
}


def generate(cfg: dict, seed: int, metas: dict[str, Package]) -> list[Failure]:
    rng = stream(seed, "triage-logs")
    names = sorted(metas)
    classes = list(cfg["mix"])
    probs = [cfg["mix"][c] for c in classes]
    total = sum(probs)
    flaky_tests = [f"tests/test_rr_pkg{i:02d}.py::test_timing_{i}" for i in range(12)]
    out = []
    for _ in range(cfg["failures"]):
        cls = str(rng.choice(classes, p=[p / total for p in probs]))
        variant = str(rng.choice(cfg["variants"]))
        new_wording = rng.random() < cfg["wording"]["new"]
        pkg = names[int(rng.integers(len(names)))]
        n = pkg[-2:]
        in_dep = rng.random() < cfg["dependency_failure_share"]
        target = names[int(rng.integers(len(names)))] if in_dep else pkg
        if target == pkg and in_dep:
            target = "nixos-system-robot-carrier-26.05"
        pkg_drv = _drv(rng, f"python3.13-{pkg}-1.0.0")
        target_drv = (
            pkg_drv
            if target == pkg
            else _drv(rng, target if target.startswith("nixos") else f"python3.13-{target}-1.0.0")
        )
        test = None
        lines: list[str] = []
        k = int(rng.integers(cfg["noise_lines"][0], cfg["noise_lines"][1]))
        others = [_drv(rng, f"python3.13-{names[int(rng.integers(len(names)))]}-1.0.0") for _ in range(4)]
        # Nix lists the derivations to build in store-path order, so the job
        # target is not necessarily the first .drv in the log.
        lines += ["these 6 derivations will be built:"] + [f"  {d}" for d in sorted([pkg_drv, target_drv, *others])]
        for _ in range(k):
            t = NOISE[int(rng.integers(len(NOISE)))]
            lines.append(t.format(drv=others[int(rng.integers(4))], h=_hash(rng)))
        tail: list[str] = []
        if cls == "hash-mismatch":
            fod = _drv(rng, f"{pkg}-1.0.0-vendor")
            lines += [
                f"error: hash mismatch in fixed-output derivation '{fod}':",
                "         specified: sha256-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
                "            got:    sha256-q3G1oPZ2l0mY1d0QvYk3o1kVb3Hc8Jm2rS9xV7cB1uE=",
            ]
            tail = []
        elif cls == "eval-error":
            msg = {
                "a": f"error: attribute '{pkg}x' missing",
                "b": "error: The option `robot.modle' does not exist. Definition values:",
                "c": "error: undefined variable 'rrPackages'",
            }[variant]
            lines = lines[:3] + [msg, f"       at /nix/store/{_hash(rng)}-source/flake.nix:31:7:"]
            out.append(Failure(cls, pkg, target, "\n".join(lines), None))
            continue
        elif cls == "substituter-timeout":
            why = {"a": "Timeout was reached (28)", "b": "HTTP error 502", "c": "Couldn't resolve host name (6)"}[
                variant
            ]
            lines += [
                f"warning: error: unable to download 'https://cache.nixos.org/nar/{_hash(rng)}.nar.xz': {why}; retrying in 289 ms",
                f"error: some substitutes for the outputs of derivation '{pkg_drv}' failed (usually happens due to networking issues); try '--fallback' to build derivation from source",
            ]
            out.append(Failure(cls, pkg, target, "\n".join(lines), None))
            continue
        else:
            evidence_cls = "test-failure" if cls == "flaky-test" else cls
            if evidence_cls in ("test-failure",):
                if cls == "flaky-test":
                    test = flaky_tests[int(rng.integers(len(flaky_tests)))]
                else:
                    test = f"tests/test_{pkg.replace('-', '_')}.py::test_case_{int(rng.integers(100))}"
                use = variant if cls == "test-failure" else "a"
            else:
                use = variant
            tail = [
                t.format(
                    dep=f"{int(rng.integers(40)):02d}",
                    n=n,
                    h=_hash(rng),
                    test=test or "",
                    gotest=f"TestApply{int(rng.integers(9))}",
                )
                for t in EVIDENCE[evidence_cls][use]
            ]
        if new_wording:
            lines += [
                f"error: Cannot build '{pkg_drv}'.",
                "       Reason: builder failed with exit code 1.",
                "       Last 25 log lines:",
            ]
            lines += [f"       {t}" for t in tail]
            if target_drv != pkg_drv:
                lines += [f"error: Cannot build '{target_drv}'.", "       Reason: 1 dependency failed."]
        else:
            lines += [f"error: builder for '{pkg_drv}' failed with exit code 1;", "       last 10 log lines:"]
            lines += [f"       {t}" for t in tail]
            if target_drv != pkg_drv:
                lines += [f"error: 1 dependencies of derivation '{target_drv}' failed to build"]
        out.append(Failure(cls, pkg, target, "\n".join(lines), test))
    return out


def keyword_guess(log: str) -> str:
    """A fair grep baseline: specific phrases, most specific first, over the whole log."""
    low = log.lower()
    for cls, words in [
        ("disk-full", ["no space left on device"]),
        ("hash-mismatch", ["hash mismatch"]),
        ("oom-killed", ["out of memory", " killed"]),
        ("substituter-timeout", ["unable to download"]),
        ("missing-dependency", ["no module named", "not installed", "command not found"]),
        ("sandbox-network", ["could not resolve host", "name resolution"]),
        ("eval-error", ["error: attribute", "error: undefined variable", "does not exist"]),
        ("test-failure", ["failed ", "--- fail"]),
    ]:
        if any(w in low for w in words):
            return cls
    return "unknown"


def first_drv_package(log: str, metas: dict[str, Package]) -> str | None:
    from ..meta import package_of

    for token in log.split():
        token = token.strip("'\",;:.")
        if token.startswith("/nix/store/") and token.endswith(".drv"):
            p = package_of(metas, token)
            if p:
                return p
    return None


def evaluate_failure(f: Failure, strategy: str, metas: dict[str, Package], policy: dict, cfg: dict, rng) -> dict:
    truth_infra = f.cls in INFRA
    truth_owner = "infra" if truth_infra else metas[f.package].owners[0]
    retry_min = cfg["retry_minutes"]
    minutes = 0.0
    pages = 0

    def routed(owner: str | None) -> float:
        return cfg["human_triage_minutes"]["right_owner" if owner == truth_owner else "wrong_owner"]

    if strategy == "retry-then-job-owner":
        cls_ok = None
        minutes += retry_min
        if rng.random() < TRANSIENT.get(f.cls, 0.0):
            return {"class_ok": cls_ok, "owner_ok": True, "minutes": minutes, "pages": 0, "wasted_retry": False}
        owner = metas[f.target].owners[0] if f.target in metas else "infra"
        minutes += routed(owner)
        return {
            "class_ok": cls_ok,
            "owner_ok": owner == truth_owner,
            "minutes": minutes,
            "pages": 1,
            "wasted_retry": f.cls not in TRANSIENT,
        }

    if strategy == "keyword-grep":
        guess = keyword_guess(f.log)
        pkg = first_drv_package(f.log, metas)
        owner = "infra" if guess in INFRA else (metas[pkg].owners[0] if pkg else "infra")
        retry = guess in ("substituter-timeout",)
    else:
        finding = classify(f.log, metas, policy)
        guess = finding.cls
        retry = finding.retry
        if finding.action == "page-infra" or finding.cls in INFRA or not finding.owners:
            owner = "infra"
        else:
            owner = finding.owners[0]

    truth_cls = f.cls
    cls_ok = guess == truth_cls
    wasted = False
    if retry:
        minutes += retry_min
        if rng.random() < TRANSIENT.get(f.cls, 0.0):
            return {"class_ok": cls_ok, "owner_ok": True, "minutes": minutes, "pages": 0, "wasted_retry": False}
        wasted = f.cls not in TRANSIENT
    minutes += routed(owner)
    pages += 1
    return {
        "class_ok": cls_ok,
        "owner_ok": owner == truth_owner,
        "minutes": minutes,
        "pages": pages,
        "wasted_retry": wasted,
    }


def simulate(cfg: dict, seed: int, strategy: str) -> dict:
    metas = lab_packages(seed)
    failures = generate(cfg, seed, metas)
    policy = dict(load_config("triage.yaml"))
    rng_q = stream(seed, "quarantine")
    flaky = sorted({f.test for f in failures if f.cls == "flaky-test" and f.test})
    policy["quarantined_tests"] = [t for t in flaky if rng_q.random() < cfg["quarantine_known_share"]]
    rng = stream(seed, "triage-retry", strategy)
    res = [evaluate_failure(f, strategy, metas, policy, cfg, rng) for f in failures]
    n = len(res)
    cls_scored = [r["class_ok"] for r in res if r["class_ok"] is not None]
    return {
        "class_accuracy": (sum(cls_scored) / len(cls_scored)) if cls_scored else None,
        "right_owner_share": sum(r["owner_ok"] for r in res) / n,
        "minutes_per_failure": sum(r["minutes"] for r in res) / n,
        "pages_per_100_failures": 100 * sum(r["pages"] for r in res) / n,
        "wasted_retries_per_100": 100 * sum(r["wasted_retry"] for r in res) / n,
    }

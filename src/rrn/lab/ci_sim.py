"""CI for a simulated monorepo: what each build strategy costs and what it misses.

The world has a true dependency graph. The path-based strategy only knows a
hand-kept dependents map that is missing some edges (as real ones are). Nix
strategies see derivation hashes, which are computed from the true graph,
because in Nix the graph is the build.

Every commit is built twice, as in a merge queue: once on the pull request
and once on main after merge, on an identical tree.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

import numpy as np

from .rng import stream

STRATEGIES = [
    "build-all",
    "path-based",
    "nix-unfiltered-src",
    "nix-filtered-local-cache",
    "nix-filtered-shared-cache",
    "platform",
]

LABELS = {
    "build-all": "Build everything",
    "path-based": "Path-based (changed dirs + declared dependents)",
    "nix-unfiltered-src": "Nix, src = ./. (unfiltered)",
    "nix-filtered-local-cache": "Nix, filtered src, per-runner store only",
    "nix-filtered-shared-cache": "Nix, filtered src, shared binary cache",
    "platform": "Platform: filtered src + split tests + shared cache + staging lane",
}


@dataclass
class Repo:
    n: int
    deps: list[list[int]]  # true dependencies
    declared_dependents: list[set[int]]  # what the path-based map believes (transitive closure of declared edges)
    build_min: np.ndarray
    test_min: np.ndarray
    order: list[int]  # topological order (deps first)


def make_repo(cfg: dict, seed: int) -> Repo:
    rng = stream(seed, "ci-repo")
    n, layers = cfg["packages"], cfg["layers"]
    layer = np.sort(rng.integers(0, layers, n))
    deps: list[list[int]] = []
    for i in range(n):
        lower = [j for j in range(n) if layer[j] < layer[i]]
        ds = [j for j in lower if rng.random() < cfg["dep_probability"]]
        if not ds and lower and layer[i] > 0:
            ds = [int(rng.choice(lower))]
        deps.append(ds)
    declared = [[d for d in ds if rng.random() >= cfg["undeclared_edge_rate"]] for ds in deps]
    rev: list[set[int]] = [set() for _ in range(n)]
    for i, ds in enumerate(declared):
        for d in ds:
            rev[d].add(i)
    closure = []
    for i in range(n):
        seen, stack = set(), [i]
        while stack:
            for m in rev[stack.pop()]:
                if m not in seen:
                    seen.add(m)
                    stack.append(m)
        closure.append(seen)
    bm = cfg["build_minutes"]
    heavy = rng.random(n) < cfg["heavy_share"]
    build = np.where(
        heavy,
        rng.lognormal(np.log(bm["heavy_median"]), 0.4, n),
        rng.lognormal(np.log(bm["median"]), bm["sigma"], n),
    )
    test = build * rng.uniform(0.2, 0.5, n)
    order = sorted(range(n), key=lambda i: (layer[i], i))
    return Repo(n, deps, closure, build, test, order)


@dataclass
class State:
    src: list[int]
    tests: list[int]
    docs: list[int]
    meta: list[int]
    gv_out: int = 0  # build-lib version that changes outputs
    gv_eval: int = 0  # build-lib version (any edit)
    lock: int = 0


def _h(*parts: object) -> str:
    return hashlib.blake2b(repr(parts).encode(), digest_size=10).hexdigest()


def hashes(repo: Repo, s: State, mode: str) -> dict[str, str]:
    """Derivation keys for one tree state. Keys starting with 'b' are builds, 't' test runs."""
    tree = _h(tuple(s.src), tuple(s.tests), tuple(s.docs), tuple(s.meta), s.gv_eval, s.lock)
    out: dict[str, str] = {}
    key: dict[int, str] = {}
    for i in repo.order:
        dep_keys = tuple(key[d] for d in repo.deps[i])
        if mode == "unfiltered":
            k = _h("u", tree, s.gv_out, s.lock, dep_keys)
        elif mode == "filtered":  # tests inside the build (checkPhase)
            k = _h("f", s.src[i], s.tests[i], s.gv_out, s.lock, dep_keys)
        else:  # split: build without tests; tests are a separate derivation
            k = _h("s", s.src[i], s.gv_out, s.lock, dep_keys)
        key[i] = k
        out[f"b{i}"] = k
        if mode == "split":
            out[f"t{i}"] = _h("t", k, s.tests[i])
    return out


def outputs(repo: Repo, s: State) -> list[str]:
    """True build outputs: what would differ in the installed package. Tests and docs do not count."""
    key: dict[int, str] = {}
    for i in repo.order:
        key[i] = _h("o", s.src[i], s.gv_out, s.lock, tuple(key[d] for d in repo.deps[i]))
    return [key[i] for i in range(repo.n)]


def makespan(repo: Repo, cost: dict[int, float], runners: int) -> float:
    """Lower-bound wall time of building `cost` on `runners`: max(critical path, work / runners)."""
    if not cost:
        return 0.0
    finish: dict[int, float] = {}
    for i in repo.order:
        if i in cost:
            finish[i] = cost[i] + max((finish.get(d, 0.0) for d in repo.deps[i]), default=0.0)
        else:
            finish[i] = max((finish.get(d, 0.0) for d in repo.deps[i]), default=0.0)
    return max(max(finish.values()), sum(cost.values()) / runners)


@dataclass
class Commit:
    kind: str
    touched: list[int] = field(default_factory=list)


def commit_stream(repo: Repo, cfg: dict, seed: int) -> list[tuple[Commit, State]]:
    rng = stream(seed, "ci-commits")
    kinds = list(cfg["mix"])
    probs = np.array([cfg["mix"][k] for k in kinds], dtype=float)
    probs /= probs.sum()
    s = State([0] * repo.n, [0] * repo.n, [0] * repo.n, [0] * repo.n)
    counter = 0
    history: list[tuple[int, int, int]] = []  # (pkg, old, new) src edits
    out = []
    for _ in range(cfg["commits"]):
        kind = str(rng.choice(kinds, p=probs))
        s = State(list(s.src), list(s.tests), list(s.docs), list(s.meta), s.gv_out, s.gv_eval, s.lock)
        c = Commit(kind)
        if kind in ("src", "multi_src"):
            k = 1 if kind == "src" else int(rng.integers(2, 5))
            for p in rng.choice(repo.n, size=k, replace=False):
                counter += 1
                history.append((int(p), s.src[p], counter))
                s.src[p] = counter
                c.touched.append(int(p))
        elif kind == "tests":
            p = int(rng.integers(repo.n))
            s.tests[p] += 1
            c.touched.append(p)
        elif kind == "docs":
            p = int(rng.integers(repo.n))
            s.docs[p] += 1
            c.touched.append(p)
        elif kind == "meta_owner":
            p = int(rng.integers(repo.n))
            s.meta[p] += 1
            c.touched.append(p)
        elif kind == "build_lib":
            s.gv_eval += 1
            if rng.random() < cfg["build_lib_changes_outputs"]:
                s.gv_out += 1
        elif kind == "lock_bump":
            s.lock += 1
        elif kind == "revert":
            live = [h for h in history[-30:] if s.src[h[0]] == h[2]]
            if live:
                p, old, new = live[int(rng.integers(len(live)))]
                s.src[p] = old
                c.touched.append(p)
            else:
                c.kind = "docs"
        out.append((c, s))
    return out


def simulate(cfg: dict, seed: int, strategy: str) -> dict:
    repo = make_repo(cfg, seed)
    commits = commit_stream(repo, cfg, seed)
    runners, eval_min = cfg["runners"], cfg["eval_minutes"]
    rng = stream(seed, "ci-runners")
    runner_of = rng.integers(0, runners, size=(len(commits), 2))
    init = State([0] * repo.n, [0] * repo.n, [0] * repo.n, [0] * repo.n)
    full_cost = repo.build_min + repo.test_min

    mode = {"nix-unfiltered-src": "unfiltered", "platform": "split"}.get(strategy, "filtered")
    nix = strategy.startswith("nix") or strategy == "platform"
    shared_cache = strategy in ("nix-unfiltered-src", "nix-filtered-shared-cache", "platform")

    # Everything at the starting state is already built and cached.
    start = hashes(repo, init, mode)
    shared: set[str] = set(start.values())
    local = [set(start.values()) for _ in range(runners)]
    built_out = outputs(repo, init)  # what the artifact store holds (non-nix strategies)

    compute = background = 0.0
    pr_wall: list[float] = []
    needed_total = hits = 0
    stale_commits = stale_pkg_commits = missed = 0
    prev_out = outputs(repo, init)
    mass_rebuild_pr_wall: list[float] = []

    for ci, (c, s) in enumerate(commits):
        true_out = outputs(repo, s)
        for run in (0, 1):  # PR run, then main after merge
            cost: dict[int, float] = {}
            if nix:
                hs = hashes(repo, s, mode)
                store = shared if shared_cache else local[runner_of[ci, run]]
                if strategy == "platform" and c.kind == "lock_bump" and run == 0:
                    # Staging lane: the nixpkgs bump was built ahead (nightly), off the PR's critical path.
                    for k, v in hs.items():
                        if v not in store:
                            i = int(k[1:])
                            background += repo.build_min[i] if k[0] == "b" else repo.test_min[i]
                            store.add(v)
                for k, v in hs.items():
                    needed_total += 1
                    if v in store:
                        hits += 1
                        continue
                    i = int(k[1:])
                    if k[0] == "b":
                        cost[i] = cost.get(i, 0.0) + (repo.build_min[i] if mode == "split" else full_cost[i])
                    else:
                        cost[i] = cost.get(i, 0.0) + repo.test_min[i]
                    store.add(v)
                wall = eval_min + makespan(repo, cost, runners)
            else:
                if strategy == "build-all" or c.kind in ("build_lib", "lock_bump"):
                    targets = set(range(repo.n))
                else:
                    targets = set()
                    for p in c.touched:
                        if c.kind == "docs":
                            continue  # paths-ignore: **/*.md, docs/**
                        targets.add(p)
                        if c.kind in ("src", "multi_src", "revert"):
                            targets |= repo.declared_dependents[p]
                for i in targets:
                    cost[i] = float(full_cost[i])
                    built_out[i] = true_out[i]
                wall = 0.2 + makespan(repo, cost, runners)
            compute += sum(cost.values())
            if run == 0:
                pr_wall.append(wall)
                if c.kind == "lock_bump":
                    mass_rebuild_pr_wall.append(wall)
        if not nix:
            # Missed rebuild: the package's real output changed in this commit, CI did not rebuild it.
            missed += sum(1 for i in range(repo.n) if true_out[i] != prev_out[i] and built_out[i] != true_out[i])
            stale = sum(1 for i in range(repo.n) if built_out[i] != true_out[i])
            stale_pkg_commits += stale
            stale_commits += stale > 0
        prev_out = true_out

    n = len(commits)
    return {
        "compute_min_per_commit": float(compute + background) / n,
        "background_min_per_commit": float(background) / n,
        "pr_wall_p50": float(np.percentile(pr_wall, 50)),
        "pr_wall_p90": float(np.percentile(pr_wall, 90)),
        "lock_bump_pr_wall": float(np.mean(mass_rebuild_pr_wall)) if mass_rebuild_pr_wall else 0.0,
        "missed_rebuilds_per_100_commits": 100 * missed / n,
        "stale_commit_share": stale_commits / n,
        "stale_packages_per_100_commits": 100 * stale_pkg_commits / n,
        "cache_hit_rate": hits / needed_total if needed_total else None,
    }

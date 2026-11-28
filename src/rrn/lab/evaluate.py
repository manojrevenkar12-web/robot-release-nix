"""Run every strategy on every seed of a world and aggregate."""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from ..config import repo_root
from . import ci_sim, rollout_sim, triage_sim, world

COMPONENTS = {
    "ci": ci_sim,
    "rollout": rollout_sim,
    "triage": triage_sim,
}


def _agg(rows: list[dict]) -> dict:
    out = {}
    for k in rows[0]:
        vals = [r[k] for r in rows if r[k] is not None]
        if not vals:
            out[k] = None
            continue
        out[k] = {"mean": float(np.mean(vals)), "min": float(np.min(vals)), "max": float(np.max(vals))}
    return out


def run(name: str, seeds: list[int] | None = None) -> dict:
    w = world.load(name)
    seeds = seeds or w["seeds"]
    result: dict = {"world": name, "seeds": seeds, "components": {}}
    for comp, mod in COMPONENTS.items():
        per = {s: [mod.simulate(w[comp], seed, s) for seed in seeds] for s in mod.STRATEGIES}
        result["components"][comp] = {
            "labels": mod.LABELS,
            "order": list(mod.STRATEGIES),
            "strategies": {s: _agg(rows) for s, rows in per.items()},
        }
    return result


def file_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git_commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repo_root(), capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def write(result: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")


def lock_heldout(result_path: Path, lock_path: Path) -> dict:
    lock = {
        "heldout_json_sha256": file_sha(result_path),
        "heldout_world_sha256": file_sha(world.path("heldout")),
        "commit_before_run": git_commit(),
        "run_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    lock_path.write_text(json.dumps(lock, indent=2) + "\n")
    return lock


def check_lock(result_path: Path, lock_path: Path) -> list[str]:
    if not lock_path.exists():
        return ["reports/heldout.lock is missing"]
    lock = json.loads(lock_path.read_text())
    problems = []
    if file_sha(result_path) != lock["heldout_json_sha256"]:
        problems.append("reports/heldout.json changed after the held-out run")
    if file_sha(world.path("heldout")) != lock["heldout_world_sha256"]:
        problems.append("config/lab/heldout.yaml changed after the held-out run")
    return problems

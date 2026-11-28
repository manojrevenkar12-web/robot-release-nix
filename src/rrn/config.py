"""Settings from config/. The lab's hidden world (config/lab/) is not readable here."""

from __future__ import annotations

import json
import os
from functools import cache
from pathlib import Path

import yaml


def repo_root() -> Path:
    env = os.environ.get("RRN_ROOT")
    if env:
        return Path(env)
    here = Path.cwd()
    for p in (here, *here.parents):
        if (p / "flake.nix").exists() and (p / "config").is_dir():
            return p
    return Path(__file__).resolve().parents[2]


def _path(name: str) -> Path:
    if name.startswith("lab/") or "/lab/" in name:
        raise PermissionError("config/lab holds the simulator's hidden truth; only rrn.lab may read it")
    return repo_root() / "config" / name


@cache
def load(name: str) -> dict:
    p = _path(name)
    text = p.read_text()
    return json.loads(text) if p.suffix == ".json" else yaml.safe_load(text)

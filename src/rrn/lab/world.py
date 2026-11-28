"""The only module that reads the hidden world in config/lab."""

from __future__ import annotations

from pathlib import Path

import yaml

from ..config import repo_root


def load(name: str = "world") -> dict:
    if name not in {"world", "heldout"}:
        raise ValueError(name)
    return yaml.safe_load((repo_root() / "config" / "lab" / f"{name}.yaml").read_text())


def path(name: str) -> Path:
    return repo_root() / "config" / "lab" / f"{name}.yaml"

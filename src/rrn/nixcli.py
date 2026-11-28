"""Thin wrappers around the nix and git commands the tools need."""

from __future__ import annotations

import contextlib
import json
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path


class NixError(RuntimeError):
    pass


def have_nix() -> bool:
    return shutil.which("nix") is not None


def run(cmd: list[str], cwd: Path | None = None) -> str:
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise NixError(f"{' '.join(cmd[:4])} ... failed ({proc.returncode}):\n{proc.stderr.strip()[-2000:]}")
    return proc.stdout


def eval_json(flake: Path, attr: str) -> dict:
    """`nix eval --json <flake>#<attr>` without touching the lock file."""
    out = run(["nix", "eval", "--json", "--no-write-lock-file", f"{flake.resolve()}#{attr}"])
    return json.loads(out)


def path_info(path: str) -> dict:
    out = run(["nix", "path-info", "--json", "--recursive", "--closure-size", path])
    return json.loads(out)


def rev_exists(repo: Path, rev: str) -> bool:
    proc = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}"], cwd=repo, capture_output=True
    )
    return proc.returncode == 0


def tracked_files(repo: Path) -> list[str]:
    return [line for line in run(["git", "ls-files"], cwd=repo).splitlines() if line]


def changed_files(repo: Path, base: str, head: str | None) -> list[str]:
    cmd = ["git", "diff", "--name-only", base] + ([head] if head else [])
    return [line for line in run(cmd, cwd=repo).splitlines() if line]


@contextlib.contextmanager
def checkout(repo: Path, rev: str) -> Iterator[Path]:
    """A detached worktree of `rev`, removed afterwards."""
    tmp = Path(tempfile.mkdtemp(prefix="rrn-wt-"))
    target = tmp / "tree"
    run(["git", "worktree", "add", "--detach", "--quiet", str(target), rev], cwd=repo)
    try:
        yield target
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(target)], cwd=repo, capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)
